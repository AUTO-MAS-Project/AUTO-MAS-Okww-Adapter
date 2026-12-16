"""原生导入经通用触发器执行，覆盖真实文件、备份及托管锁。"""

from unittest.mock import Mock

import pytest
from app.config import ConfigCollection, config_manager
from app.core import Config
from app.core.background_tasks import BackgroundTaskRegistry

from okww_adapter.config import OkwwConfig, OkwwUserConfig
from okww_adapter.tools import config_dir
from okww_adapter.tools.backup_archive import get_mas_backup_dir, list_mas_backups


@pytest.mark.asyncio
async def test_native_import_uses_current_config_scope_and_preserves_existing_files(
    tmp_path, monkeypatch
):
    work = tmp_path / "mas"
    work.mkdir()
    monkeypatch.chdir(work)
    monkeypatch.setattr(Config, "data_path", work / "data")
    scripts = ConfigCollection.build(OkwwConfig)
    monkeypatch.setattr(Config, "ScriptConfig", scripts)
    await scripts.activate()
    root = tmp_path / "install"
    source = root / "data/apps/ok-ww/working/configs" / "options.json"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"original native configuration")
    script_id = scripts.add(OkwwConfig, payload={"Info": {"RootPath": str(root)}})
    await scripts.commit()
    script = scripts[script_id]
    shared_id = script.users.add(OkwwUserConfig, payload={"Info": {"Base": "shared"}})
    independent_id = script.users.add(
        OkwwUserConfig, payload={"Info": {"Base": "independent"}}
    )
    await script.users.commit()
    shared = Config.data_path / str(script_id) / "Default" / "ConfigFile" / source.name
    independent = (
        Config.data_path
        / str(script_id)
        / str(independent_id)
        / "ConfigFile"
        / source.name
    )
    for target in (shared, independent):
        target.parent.mkdir(parents=True)
        target.write_bytes(b"previous managed configuration")

    background = BackgroundTaskRegistry()
    config_manager.initialize_triggers(background, max_running=2)

    async def trigger(entry):
        uid = config_manager.submit_trigger(
            entry, group="action", field="import_native", value=True
        )
        assert await background.get_group("config-triggers").drain(4)
        assert uid is not None
        result = background.public_result(uid)
        assert result is not None
        return result

    account = script.users[independent_id]
    try:
        other = script.users[shared_id]
        lock = await other.lock_x()
        try:
            rejected = await trigger(account)
            assert rejected.state == "failed"
            assert "正在使用" in rejected.message
        finally:
            await other.unlock(lock)
        assert independent.read_bytes() == b"previous managed configuration"
        with monkeypatch.context() as fail:
            fail.setattr(
                config_dir, "mas_rollback_point", Mock(side_effect=OSError("busy"))
            )
            blocked = await trigger(account)
            assert blocked.state == "failed"
            assert "导入失败" in blocked.message
        assert independent.read_bytes() == b"previous managed configuration"
        assert (await trigger(account)).state == "succeeded"
        assert independent.read_bytes() == source.read_bytes()
        assert shared.read_bytes() == b"previous managed configuration"
        assert (await trigger(script)).state == "succeeded"
        assert shared.read_bytes() == source.read_bytes()

        for account_id in (shared_id, independent_id):
            (stamp,) = list_mas_backups(str(script_id), str(account_id))
            archive = get_mas_backup_dir(str(script_id), str(account_id), stamp)
            assert (
                archive / source.name
            ).read_bytes() == b"previous managed configuration"

        source.unlink()
        missing = await trigger(account)
        assert missing.state == "failed"
        assert missing.message
        assert independent.read_bytes() == b"original native configuration"
    finally:
        await config_manager.shutdown_triggers()
        await background.shutdown(timeout=2)

"""从真实 L3/L4 运行树执行批次，并从另一个托管恢复中断的配置。"""

import asyncio
import json
from datetime import datetime, timedelta
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from app.task.history_core import TaskHistorySession
from app.utils.common import security
from auto_mas_core.host.core import Config, Notify, Publisher
from auto_mas_core.host.core_ws import protocol
from auto_mas_core.host.models_task import TaskItem, TaskScriptItem, TaskUserItem
from auto_mas_core.host.services import script_install
from auto_mas_core.host.utils import io

from okww_adapter import AutoProxy
from okww_adapter.config import OkwwConfig, OkwwUserConfig
from okww_adapter.expander import OkwwExpander
from okww_adapter.tools.installation import (
    NativeSnapshot,
    installation_access,
    original_access,
)


def write_success_log(native):
    stamp = datetime.now() + timedelta(seconds=1)
    (native.parent / "logs/ok-script.log").write_text(
        f"{stamp:%Y-%m-%d %H:%M:%S},900 INFO Successfully Executed Task, Exiting Game and App!\n"
    )


@pytest_asyncio.fixture
async def proxy_runtime(tmp_path, monkeypatch, request):
    # 保留账号加密字段的序列化，测试不依赖 Windows DPAPI。
    monkeypatch.setattr(security, "dpapi_encrypt", lambda value: value.encode().hex())
    monkeypatch.setattr(
        security, "dpapi_decrypt", lambda value: bytes.fromhex(value).decode()
    )
    (tmp_path / "mas").mkdir()
    monkeypatch.chdir(tmp_path / "mas")
    monkeypatch.setattr(Config, "data_path", tmp_path / "data")
    install = tmp_path / "install"
    native = install / "data/apps/ok-ww/working/configs"
    native.mkdir(parents=True)
    (install / "ok-ww.exe").touch()
    (native.parents[1] / "app.json").write_text('{"current_version":"v3.8.4"}')
    (native / "DailyTask.json").write_bytes(b'{"unknown-field":45}')
    config = OkwwConfig()
    await config.activate()
    config.Info.RootPath = install
    config.Game.AccountSwitchMethod = "OKWW"
    await config.commit()
    root = TaskItem()
    await root.activate()
    sid = root.scripts.add(
        TaskScriptItem, payload={"info": {"script_id": str(config.uid)}}
    )
    await root.scripts.commit()
    script = root.scripts[sid]
    for name in getattr(request, "param", ("A", "B")):
        uid = config.users.add(
            OkwwUserConfig,
            payload={
                "Info": {"Id": name, "Name": name, "Base": "native", "RemainedDay": -1}
            },
        )
        script.users.add(
            TaskUserItem, payload={"info": {"user_id": str(uid), "name": name}}
        )
    await config.users.commit()
    await script.users.commit()
    expander = OkwwExpander(script, config)
    expander.history = TaskHistorySession(root)
    history = AsyncMock()
    monkeypatch.setattr(expander.history, "save_user_history", history)
    monkeypatch.setattr(Notify, "push_proxy_result", AsyncMock())
    monkeypatch.setattr(Notify, "push_statistics_report", AsyncMock())
    monkeypatch.setattr(Notify, "send_notice", AsyncMock())
    (native.parent / "logs").mkdir()
    sleep = asyncio.sleep
    monkeypatch.setattr(asyncio, "sleep", lambda delay: sleep(min(delay, 0.005)))
    return expander, native


@pytest.mark.asyncio
@pytest.mark.parametrize("custom", [True, False])
async def test_batch_retries_unfinished_and_restores_files(
    proxy_runtime, monkeypatch, custom
):
    expander, native = proxy_runtime
    config, script = expander.script_config, expander.script_info
    original = (native / "DailyTask.json").read_bytes()
    expected = ["-t", "MultiAccountConfigTask", "-e"]
    if custom:
        expected = ["-eh", "--task=MultiAccountConfigTask", "--extra"]
        for user in config.users.values():
            user.Task.IfCustomArguments = True
            user.Task.CustomArguments = " ".join(expected)
            await user.commit()
    rounds = []

    async def upstream(*args, **kwargs):
        assert kwargs["args"] == expected
        accounts = json.loads((native / "MultiAccountConfig.json").read_text())[
            "accounts"
        ]
        rounds.append([account["account_key"] for account in accounts])
        success = rounds[-1][0]
        (native / "MultiAccountResults.json").write_text(
            json.dumps({success: {"status": "success"}})
        )
        write_success_log(native)

    monkeypatch.setattr(AutoProxy, "start_okww", upstream)
    await asyncio.wait_for(expander.run(), timeout=25)
    assert expander.error is None
    assert rounds == [["A", "B"], ["B"]]
    assert [(user.name, user.status) for user in script.users.values()] == [
        ("A", "完成"),
        ("B", "完成"),
    ]
    assert [user.Data.ProxyTimes for user in config.users.values()] == [1, 1]
    assert sorted(
        call.kwargs["user"].name
        for call in expander.history.save_user_history.await_args_list
    ) == [
        "A",
        "B",
    ]
    assert [(path.name, path.read_bytes()) for path in native.iterdir()] == [
        ("DailyTask.json", original)
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mode", "arguments"),
    [
        ("OKWW", "-t DailyTask"),
        ("OKWW_SINGLE", "-t DailyTask -e"),
        ("OKWW", "--task=MultiAccountConfigTask -t DailyTask"),
        ("OKWW_SINGLE", "--task"),
        ("MAS", "-t DailyTask -e"),
        ("NONE", "-t DailyTask -e"),
    ],
)
async def test_custom_task_admission_depends_on_switch_mode(
    proxy_runtime, monkeypatch, mode, arguments
):
    expander, native = proxy_runtime
    config = expander.script_config
    config.Game.AccountSwitchMethod = mode
    await config.commit()
    for user in config.users.values():
        user.Task.IfCustomArguments = True
        user.Task.CustomArguments = arguments
        await user.commit()
    original = b'{"previous":{"status":"success"}}'
    results = native / "MultiAccountResults.json"
    results.write_bytes(original)
    start = AsyncMock(side_effect=lambda *args, **kwargs: write_success_log(native))
    monkeypatch.setattr(AutoProxy, "start_okww", start)
    await asyncio.wait_for(expander.run(), timeout=5)
    assert results.read_bytes() == original
    if mode in {"MAS", "NONE"}:
        assert [call.kwargs["args"] for call in start.await_args_list] == [
            ["-t", "DailyTask", "-e"],
            ["-t", "DailyTask", "-e"],
        ]
        assert [user.status for user in expander.script_info.users.values()] == [
            "完成",
            "完成",
        ]
        return
    start.assert_not_awaited()
    for user in expander.script_info.users.values():
        assert user.status == "异常"
        assert any(
            "MultiAccountConfigTask" in log.status for log in user.log_record.values()
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("occupied_before_start", [True, False])
async def test_unconfirmed_writer_blocks_launch_retry_and_restoration(
    proxy_runtime, monkeypatch, occupied_before_start
):
    expander, native = proxy_runtime
    results = native / "MultiAccountResults.json"
    original = b'{"previous":{"status":"success"}}'
    partial = b'{"A":{"status":"success"}}'
    results.write_bytes(original)
    launched = []

    async def upstream(*args, **kwargs):
        launched.append(kwargs["args"])
        results.write_bytes(partial)
        write_success_log(native)

    async def stopped(path, *, all_sessions=False):
        return not (
            path.name == "pythonw.exe"
            and all_sessions
            and (occupied_before_start or launched)
        )

    # 用可控退出信号释放此测试持有的真实安装锁。
    exited = asyncio.get_running_loop().create_future()
    defer = script_install.defer_installation_release
    monkeypatch.setattr(
        script_install, "defer_installation_release", lambda root: defer(root, exited)
    )
    monkeypatch.setattr(AutoProxy, "start_okww", upstream)
    monkeypatch.setattr(AutoProxy.process, "is_process_stopped", stopped)
    try:
        await asyncio.wait_for(expander.run(), timeout=5)
        assert expander.script_info.status == "异常"
        assert len(launched) == (0 if occupied_before_start else 1)
        statuses = [user.status for user in expander.script_info.users.values()]
        assert statuses == (
            ["异常", "异常"] if occupied_before_start else ["完成", "异常"]
        )
        assert results.read_bytes() == (original if occupied_before_start else partial)
        assert (expander.snapshot.path / results.name).read_bytes() == original
        with pytest.raises(script_install.InstallUnsafeError):
            with installation_access(expander.script_config.Info.RootPath):
                pytest.fail("旧进程尚未退出时重新获得了安装锁")
    finally:
        exited.set_result(None)
        await asyncio.sleep(0)


@pytest.mark.parametrize("original_exists", [True, False])
def test_other_instance_recovers_interrupted_snapshot(
    tmp_path, monkeypatch, original_exists
):
    monkeypatch.setattr(Config, "data_path", tmp_path / "data")
    root = tmp_path / "install"
    snapshot = NativeSnapshot(root)
    marker = snapshot.live / "DailyTask.json"
    if original_exists:
        snapshot.live.mkdir(parents=True)
        marker.write_bytes(b"original")
    with installation_access(root):
        snapshot.begin(root)
        with pytest.raises(script_install.InstallUnsafeError):
            with installation_access(root):
                pytest.fail("同一安装的第二个托管获得了占用")
        snapshot.live.mkdir(parents=True, exist_ok=True)
        marker.write_bytes(b"overlay")
        io.mark_native_config_injected(
            snapshot.path, snapshot.live, script_id=snapshot.owner
        )
    # 下个调用方可能是面板或备份入口，取回原件后无需为读操作另建任务快照。
    with original_access(root):
        if original_exists:
            assert marker.read_bytes() == b"original"
        else:
            assert not snapshot.live.exists()
    assert not snapshot.path.exists()
    snapshot.path.mkdir(parents=True)
    (snapshot.path / "partial").touch()
    next_run = NativeSnapshot(root)
    with installation_access(root):
        next_run.begin(root)
        assert not (next_run.path / "partial").exists()
        next_run.finish(keep_native=False)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mode", "intent", "saved"),
    [
        ("ScriptConfig", "save", True),
        ("ScriptConfig", "close", False),
        ("ScriptConfig", "timeout", False),
        ("ScriptConfig", None, False),
        ("ScriptView", "close", False),
    ],
)
async def test_gui_changes_saved_only_on_request(
    tmp_path, monkeypatch, mode, intent, saved
):
    from auto_mas_core.host.utils import ProcessManager

    mas = tmp_path / "mas"
    mas.mkdir()
    monkeypatch.chdir(mas)
    monkeypatch.setattr(Config, "data_path", mas / "data")
    install = tmp_path / "install"
    native = install / "data/apps/ok-ww/working/configs"
    native.mkdir(parents=True)
    (install / "ok-ww.exe").touch()
    (native.parents[1] / "app.json").write_text('{"current_version":"v3.8.4"}')
    echo = native / "FarmEchoTask.json"
    before = b'{"Repeat Farm Count":100}'
    echo.write_bytes(before)
    config = OkwwConfig()
    await config.activate()
    config.Info.RootPath = install
    await config.commit()
    uid = config.users.add(
        OkwwUserConfig,
        payload={
            "Info": {"Base": "native", "IfQuickConfig": True},
            "Task": {"FarmEchoConfig": {"Repeat Farm Count": 7}},
        },
    )
    await config.users.commit()
    root = TaskItem()
    await root.activate()
    await root.set_state(mode=mode)
    sid = root.scripts.add(
        TaskScriptItem, payload={"info": {"script_id": str(config.uid)}}
    )
    await root.scripts.commit()
    script = root.scripts[sid]
    script.users.add(TaskUserItem, payload={"info": {"user_id": str(uid)}})
    await script.users.commit()
    discard_frames = []
    send = Publisher.send

    async def observe(*args, **kwargs):
        if kwargs.get("type") == protocol.TASK_CONFIG_DISCARDED:
            discard_frames.append(kwargs["data"].reason)
        return await send(*args, **kwargs)

    monkeypatch.setattr(Publisher, "send", observe)
    opened = asyncio.Event()
    shown = []

    async def open_gui(*args, **kwargs):
        shown.append(json.loads(echo.read_bytes())["Repeat Farm Count"])
        echo.write_text('{"Repeat Farm Count":9}', encoding="utf8")
        (native / "gui.cfg").write_bytes(b"updated")
        opened.set()

    monkeypatch.setattr(ProcessManager, "open_process", open_gui)
    expander = OkwwExpander(script, config)
    expander.start()
    try:
        await asyncio.wait_for(opened.wait(), timeout=5)
    finally:
        root._native_config_action = intent
        await expander.stop()
    assert expander.error is None
    assert shown == [100 if mode == "ScriptView" else 7]
    assert (native / "gui.cfg").exists() == saved
    assert config.users[uid].Task.FarmEchoConfig["Repeat Farm Count"] == (
        9 if saved else 7
    )
    assert echo.read_bytes() == before
    expected = (
        {"close": "closed", "timeout": "timeout", None: "closed"}.get(intent)
        if mode == "ScriptConfig"
        else None
    )
    assert discard_frames == ([expected] if expected else [])


@pytest.mark.asyncio
async def test_install_precheck_failure_has_no_account_report(monkeypatch):
    config = OkwwConfig()
    await config.activate()
    root = TaskItem()
    await root.activate()
    sid = root.scripts.add(
        TaskScriptItem, payload={"info": {"script_id": str(config.uid)}}
    )
    await root.scripts.commit()
    script = root.scripts[sid]
    uid = config.users.add(OkwwUserConfig)
    await config.users.commit()
    script.users.add(TaskUserItem, payload={"info": {"user_id": str(uid)}})
    await script.users.commit()
    notify = AsyncMock()
    monkeypatch.setattr(Notify, "push_proxy_result", notify)
    await OkwwExpander(script, config).run()
    assert script.status == "异常" and "脚本路径" in script.log
    notify.assert_not_awaited()


def test_worker_import_and_snapshot_recover_handle_minimal_script_config(
    tmp_path, monkeypatch
):
    import importlib
    from types import SimpleNamespace

    import okww_adapter

    monkeypatch.setattr(Config, "ScriptConfig", None, raising=False)
    monkeypatch.setattr(Config, "PlanConfig", SimpleNamespace(), raising=False)
    reloaded = importlib.reload(okww_adapter)
    assert reloaded.PLUGIN is not None

    monkeypatch.setattr(Config, "data_path", tmp_path / "data")
    install = tmp_path / "install"
    (install / "data/apps/ok-ww/working/configs").mkdir(parents=True)
    snapshot = NativeSnapshot(install)
    snapshot.recover(install)


@pytest.mark.asyncio
@pytest.mark.parametrize("proxy_runtime", [("A",)], indirect=True)
async def test_okww_single_uses_worker_account_in_child_session(
    proxy_runtime, monkeypatch
):
    from contextlib import asynccontextmanager

    expander, native = proxy_runtime
    config, script = expander.script_config, expander.script_info
    config.Game.AccountSwitchMethod = "OKWW_SINGLE"
    await config.commit()
    [account] = config.users.values()
    [user] = script.users.values()
    # 普通分身派发只在单账号租约中提供配置，不同步托管的用户集合。
    config.users.data.clear()
    config.users.order.clear()
    assert not config.users

    @asynccontextmanager
    async def account_scope(task_user):
        assert task_user is user
        yield account

    expander.account_scope = account_scope
    group_scope = AsyncMock()
    expander.account_group_scope = group_scope

    launches = []

    async def upstream(*args, **kwargs):
        accounts = json.loads((native / "MultiAccountConfig.json").read_text())[
            "accounts"
        ]
        launches.append((kwargs["args"], [entry["account_key"] for entry in accounts]))
        (native / "MultiAccountResults.json").write_text(
            json.dumps({"A": {"status": "success"}})
        )
        write_success_log(native)

    monkeypatch.setattr(AutoProxy, "start_okww", upstream)
    await asyncio.wait_for(expander.run(), timeout=25)

    group_scope.assert_not_called()
    assert expander.error is None
    assert launches == [(["-t", "MultiAccountConfigTask", "-e"], ["A"])]
    assert user.status == "完成"
    assert account.Data.ProxyTimes == 1


@pytest.mark.asyncio
async def test_batch_uses_account_group_scope_in_child_session(
    proxy_runtime, monkeypatch
):
    from contextlib import asynccontextmanager

    expander, native = proxy_runtime
    config, script = expander.script_config, expander.script_info
    leased_entries = {str(uid): entry for uid, entry in config.users.items()}
    # 模拟 child_session 仅通过账号组租约提供用户配置，本地 script_config.users 为空。
    config.users.data.clear()
    config.users.order.clear()
    scope_events = []

    @asynccontextmanager
    async def fake_account_scope(user):
        yield leased_entries.get(user.info.user_id)

    @asynccontextmanager
    async def fake_group_scope(users):
        scope_events.append(("enter", [u.info.user_id for u in users]))
        try:
            yield dict(leased_entries)
        finally:
            scope_events.append(("exit",))

    expander.account_scope = fake_account_scope
    expander.account_group_scope = fake_group_scope

    rounds = []

    async def upstream(*args, **kwargs):
        accounts = json.loads((native / "MultiAccountConfig.json").read_text())[
            "accounts"
        ]
        rounds.append([account["account_key"] for account in accounts])
        (native / "MultiAccountResults.json").write_text(
            json.dumps(
                {account["account_key"]: {"status": "success"} for account in accounts}
            )
        )
        write_success_log(native)

    monkeypatch.setattr(AutoProxy, "start_okww", upstream)
    await asyncio.wait_for(expander.run(), timeout=25)
    assert expander.error is None
    assert rounds == [["A", "B"]]
    assert [(user.name, user.status) for user in script.users.values()] == [
        ("A", "完成"),
        ("B", "完成"),
    ]
    assert expander.group_entries == {}
    assert [event[0] for event in scope_events] == ["enter", "exit"]


@pytest.mark.asyncio
@pytest.mark.parametrize("proxy_runtime", [("A", "B", "C")], indirect=True)
@pytest.mark.parametrize("child_session", [False, True])
@pytest.mark.parametrize("at_limit", [False, True, "all", "bad-args"])
async def test_batch_reads_bound_devices_before_grouping(
    proxy_runtime, monkeypatch, child_session, at_limit
):
    from contextlib import asynccontextmanager

    from okww_adapter import expander as expander_module

    expander, native = proxy_runtime
    config, script = expander.script_config, expander.script_info
    users = tuple(script.users.values())
    entries = {str(uid): entry for uid, entry in config.users.items()}
    if at_limit:
        monkeypatch.setattr(TaskItem, "is_queue_task", property(lambda _: True))
        config.Run.ProxyTimesLimit = 1
        for user in users if at_limit == "all" else users[:1]:
            entry = entries[user.info.user_id]
            entry.Data.LastProxyDate = datetime.now(tz=expander_module.constants.UTC4)
            entry.Data.ProxyTimes = 1
            if at_limit == "bad-args":
                entry.Task.IfCustomArguments = True
                entry.Task.CustomArguments = "-t DailyTask"
            await entry.commit()
        await config.commit()

    targets = {
        user.info.user_id: (f"game-{name}", f"device-{name}")
        for user, name in zip(users, ("one", "one", "two"), strict=True)
    }
    monkeypatch.setattr(
        OkwwUserConfig,
        "_ui_visibility",
        lambda *_args: expander_module.UiVisibility.SHOW,
    )
    active = set()
    enters = []
    cursor = []
    admission = []
    monkeypatch.setattr(expander, "report_account_admission", admission.append)

    def bind(user_id, game_id, device_id):
        binding = entries[user_id].game.__dict__
        binding.update(game_id=game_id, device_id=device_id)

    if child_session:
        # 在装配账号的独立客户端前，子执行器里的绑定尚不能用于分组。
        config.users.data.clear()
        config.users.order.clear()
        for user_id in entries:
            bind(user_id, "-", "-")

        @asynccontextmanager
        async def group_scope(_users):
            yield entries
            assert not active

        @asynccontextmanager
        async def account_scope(user):
            yield entries[user.info.user_id]

        @asynccontextmanager
        async def game_scope(user):
            user_id = user.info.user_id
            assert not active
            assert not at_limit or user.name != "A"
            active.add(user_id)
            enters.append(user.name)
            bind(user_id, *targets[user_id])
            try:
                yield
            finally:
                active.remove(user_id)

        expander.account_group_scope = group_scope
        expander.account_scope = account_scope
        expander.account_game_scope = game_scope
    else:
        for user_id, target in targets.items():
            bind(user_id, *target)

    async def acquire(entry, **_kwargs):
        user_id = str(entry.uid)
        if child_session:
            assert active == {user_id}
        binding = entry.game
        cursor.append((binding.game_id, binding.device_id))
        return binding.device_id, object()

    released = AsyncMock()
    monkeypatch.setattr(expander_module, "acquire_configured_device", acquire)
    monkeypatch.setattr(expander_module.GameManager, "unsubscribe", released)
    launches = []

    async def upstream(*args, **kwargs):
        if child_session:
            assert active
        payload = json.loads((native / "MultiAccountConfig.json").read_text())
        accounts = [item["account_key"] for item in payload["accounts"]]
        launches.append(accounts)
        (native / "MultiAccountResults.json").write_text(
            json.dumps({key: {"status": "success"} for key in accounts})
        )
        write_success_log(native)

    monkeypatch.setattr(AutoProxy, "start_okww", upstream)
    await asyncio.wait_for(expander.run(), timeout=25)

    assert expander.error is None
    assert admission[-1] is True
    if at_limit == "all":
        assert not (launches or cursor or enters or active)
        released.assert_not_awaited()
        assert all(user.status == "跳过" for user in users)
        assert all(entry.Data.ProxyTimes == 1 for entry in entries.values())
        return
    assert launches == ([["B"], ["C"]] if at_limit else [["A", "B"], ["C"]])
    assert users[0].status == (
        "异常" if at_limit == "bad-args" else "跳过" if at_limit else "完成"
    )
    if at_limit == "bad-args":
        assert any(
            "OK-WW 启动参数错误" in log.status
            and "MultiAccountConfigTask" in log.status
            for log in users[0].log_record.values()
        )
    assert cursor == [("game-one", "device-one"), ("game-two", "device-two")]
    assert [arg.args[0] for arg in released.await_args_list] == [
        "device-one",
        "device-two",
    ]
    assert all(entry.Data.ProxyTimes == 1 for entry in entries.values())
    assert not active
    if child_session:
        assert enters == (
            ["B", "C", "B", "C"] if at_limit else ["A", "B", "C", "A", "C"]
        )
        assert not config.users and not expander.group_entries


@pytest.mark.asyncio
async def test_batch_resource_failure_records_history_via_session_in_lease(
    proxy_runtime, monkeypatch
):
    from contextlib import asynccontextmanager

    from okww_adapter import expander as expander_module

    expander, _native = proxy_runtime
    config, script = expander.script_config, expander.script_info
    leased_entries = {str(uid): entry for uid, entry in config.users.items()}
    monkeypatch.setattr(
        OkwwUserConfig,
        "_ui_visibility",
        lambda *_args: expander_module.UiVisibility.SHOW,
    )
    # The lease supplies an already validated account; no device is opened here.
    for entry in leased_entries.values():
        monkeypatch.setitem(entry.game.__dict__, "game_id", "leased-game")
    config.users.data.clear()
    config.users.order.clear()
    lease_active = False

    @asynccontextmanager
    async def fake_account_scope(user):
        yield leased_entries.get(user.info.user_id)

    @asynccontextmanager
    async def fake_group_scope(_users):
        nonlocal lease_active
        lease_active = True
        try:
            yield dict(leased_entries)
        finally:
            lease_active = False

    expander.account_scope = fake_account_scope
    expander.account_group_scope = fake_group_scope

    recorded = []

    async def capture_history(
        records, *, script, user, log_warning=None, collect_attachments=True
    ):
        recorded.append(
            {
                "in_lease": lease_active,
                "user_id": user.info.user_id,
                "collect_attachments": collect_attachments,
                "status": records[0].status,
                "message": records[0].message,
            }
        )

    monkeypatch.setattr(expander.history, "save_user_history", capture_history)
    monkeypatch.setattr(
        expander_module,
        "acquire_configured_device",
        AsyncMock(side_effect=RuntimeError("模拟器连接失败")),
    )

    await asyncio.wait_for(expander.run(), timeout=25)
    assert expander.error is None
    assert len(recorded) == 2
    assert all(item["in_lease"] for item in recorded)
    assert all(item["collect_attachments"] is False for item in recorded)
    assert all(item["status"] == "error" for item in recorded)
    assert all("模拟器连接失败" in item["message"] for item in recorded)
    assert all(user.status == "异常" for user in script.users.values())

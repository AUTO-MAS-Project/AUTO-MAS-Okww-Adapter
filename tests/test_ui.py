"""验证 Okww 原生前端产物挂载与 wheel 分发。"""

import subprocess
from pathlib import Path
from shutil import copy2, copytree
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest
from app.api import plugin_router
from app.api._config_editors import config_editor_context
from app.config import ConfigCollection, config_manager
from app.core import Config, Plugin
from app.models.config import PluginRecord, PluginRegistryCollection
from app.plugin.calls import CallGate
from app.plugin.frontend import MountedFrontend
from app.plugin.http import HttpRegistry
from app.plugin.types import PluginState
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

import okww_adapter
from okww_adapter.adapter import OkwwAdapter
from okww_adapter.config import OkwwConfig, OkwwPlanConfig

NAME = "okww_adapter"
SOURCE = Path(__file__).resolve().parents[1]
PACKAGE = Path(okww_adapter.__file__).resolve().parent
UI = PACKAGE / "ui"


def test_panel_javascript():
    js_files = sorted(UI.glob("*.js"))
    assert [p.name for p in js_files] == ["install.js", "plan.js", "tasks.js"]
    for path in js_files:
        subprocess.run(["node", "--check", str(path)], check=True)


@pytest.mark.asyncio
async def test_native_okww_panels_served(monkeypatch):
    scripts = ConfigCollection.build([OkwwConfig])
    plans = ConfigCollection.build([OkwwPlanConfig])
    registry = PluginRegistryCollection.build()
    await scripts.activate()
    await plans.activate()
    await registry.activate()
    record_id = registry.add(
        PluginRecord,
        payload={"info": {"plugin_name": NAME, "state": PluginState.ENABLED}},
    )
    await registry.commit()
    adapter = OkwwAdapter()
    record = registry[record_id]
    record._plugin_cls = OkwwAdapter
    record._plugin = adapter
    monkeypatch.setattr(Config, "ScriptConfig", scripts)
    monkeypatch.setattr(Config, "PlanConfig", plans)
    monkeypatch.setitem(config_manager._collections, "ScriptConfig", scripts)
    monkeypatch.setitem(config_manager._collections, "PlanConfig", plans)
    monkeypatch.setattr(Config, "plugin_registry", registry)
    monkeypatch.setattr(Plugin, "script_types", {record.uid: OkwwAdapter.decl})

    gate = CallGate()
    monkeypatch.setitem(Plugin._calls, record.uid, gate)
    frontend = MountedFrontend.load(
        PACKAGE,
        NAME,
        "Okww",
        "OkwwPlanConfig",
        gate,
        block_pages={"install", "tasks", "plan"},
    )
    assert frontend is not None
    assert frontend.diagnostics == []
    assert frontend.block_pages == {"install", "tasks", "plan"}

    app = FastAPI()
    app.include_router(plugin_router)
    http = HttpRegistry()
    monkeypatch.setattr(Plugin, "http", http)
    http.bind_app(app)
    http.mount(NAME, [], router=OkwwAdapter.api_router, frontend=frontend, gate=gate)

    root = f"/api/plugin/{NAME}/ui/{frontend.revision}"
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        for page in ("install", "tasks", "plan"):
            page_info = frontend.pages[page]["web"]
            assert page_info.panelApi == 2
            assert page_info.entry == f"{page}.js"
            assert page_info.styles == ["panel.css"]

            js_resp = await client.get(f"{root}/{page}.js")
            assert js_resp.status_code == 200
            assert js_resp.headers["Content-Type"].startswith("text/javascript")
            assert "__AUTO_MAS_PLUGIN_MODULE__" in js_resp.text
            assert "__AUTO_MAS_HOST__" in js_resp.text

            assert (await client.get(f"{root}/{page}.html")).status_code == 404

        css_resp = await client.get(f"{root}/panel.css")
        assert css_resp.status_code == 200
        assert css_resp.headers["Content-Type"].startswith("text/css")

    script_uid, script = await Config.add_script("Okww")
    _, user = await Config.add_user(str(script_uid))
    assert any(
        getattr(block, "pageId", None) == "install"
        for block in config_editor_context(script).blocks
    )
    assert any(
        getattr(block, "pageId", None) == "tasks"
        for block in config_editor_context(user).blocks
    )


@pytest.mark.asyncio
async def test_startup_argument_preview_uses_installed_task_and_preserves_quoting(
    monkeypatch, tmp_path
):
    launch_config = tmp_path / "data/apps/ok-ww/app.json"
    launch_config.parent.mkdir(parents=True)
    scripts = ConfigCollection.build([OkwwConfig])
    await scripts.activate()
    script_id = scripts.add(
        OkwwConfig,
        payload={
            "Info": {"RootPath": str(tmp_path)},
            "Game": {"AccountSwitchMethod": "MAS"},
        },
    )
    await scripts.commit()
    monkeypatch.setattr(Config, "ScriptConfig", scripts)
    app = FastAPI()
    http = HttpRegistry()
    http.bind_app(app)
    http.mount(NAME, [], router=OkwwAdapter.api_router, gate=CallGate())

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:

        async def preview(**options):
            response = await client.post(
                f"/api/plugin/{NAME}/startup-arguments",
                json={"scriptId": str(script_id), **options},
            )
            response.raise_for_status()
            return response.json()

        launch_config.write_text('{"current_version":"3.6.7b1"}', encoding="utf-8")
        old_install = await preview()
        assert old_install["code"] == 200
        assert old_install["arguments"] == ["-t", "1", "-e"]
        assert old_install["native_switch"] is False

        launch_config.write_text('{"current_version":"3.6.7b2"}', encoding="utf-8")
        assert (await preview())["arguments"] == ["-t", "DailyTask", "-e"]

        for mode in ("OKWW_SINGLE", "OKWW"):
            script = scripts[script_id]
            script.Game.AccountSwitchMethod = mode
            await script.commit()
            native = await preview()
            assert native["code"] == 200
            assert native["arguments"] == ["-t", "MultiAccountConfigTask", "-e"]
            assert native["native_switch"] is True

        config_path = r"C:\Game Data\settings.json"
        quoted = await preview(
            custom=True, arguments=f'-t MultiAccountConfigTask --config "{config_path}"'
        )
        assert quoted["code"] == 200
        assert quoted["arguments"] == [
            "-t",
            "MultiAccountConfigTask",
            "--config",
            config_path,
        ]
        rejected = await preview(custom=True, arguments='-t "Unfinished')
        assert rejected["code"] == 400
        assert rejected["arguments"] == []


def test_wheel_contains_ui_assets(monkeypatch):
    from setuptools.build_meta import build_wheel

    with TemporaryDirectory() as directory:
        root = Path(directory)
        sources = root / "sources"
        sources.mkdir()
        for filename in ("pyproject.toml", "README.md", "LICENSE", "CHANGELOG.md"):
            copy2(SOURCE / filename, sources)
        copytree(SOURCE / "src" / NAME, sources / "src" / NAME)
        with monkeypatch.context() as patch:
            patch.chdir(sources)
            wheel = root / build_wheel(str(root))
        with ZipFile(wheel) as archive:
            names = set(archive.namelist())
            assert {
                f"{NAME}/ui/manifest.json",
                f"{NAME}/ui/install.js",
                f"{NAME}/ui/plan.js",
                f"{NAME}/ui/tasks.js",
                f"{NAME}/ui/panel.css",
            } <= names
            for removed in (
                "install.html",
                "plan.html",
                "tasks.html",
                "common.js",
                "fields.js",
                "quick.js",
            ):
                assert f"{NAME}/ui/{removed}" not in names

"""验证 Okww 原生前端产物挂载与 wheel 分发。"""

import json
import os
import re
import subprocess
from datetime import datetime, timedelta, timezone
from email.parser import BytesParser
from pathlib import Path
from shutil import copy2, copytree
from urllib.parse import urlsplit
from uuid import uuid4
from zipfile import ZipFile

import pytest
import pytest_asyncio
from app.api import plan_router, plugin_router
from app.api._config_editors import config_editor_context
from app.config import ConfigCollection, config_manager
from app.core import Config, Plugin
from app.models.config import (
    PluginRecord,
    PluginRegistryCollection,
    UniversalPlanConfig,
)
from app.plugin.calls import CallGate
from app.plugin.frontend import MountedFrontend
from app.plugin.http import HttpRegistry
from app.plugin.types import PluginState
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

import okww_adapter
from okww_adapter import panel_api
from okww_adapter.adapter import OkwwAdapter
from okww_adapter.config import OkwwConfig, OkwwPlanConfig, OkwwUserConfig

NAME = "okww_adapter"
SOURCE = Path(__file__).resolve().parents[1]
PACKAGE = Path(okww_adapter.__file__).resolve().parent
UI = PACKAGE / "ui"


PAGES = ("script", "user", "plan")
LEGACY_ASSETS = (
    "install.js",
    "tasks.js",
    "panel.css",
    "install.html",
    "tasks.html",
    "plan.html",
    "common.js",
    "fields.js",
    "quick.js",
)
LOCALES = ("zh-CN", "zh-TW", "en-US", "ja-JP", "de-DE", "sv-SE")


def test_panel_javascript():
    js_files = sorted(UI.glob("*.js"))
    assert [p.name for p in js_files] == sorted(f"{page}.js" for page in PAGES)
    for path in js_files:
        subprocess.run(["node", "--check", str(path)], check=True)
    assert all(not (UI / name).exists() for name in LEGACY_ASSETS)


def test_translations():
    catalogs = [
        json.loads((PACKAGE / "i18n" / f"{locale}.json").read_text(encoding="utf-8"))
        for locale in LOCALES
    ]
    assert all(catalog.keys() == catalogs[0].keys() for catalog in catalogs[1:])
    for catalog in catalogs:
        assert catalog
        assert all(
            key.startswith(f"plugins.{NAME}.")
            and isinstance(value, str)
            and value.strip()
            for key, value in catalog.items()
        )


@pytest_asyncio.fixture
async def editor(monkeypatch, tmp_path):
    scripts = ConfigCollection.build([OkwwConfig])
    plans = ConfigCollection.build([OkwwPlanConfig, UniversalPlanConfig])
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
    monkeypatch.setattr(Config, "data_path", tmp_path)
    monkeypatch.setitem(config_manager._collections, "ScriptConfig", scripts)
    monkeypatch.setitem(config_manager._collections, "PlanConfig", plans)
    monkeypatch.setattr(Config, "plugin_registry", registry)
    monkeypatch.setattr(Plugin, "script_types", {record.uid: OkwwAdapter.decl})
    monkeypatch.setattr(
        OkwwConfig, "related_config", {"PlanConfig": plans}, raising=False
    )
    monkeypatch.setattr(
        OkwwUserConfig, "related_config", {"PlanConfig": plans}, raising=False
    )

    gate = CallGate()
    monkeypatch.setitem(Plugin._calls, record.uid, gate)
    frontend = MountedFrontend.load(PACKAGE, NAME, "Okww", "OkwwPlanConfig", gate)
    assert frontend is not None
    assert frontend.diagnostics == []
    assert not frontend.block_pages

    app = FastAPI()
    app.include_router(plugin_router)
    app.include_router(plan_router)
    http = HttpRegistry()
    monkeypatch.setattr(Plugin, "http", http)
    http.bind_app(app)
    http.mount(NAME, [], router=OkwwAdapter.api_router, frontend=frontend, gate=gate)

    script_uid, script = await Config.add_script("Okww")
    _, user = await Config.add_user(str(script_uid))
    _, plan = await Config.add_plan(
        "OkwwPlanConfig", payload={"Info": {"Name": "Test plan"}}
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client, frontend, script, user, plan


@pytest.mark.asyncio
async def test_native_okww_panels_served(editor):
    client, frontend, script, user, plan = editor
    manifest = json.loads((UI / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["pages"] == {
        page: {"web": {"entry": f"{page}.js", "panelApi": 2, "styles": [f"{page}.css"]}}
        for page in PAGES
    }
    assert manifest["bindings"] == [
        {"surface": "script", "scriptType": "Okww", "page": "script"},
        {"surface": "user", "scriptType": "Okww", "page": "user"},
        {"surface": "plan", "planType": "OkwwPlanConfig", "page": "plan"},
    ]
    root = f"/api/plugin/{NAME}/ui/{frontend.revision}"
    for page, entry in zip(PAGES, (script, user, plan)):
        ctx = config_editor_context(entry)
        assert ctx.blocks is None
        assert ctx.frontendSurfaces == {
            page: frontend.surface_mount(name=NAME, page=page)
        }

        js = await client.get(f"{root}/{page}.js")
        css = await client.get(f"{root}/{page}.css")
        for response, media in ((js, "text/javascript"), (css, "text/css")):
            assert response.status_code == 200
            assert response.headers["Content-Type"].startswith(media)
            assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert "__AUTO_MAS_PLUGIN_MODULE__" in js.text
        assert "__AUTO_MAS_HOST__" in js.text
        assert "defineProps(" not in js.text
        assert "defineEmits(" not in js.text
    for name in LEGACY_ASSETS:
        assert (await client.get(f"{root}/{name}")).status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("base", ["native", "shared", "independent"])
async def test_panel_actions(editor, base, tmp_path):
    (tmp_path / "ok-ww.exe").touch()
    app = tmp_path / "data/apps/ok-ww/app.json"
    app.parent.mkdir(parents=True)
    app.write_text("{}", encoding="utf-8")
    scripts = Config.ScriptConfig
    uid = scripts.add(OkwwConfig, payload={"Info": {"RootPath": str(tmp_path)}})
    await scripts.commit()
    script = scripts[uid]
    user_id = script.users.add(OkwwUserConfig, payload={"Info": {"Base": base}})
    await script.users.commit()
    user = script.users[user_id]
    assert isinstance(script, OkwwConfig)
    assert isinstance(user, OkwwUserConfig)

    def actions(entry):
        return {hint["field"]: hint for hint in entry._get_ui_hints().get("action", [])}

    script_actions = actions(script)
    assert {"import_native", "update_game"} <= script_actions.keys()
    user_actions = actions(user)
    assert "edit_native" not in user_actions
    assert user.info.supported_modes == script.info.supported_modes
    assert ("import_native" in user_actions) == (base != "native")


MUTATION_ROUTES = (("PUT", "user", "/task-config", {"kind": "daily", "values": {}}),)

ROUTES = (
    ("GET", "script", "/discover", None),
    ("GET", "user", "/plans", None),
    *MUTATION_ROUTES,
    ("GET", "user", "/task-config?kind=daily&locale=en_US", None),
    ("POST", "user", "/startup-arguments", {"custom": False, "arguments": ""}),
    ("GET", "plan", "/current-slot", None),
    ("GET", "plan", "/configs?day=Monday&locale=ja_JP", None),
)


def editor_request(editor, page):
    _, frontend, script, user, plan = editor
    target = {
        "script": str(script.uid),
        "user": f"{script.uid}/{user.uid}",
        "plan": str(plan.uid),
    }
    return f"/api/plugin/{NAME}/editor/{page}/{target[page]}", {
        "X-Plugin-Ui-Provider": NAME,
        "X-Plugin-Ui-Page": page,
        "X-Plugin-Ui-Activation": frontend.activation_id,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(("method", "page", "suffix", "body"), ROUTES)
async def test_editor_endpoint_authorization(editor, method, page, suffix, body):
    client, _, script, user, plan = editor
    root, headers = editor_request(editor, page)
    for header, status in (
        ("X-Plugin-Ui-Provider", 403),
        ("X-Plugin-Ui-Page", 403),
        ("X-Plugin-Ui-Activation", 409),
    ):
        response = await client.request(
            method, root + suffix, headers={**headers, header: "invalid"}, json=body
        )
        assert response.status_code == status

    uid = {"script": script.uid, "user": user.uid, "plan": plan.uid}[page]
    wrong_target = root.replace(str(uid), str(uuid4()))
    response = await client.request(
        method, wrong_target + suffix, headers=headers, json=body
    )
    assert response.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("locked_target", ["script", "user"])
async def test_editor_mutations_reject_locked_targets(editor, locked_target):
    client, _, script, user, _ = editor
    root, headers = editor_request(editor, "user")
    target = script if locked_target == "script" else user
    ticket = await target.lock_s()
    try:
        for method, _, suffix, body in MUTATION_ROUTES:
            response = await client.request(
                method, root + suffix, headers=headers, json=body
            )
            assert response.status_code == 409
    finally:
        await target.unlock(ticket)


@pytest.mark.asyncio
async def test_editor_user_ownership_and_plans(editor):
    client, _, _, user, plan = editor
    wrong_script, _ = await Config.add_script("Okww")
    root, headers = editor_request(editor, "user")
    response = await client.get(
        f"/api/plugin/{NAME}/editor/user/{wrong_script}/{user.uid}/plans",
        headers=headers,
    )
    assert response.status_code == 404

    foreign = Config.PlanConfig.add(UniversalPlanConfig)
    await Config.PlanConfig.commit()
    response = await client.get(root + "/plans", headers=headers)
    assert response.status_code == 200
    assert response.json() == [{"value": str(plan.uid), "label": "Test plan"}]
    _, plan_headers = editor_request(editor, "plan")
    response = await client.get(
        f"/api/plugin/{NAME}/editor/plan/{foreign}/current-slot", headers=plan_headers
    )
    assert response.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["ALL", "Weekly", "Rotate"])
async def test_current_slot_at_beijing_reset(editor, monkeypatch, mode):
    client, _, _, _, plan = editor
    root, headers = editor_request(editor, "plan")
    plan.Info.Mode = mode
    plan.Info.RotateDays = 5
    await plan.commit()

    class Clock:
        instant = None

        @classmethod
        def now(cls, *, tz):
            return cls.instant.astimezone(tz)

    monkeypatch.setattr(panel_api, "datetime", Clock)
    for minute, day, weekday in ((59, 6, "Sunday"), (0, 7, "Monday")):
        Clock.instant = datetime(
            2026, 12, 7, 3 if minute else 4, minute, tzinfo=timezone(timedelta(hours=8))
        )
        expected = {
            "ALL": "ALL",
            "Weekly": weekday,
            "Rotate": f"Day{datetime(2026, 12, day).toordinal() % 5 + 1}",
        }[mode]
        response = await client.get(root + "/current-slot", headers=headers)
        assert response.status_code == 200
        assert response.json() == {"currentSlot": expected}


@pytest.mark.asyncio
async def test_specialized_editor_reads_and_writes(editor, monkeypatch):
    client, *_ = editor
    monkeypatch.setattr(panel_api, "discover_installations", lambda: [{"path": "test"}])
    root, headers = editor_request(editor, "script")
    response = await client.get(root + "/discover", headers=headers)
    assert response.json() == {"data": [{"path": "test"}]}

    root, headers = editor_request(editor, "user")
    response = await client.get(root + "/task-config?kind=monthly", headers=headers)
    assert response.status_code == 200
    assert any(
        field["name"] == "Monthly Card Time" for field in response.json()["fields"]
    )
    response = await client.put(
        root + "/task-config",
        headers=headers,
        json={"kind": "monthly", "values": {"Monthly Card Time": 18}},
    )
    assert response.status_code == 200
    response = await client.get(root + "/task-config?kind=monthly", headers=headers)
    assert response.json()["values"]["Monthly Card Time"] == 18
    response = await client.post(
        root + "/startup-arguments",
        headers=headers,
        json={"custom": True, "arguments": '-t "DailyTask"'},
    )
    assert response.json()["arguments"] == ["-t", "DailyTask"]

    root, headers = editor_request(editor, "plan")
    response = await client.get(root + "/configs?day=Monday", headers=headers)
    assert response.status_code == 200
    assert {item["kind"] for item in response.json()["data"]} == {
        "daily",
        "echo",
        "nightmare",
        "combat",
        "character",
        "monthly",
    }
    response = await client.get(root + "/configs?day=invalid", headers=headers)
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_host_plan_write_round_trips_shortcuts_and_overrides(editor):
    client, _, _, _, plan = editor
    _, headers = editor_request(editor, "plan")
    key = {
        "WhichToFarm": None,
        "AdditionalTasks": [],
        "FarmNightmareNestForDailyEcho": False,
        "Configs": {"Monthly Card Config.json": {"Monthly Card Time": 18}},
    }

    async def save_and_read():
        response = await client.post(
            "/api/plan/update",
            headers=headers,
            json={"planId": str(plan.uid), "data": {"Monday": {"Key": key}}},
        )
        assert response.json()["code"] == 200
        response = await client.post("/api/plan/get", json={"planId": str(plan.uid)})
        return response.json()["data"][str(plan.uid)]["Monday"]["Key"]

    saved = await save_and_read()
    assert saved["AdditionalTasks"] == []
    assert saved["FarmNightmareNestForDailyEcho"] is False
    assert saved["WhichToFarm"] is None
    assert saved["Configs"] == key["Configs"]

    key.update(AdditionalTasks=None, FarmNightmareNestForDailyEcho=None, Configs={})
    saved = await save_and_read()
    assert saved["AdditionalTasks"] is None
    assert saved["FarmNightmareNestForDailyEcho"] is None
    assert saved["Configs"] == {}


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


def _check_market_metadata(archive):
    [path] = [p for p in archive.namelist() if p.endswith(".dist-info/METADATA")]
    info = BytesParser().parsebytes(archive.read(path))
    for item in info.get_all("Project-URL", []):
        _, url = item.split(",", 1)
        parsed = urlsplit(url.strip())
        assert parsed.scheme in {"https", "http"} and parsed.netloc
    body = info.get_payload(decode=True).decode("utf-8")
    match = re.match(r"^\s*<!--\s*auto-mas:i18n\s+(.*?)\s*-->", body, re.DOTALL)
    assert match, "wheel 缺少插件市场多语言展示声明"
    display = json.loads(match[1])
    for locale in ("zh_CN", "en", "ja"):
        for field in ("display_name_i18n", "description_i18n"):
            value = display[field].get(locale)
            assert isinstance(value, str) and value.strip(), (field, locale)
        tags = display["tags_i18n"].get(locale)
        assert (
            isinstance(tags, list)
            and tags
            and all(isinstance(tag, str) and tag.strip() for tag in tags)
        ), locale


def test_wheel_contains_ui_assets(monkeypatch, tmp_path):
    if os.environ.get("GITHUB_ACTIONS") == "true":
        [wheel] = (SOURCE / "dist").glob("*.whl")
        assert not PACKAGE.is_relative_to(SOURCE / "src")
    else:
        from setuptools.build_meta import build_wheel

        root = tmp_path
        sources = root / "sources"
        sources.mkdir()
        for filename in ("pyproject.toml", "README.md", "LICENSE", "CHANGELOG.md"):
            copy2(SOURCE / filename, sources)
        copytree(SOURCE / "src" / NAME, sources / "src" / NAME)
        with monkeypatch.context() as patch:
            patch.chdir(sources)
            wheel = root / build_wheel(str(root))
    with ZipFile(wheel) as archive:
        _check_market_metadata(archive)
        names = set(archive.namelist())
        assert {f"{NAME}/ui/manifest.json"} | {
            f"{NAME}/ui/{page}.{extension}"
            for page in PAGES
            for extension in ("js", "css")
        } | {f"{NAME}/i18n/{locale}.json" for locale in LOCALES} <= names
        for removed in LEGACY_ASSETS:
            assert f"{NAME}/ui/{removed}" not in names

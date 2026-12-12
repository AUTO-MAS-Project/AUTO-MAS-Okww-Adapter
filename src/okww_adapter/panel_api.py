"""Private routes for the mounted OK-WW editors."""

import asyncio
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from auto_mas_core import Config, Plugin
from auto_mas_core.host.utils import constants as _utils_constants
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from . import api_service
from .config import OkwwConfig, OkwwUserConfig
from .discovery import discover_installations
from .plan import OkwwPlanConfig
from .tools.config_fields import PanelKind

router = APIRouter()
Locale = Literal["zh_CN", "en_US", "ja_JP"]


def authorize(
    request: Request, entry: OkwwConfig | OkwwUserConfig | OkwwPlanConfig, page: str
) -> None:
    if (
        request.headers.get("X-Plugin-Ui-Provider") != "okww_adapter"
        or request.headers.get("X-Plugin-Ui-Page") != page
    ):
        raise HTTPException(403, "面板与配置类型不匹配")
    mount = Plugin.resolve_frontend_surfaces(entry).get(page)
    if mount is None or mount.activationId != request.headers.get(
        "X-Plugin-Ui-Activation"
    ):
        raise HTTPException(409, "插件界面已失效，请重新打开")


def get_script(script_id: UUID) -> OkwwConfig:
    script = Config.ScriptConfig.get(script_id)
    if not isinstance(script, OkwwConfig):
        raise HTTPException(404, "找不到 OK-WW 托管")
    return script


async def script_panel(request: Request, script_id: UUID) -> OkwwConfig:
    script = get_script(script_id)
    authorize(request, script, "script")
    return script


async def user_panel(
    request: Request, script_id: UUID, user_id: UUID
) -> tuple[OkwwConfig, OkwwUserConfig]:
    script = get_script(script_id)
    user = script.users.get(user_id)
    if not isinstance(user, OkwwUserConfig):
        raise HTTPException(404, "找不到此托管下的 OK-WW 账号")
    authorize(request, user, "user")
    return script, user


UserPanel = Annotated[tuple[OkwwConfig, OkwwUserConfig], Depends(user_panel)]


async def writable_user(ctx: UserPanel) -> tuple[OkwwConfig, OkwwUserConfig]:
    script, user = ctx
    if script.is_locked or user.is_locked:
        raise HTTPException(409, "OK-WW 正在运行，请结束任务后编辑")
    return script, user


async def plan_panel(request: Request, plan_id: UUID) -> OkwwPlanConfig:
    plan = Config.PlanConfig.get(plan_id)
    if not isinstance(plan, OkwwPlanConfig):
        raise HTTPException(404, "找不到 OK-WW 计划表")
    authorize(request, plan, "plan")
    return plan


PlanPanel = Annotated[OkwwPlanConfig, Depends(plan_panel)]
WritableUser = Annotated[tuple[OkwwConfig, OkwwUserConfig], Depends(writable_user)]


class TaskConfigPatch(BaseModel):
    kind: PanelKind
    values: dict[str, Any]


class ArgumentsPreview(BaseModel):
    custom: bool
    arguments: str


@router.get("/editor/script/{script_id}/discover")
async def discover(_script: Annotated[OkwwConfig, Depends(script_panel)]):
    try:
        return {"data": await asyncio.to_thread(discover_installations)}
    except OSError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/editor/user/{script_id}/{user_id}/plans")
async def list_plans(_ctx: UserPanel):
    return [
        {"value": str(uid), "label": plan.Info.Name}
        for uid, plan in Config.PlanConfig.items()
        if isinstance(plan, OkwwPlanConfig)
    ]


@router.post("/editor/user/{script_id}/{user_id}/import-config")
async def import_config(ctx: WritableUser):
    script, user = ctx
    try:
        await Config.import_script_config_file(str(script.uid), str(user.uid))
    except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"ok": True}


@router.get("/editor/user/{script_id}/{user_id}/task-config")
async def get_task_config(ctx: UserPanel, kind: PanelKind, locale: Locale = "zh_CN"):
    script, user = ctx
    try:
        values, fields = api_service.describe_task_config(
            str(script.uid), str(user.uid), kind
        )
        labels = api_service.read_config_labels(str(script.uid), locale)
    except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"values": values, "fields": fields, "labels": labels}


@router.put("/editor/user/{script_id}/{user_id}/task-config")
async def put_task_config(ctx: WritableUser, body: TaskConfigPatch):
    script, user = ctx
    try:
        await api_service.save_task_config(
            str(script.uid), str(user.uid), body.kind, body.values
        )
    except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
        status = 409 if script.is_locked or user.is_locked else 422
        raise HTTPException(status, str(exc)) from exc
    return {"ok": True}


@router.post("/editor/user/{script_id}/{user_id}/startup-arguments")
async def startup_arguments(ctx: UserPanel, body: ArgumentsPreview):
    script, _user = ctx
    try:
        arguments, native_switch = api_service.resolve_startup_arguments(
            str(script.uid), custom=body.custom, arguments=body.arguments
        )
    except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"arguments": arguments, "native_switch": native_switch}


@router.get("/editor/plan/{plan_id}/current-slot")
async def current_slot(plan: PlanPanel):
    return {"currentSlot": plan.current_group(datetime.now(tz=_utils_constants.UTC4))}


@router.get("/editor/plan/{plan_id}/configs")
async def plan_configs(plan: PlanPanel, day: str, locale: Locale = "zh_CN"):
    try:
        return {"data": api_service.describe_plan_configs(str(plan.uid), day, locale)}
    except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
        raise HTTPException(422, str(exc)) from exc

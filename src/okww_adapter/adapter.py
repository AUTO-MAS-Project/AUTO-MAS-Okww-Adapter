"""注册 Okww 托管、计划、原生配置会话和游戏维护入口。"""

from pathlib import Path
from typing import Any

from auto_mas_core import Config, ScriptAdapterPlugin, ScriptTypeDecl, TaskMode
from fastapi import APIRouter

from .api import router as editor
from .config import OkwwConfig, OkwwUserConfig
from .discovery import validate_root
from .expander import OkwwExpander, OkwwUpdateExpander
from .panel_api import router as panel_router
from .plan import OkwwPlanConfig
from .tools.config_dir import import_config
from .tools.restore_service import RESTORE_POOLS

router = APIRouter()
router.include_router(
    panel_router, prefix="/api/plugin/okww_adapter", include_in_schema=False
)
router.include_router(
    editor, prefix="/api/plugin/okww_adapter", include_in_schema=False
)
router.include_router(editor, prefix="/api/scripts/okww", include_in_schema=False)


def game_binding_enabled(script: OkwwConfig, patch: dict[str, Any]) -> bool:
    return bool(patch.get("Game", {}).get("Enabled", script.Game.Enabled))


class OkwwAdapter(ScriptAdapterPlugin):
    script_type_key = "Okww"
    api_router = router
    decl = ScriptTypeDecl(
        script_type=OkwwConfig,
        user_type=OkwwUserConfig,
        plan_type=OkwwPlanConfig,
        expander_class=OkwwExpander,
        maintenance_expander=OkwwUpdateExpander,
        supported_modes=(
            TaskMode.AUTO_PROXY,
            TaskMode.SCRIPT_CONFIG,
            TaskMode.SCRIPT_VIEW,
        ),
        activity_game="wutheringwaves",
        game_kinds=("client",),
        game_binding_enabled=game_binding_enabled,
        desktop_session_check=lambda script, elevated: None,
        restore_pools=tuple(RESTORE_POOLS),
        new_user_defaults=lambda: {"Info": {"Base": "native", "IfQuickConfig": False}},
    )

    def validate_update(self, data: dict[str, Any]) -> None:
        path = data.get("Info", {}).get("RootPath")
        if path:
            validate_root(Path(path))

    async def import_config(self, script, target_directory, *, user_id=None):
        await import_config(script, target_directory, user_id=user_id)

    async def pre_enable(self) -> None:
        references = {"PlanConfig": Config.PlanConfig, "games": Config.GameConfig}
        OkwwConfig.related_config = references
        OkwwUserConfig.related_config = references

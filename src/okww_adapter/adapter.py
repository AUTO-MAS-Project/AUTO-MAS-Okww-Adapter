"""注册 Okww 托管、计划、原生配置会话和游戏维护入口。"""

from auto_mas_core import Config, ScriptAdapterPlugin, ScriptTypeDecl, TaskMode
from fastapi import APIRouter

from .api import router as editor
from .config import OkwwConfig, OkwwUserConfig
from .expander import OkwwExpander
from .panel_api import router as panel_router
from .plan import OkwwPlanConfig
from .tools.restore_service import RESTORE_POOLS

router = APIRouter()
router.include_router(
    panel_router, prefix="/api/plugin/okww_adapter", include_in_schema=False
)
router.include_router(
    editor, prefix="/api/plugin/okww_adapter", include_in_schema=False
)


class OkwwAdapter(ScriptAdapterPlugin):
    wants = ("obs.save_replay",)
    script_type_key = "Okww"
    api_router = router
    decl = ScriptTypeDecl(
        script_type=OkwwConfig,
        user_type=OkwwUserConfig,
        plan_type=OkwwPlanConfig,
        expander_class=OkwwExpander,
        supported_modes=(
            TaskMode.AUTO_PROXY,
            TaskMode.SCRIPT_CONFIG,
            TaskMode.SCRIPT_VIEW,
        ),
        activity_game="wutheringwaves",
        execution_session_check=lambda script, context: None,
        restore_pools=tuple(RESTORE_POOLS),
        new_user_defaults=lambda: {
            "info": {"mode": "native", "if_quick_config": False}
        },
    )

    async def pre_enable(self) -> None:
        references = {"PlanConfig": Config.PlanConfig, "games": Config.GameConfig}
        OkwwConfig.related_config = references
        OkwwUserConfig.related_config = references

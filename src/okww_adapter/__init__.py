"""Okww 专项插件。"""

from auto_mas_core import PLUGIN_API_VERSION, Config

for collection, member in (
    (Config.ScriptConfig, "OkwwConfig"),
    (Config.PlanConfig, "OkwwPlanConfig"),
):
    registered = collection.entry_types.get(member)
    if registered is not None and registered.__module__.startswith("app."):
        raise ImportError("当前 AUTO-MAS 仍内置 Okww，请更新到支持独立插件的宿主")

from .adapter import OkwwAdapter as PLUGIN  # noqa: E402

__all__ = ["PLUGIN", "PLUGIN_API_VERSION"]

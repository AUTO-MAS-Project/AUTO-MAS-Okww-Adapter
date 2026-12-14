"""Okww 专项插件。"""

from auto_mas_core import Config

for collection_name, member in (
    ("ScriptConfig", "OkwwConfig"),
    ("PlanConfig", "OkwwPlanConfig"),
):
    collection = getattr(Config, collection_name, None)
    entry_types = getattr(collection, "entry_types", None)
    registered = entry_types.get(member) if hasattr(entry_types, "get") else None
    if registered is not None and registered.__module__.startswith("app."):
        raise ImportError("当前 AUTO-MAS 仍内置 Okww，请更新到支持独立插件的宿主")

from .adapter import OkwwAdapter as PLUGIN  # noqa: E402

__all__ = ["PLUGIN"]

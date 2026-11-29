"""Okww 的排期与原生面板覆写。"""

from __future__ import annotations

import calendar
from datetime import datetime
from typing import Annotated, Any, ClassVar, Literal

from auto_mas_core import PlanEntry
from auto_mas_core.host.config import (
    ConfigGroup,
    DeclarativeBlock,
    PluginBlock,
    Virtual,
    virtual_field,
)
from auto_mas_core.host.models_config_shared import none_as
from auto_mas_core.host.utils import constants as _utils_constants
from pydantic import BeforeValidator, ConfigDict, Field, create_model


class OkwwTaskFields(ConfigGroup):
    AdditionalTasks: list[
        Literal[
            "Check Weekly Garden",
            "Auto Farm all Nightmare Nest",
            "Merge Echo If discarded > 1000",
            "Teleport and Farm 4C Echo",
        ]
    ] = Field(
        default_factory=lambda: ["Check Weekly Garden"],
        description="每日任务后运行的附加任务",
    )

    FarmNightmareNestForDailyEcho: bool = Field(
        default_factory=lambda: True, description="使用梦魇巢穴完成日常声骸"
    )

    MaterialSelection: Literal["Resonator EXP", "Weapon EXP", "Shell Credit"] = Field(
        default_factory=lambda: "Shell Credit", description="模拟领域材料"
    )

    WhichForgeryChallengeToFarm: Annotated[int, Field(ge=1, le=99), none_as(1)] = Field(
        default_factory=lambda: 1, description="凝素领域序号"
    )

    WhichTacetSuppressionToFarm: Annotated[int, Field(ge=1, le=99), none_as(1)] = Field(
        default_factory=lambda: 1, description="无音区序号"
    )

    WhichToFarm: Literal[
        "Tacet Suppression", "Forgery Challenge", "Simulation Challenge"
    ] = Field(
        default_factory=lambda: "Tacet Suppression",
        description="每日任务体力用途（日常任务按账号覆写或绑定计划生效）",
    )


type OkwwPlanPanelFile = Literal[
    "DailyTask.json",
    "FarmEchoTask.json",
    "NightmareNestTask.json",
    "AutoCombatTask.json",
    "Character Config.json",
    "Monthly Card Config.json",
]


# 日常字段只声明一次；计划中的空值表示继承，不把默认值当作当天覆写。
OkwwPlanKey = create_model(
    "OkwwPlanKey",
    __config__=ConfigDict(extra="forbid"),
    Configs=(
        dict[OkwwPlanPanelFile, dict[str, Any]],
        Field(default_factory=dict, description="原生任务配置覆写"),
    ),
    **{
        name: (
            Annotated[field.annotation | None, *metadata]
            if (
                metadata := [
                    item
                    for item in field.metadata
                    if not isinstance(item, BeforeValidator)
                ]
            )
            else field.annotation | None,
            Field(default=None, description=field.description),
        )
        for name, field in OkwwTaskFields.model_fields.items()
    },
)


class OkwwPlanConfig(PlanEntry):
    """按北京时间 04:00 切日，叠加当日任务设置。"""

    class DayFields(ConfigGroup):
        Key: OkwwPlanKey = Field(
            default_factory=lambda: OkwwPlanKey(
                WhichToFarm="Tacet Suppression",
                WhichTacetSuppressionToFarm=1,
                WhichForgeryChallengeToFarm=1,
                MaterialSelection="Shell Credit",
            ),
            description="体力计划参数",
        )

    ALL: DayFields = Field(default_factory=DayFields)
    Monday: DayFields = Field(default_factory=DayFields)
    Tuesday: DayFields = Field(default_factory=DayFields)
    Wednesday: DayFields = Field(default_factory=DayFields)
    Thursday: DayFields = Field(default_factory=DayFields)
    Friday: DayFields = Field(default_factory=DayFields)
    Saturday: DayFields = Field(default_factory=DayFields)
    Sunday: DayFields = Field(default_factory=DayFields)
    Day1: DayFields = Field(default_factory=DayFields)
    Day2: DayFields = Field(default_factory=DayFields)
    Day3: DayFields = Field(default_factory=DayFields)
    Day4: DayFields = Field(default_factory=DayFields)
    Day5: DayFields = Field(default_factory=DayFields)
    Day6: DayFields = Field(default_factory=DayFields)
    Day7: DayFields = Field(default_factory=DayFields)
    Day8: DayFields = Field(default_factory=DayFields)
    Day9: DayFields = Field(default_factory=DayFields)
    Day10: DayFields = Field(default_factory=DayFields)
    Day11: DayFields = Field(default_factory=DayFields)
    Day12: DayFields = Field(default_factory=DayFields)
    Day13: DayFields = Field(default_factory=DayFields)
    Day14: DayFields = Field(default_factory=DayFields)
    Day15: DayFields = Field(default_factory=DayFields)
    Day16: DayFields = Field(default_factory=DayFields)
    Day17: DayFields = Field(default_factory=DayFields)
    Day18: DayFields = Field(default_factory=DayFields)
    Day19: DayFields = Field(default_factory=DayFields)
    Day20: DayFields = Field(default_factory=DayFields)
    Day21: DayFields = Field(default_factory=DayFields)
    Day22: DayFields = Field(default_factory=DayFields)
    Day23: DayFields = Field(default_factory=DayFields)
    Day24: DayFields = Field(default_factory=DayFields)
    Day25: DayFields = Field(default_factory=DayFields)
    Day26: DayFields = Field(default_factory=DayFields)
    Day27: DayFields = Field(default_factory=DayFields)
    Day28: DayFields = Field(default_factory=DayFields)
    Day29: DayFields = Field(default_factory=DayFields)
    Day30: DayFields = Field(default_factory=DayFields)
    Day31: DayFields = Field(default_factory=DayFields)

    class InfoFields(ConfigGroup):
        Name: str = Field(default="新 Okww 计划表", description="计划表名称")
        Mode: Literal["ALL", "Weekly", "Rotate"] = Field(
            default="Weekly", description="计划模式"
        )
        RotateDays: int = Field(default=7, ge=1, le=31, description="轮换天数")

    Info: InfoFields = Field(default_factory=InfoFields)

    @staticmethod
    def day_group_of(day: str) -> str | None:
        if day in ("ALL", *calendar.day_name):
            return day
        if day.isdigit() and 1 <= int(day) <= 31:
            return f"Day{int(day)}"
        return None

    def rotate_days(self) -> int:
        return getattr(self, "Info").RotateDays

    def rotate_group(self, now: datetime) -> str:
        return f"Day{now.date().toordinal() % self.rotate_days() + 1}"

    def current_group(self, now: datetime) -> str:
        mode = getattr(self, "Info").Mode
        if mode == "ALL":
            return "ALL"
        if mode == "Weekly":
            return calendar.day_name[now.weekday()]
        if mode == "Rotate":
            return self.rotate_group(now)
        raise ValueError("非法的计划表模式")

    def get_current_key(self):
        key = getattr(
            self, self.current_group(datetime.now(tz=_utils_constants.UTC4))
        ).Key
        return key.model_dump(exclude_none=True)

    ui_auto_save: ClassVar[bool] = True
    ui_blocks = (
        DeclarativeBlock(("Info",)),
        PluginBlock(
            "plan",
            fallback_groups=(
                "ALL",
                *calendar.day_name,
                *(f"Day{i}" for i in range(1, 32)),
            ),
        ),
    )

    class Metadata(PlanEntry.Info):
        name: Virtual[str] = None

    info: Metadata = Field(default_factory=Metadata)

    @virtual_field("info.name")
    def plugin_name(self):
        return self.Info.Name

    async def update(
        self, other: OkwwPlanConfig, *, check_visibility: bool = True
    ) -> None:
        """只验证本次编辑的日期，旧档中未改动的部分覆写仍可读取和修正。"""
        from .tools.plan import panel_overrides, validate_plan_targets

        for day in other.model_fields_set:
            slot = getattr(other, day)
            if (
                not isinstance(slot, self.DayFields)
                or "Key" not in slot.model_fields_set
            ):
                continue
            panels = panel_overrides(slot.Key.model_dump(exclude_none=True))
            validate_plan_targets(panels)
            hour = panels.get("Monthly Card Config.json", {}).get("Monthly Card Time")
            if hour is not None and (type(hour) is not int or not 0 <= hour <= 23):
                raise ValueError("月卡时间应为 0 至 23 的整数")
        await super().update(other, check_visibility=check_visibility)

    @classmethod
    def normalize_payload(cls, payload):
        data = dict(payload)
        days = data.pop("Days", None)
        if isinstance(days, dict):
            for day, value in days.items():
                if group := cls.day_group_of(str(day).removeprefix("Day")):
                    data[group] = value
        return data

    async def _activate_from_payload(self, payload, *, regenerate_uuids=False):
        await super()._activate_from_payload(
            self.normalize_payload(payload), regenerate_uuids=regenerate_uuids
        )

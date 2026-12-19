"""托管与账号使用原有字段和集合标识。"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any, ClassVar, Literal
from uuid import UUID

from auto_mas_core import (
    Config,
    Plugin,
    ScriptEntry,
    TagItem,
    TaskMode,
    Trigger,
    UserEntry,
)
from auto_mas_core.host.config import (
    ConfigCollection,
    ConfigGroup,
    ExportContext,
    NodeState,
    UiVisibility,
    Virtual,
    collection,
    encrypted,
    legacy,
    ref,
    trigger,
    trigger_field,
    ui,
    ui_visibility,
    virtual_field,
)
from auto_mas_core.host.config_types import (
    CliArgumentString,
    FilePath,
    FolderPath,
    WindowsNameString,
)
from auto_mas_core.host.models_config_queue import Webhook
from auto_mas_core.host.models_config_shared import (
    AccountRunFields,
    AccountRunStatusFields,
    none_as,
    parse_legacy_bool,
)
from auto_mas_core.host.utils import constants as _utils_constants
from pydantic import (
    Field,
    SerializationInfo,
    SerializerFunctionWrapHandler,
    ValidationInfo,
    field_validator,
    model_serializer,
    model_validator,
)

from .client_binding import AccountClientBinding, ClientBinding
from .plan import OkwwPlanConfig, OkwwTaskFields


# 专项自行生成账号标签，不依赖宿主私有展示函数。
def _tag_last_status(status: object) -> str:
    """「上次」标签文案。存储值的默认是「未知」，但从没跑过的用户显示「未知」很怪，
    页面上写成「未运行」；其余状态（成功 / 失败 / 运行中）原样。"""

    text = str(status or "").strip()
    return "未运行" if text in ("", "未知") else text


def _tag_notes(config: Any) -> dict:
    """备注标签。"""
    notes = config.info.notes
    return {
        "text": (f"备注：{notes}" if len(notes) <= 20 else f"备注：{notes[:20]}..."),
        "color": "default",
    }


def _tag_remained_days(config: Any) -> dict:
    """剩余天数标签。"""
    remained_day = config.info.remained_day
    if remained_day == -1:
        tag_color = "default"
    elif remained_day == 0:
        tag_color = "red"
    elif remained_day <= 3:
        tag_color = "orange"
    elif remained_day <= 7:
        tag_color = "yellow"
    elif remained_day <= 30:
        tag_color = "blue"
    else:
        tag_color = "green"
    return {
        "text": (
            f"剩余天数：{remained_day}天" if remained_day >= 0 else "剩余天数：无期限"
        ),
        "color": tag_color,
    }


class OkwwUserConfig(UserEntry):
    "OK-WW 账号配置（ok-script 线）"

    game: Annotated[
        AccountClientBinding, ui(visibility=lambda entry: entry._game_visibility())
    ] = Field(default_factory=AccountClientBinding)

    def _game_visibility(self) -> UiVisibility:
        script = self.parent.parent if self.parent is not None else None
        return (
            UiVisibility.SHOW
            if script is not None and script.Game.Enabled
            else UiVisibility.HIDE
        )

    @ui_visibility("action.import_native")
    def _import_native_visibility(self) -> UiVisibility:
        return (
            UiVisibility.HIDE
            if self.info.mode == _utils_constants.BASE_NATIVE
            else UiVisibility.SHOW
        )

    @trigger_field("action.import_native", finish_on_cancel=True)
    async def import_native(self) -> None:
        from .tools.config_dir import import_native_config

        await import_native_config(self)

    OKWW_TASK_BOOK: ClassVar = {1: "日常"}

    class DataFields(AccountRunFields, AccountRunStatusFields):
        LastTaskName: Literal[
            "", "DailyTask", "CustomTask", "MultiAccountConfigTask"
        ] = Field(
            default="", description="上次运行的 ok-ww 任务名称；空值沿用历史任务序号"
        )

        LastTaskIndex: Annotated[int, Field(ge=0, le=9999)] = Field(
            description="上次运行的 ok-ww 任务序号（-t N）",
            default_factory=lambda: 0,
        )

    Data: DataFields = Field(default_factory=DataFields)

    @model_validator(mode="before")
    @classmethod
    def _prepare_input(cls, value):
        """旧版同时保存了基类默认值和专项设置，读取专项实际使用的值。"""
        if isinstance(value, dict) and ("Info" in value or "Notify" in value):
            value = dict(value)
            if isinstance(value.get("Info"), dict) and isinstance(
                value.get("info"), dict
            ):
                metadata = dict(value["info"])
                for old, current in (
                    ("Base", "mode"),
                    ("Mode", "mode"),
                    ("IfQuickConfig", "if_quick_config"),
                ):
                    if old in value["Info"]:
                        metadata.pop(current, None)
                value["info"] = metadata
            if "Notify" in value:
                value.pop("notify", None)
        return super()._prepare_input(value)

    async def _activate_from_payload(self, payload, *, regenerate_uuids=False):
        await super()._activate_from_payload(
            type(self)._prepare_input(payload), regenerate_uuids=regenerate_uuids
        )

    class Action(ConfigGroup):
        import_native: Trigger = trigger(timeout=300, description="导入原生配置")

    action: Action = Field(default_factory=Action)

    class InfoFields(UserEntry.Info):
        plan_id: Virtual[UUID | str] = None
        config_path: Virtual[str] = None
        name: Annotated[WindowsNameString, legacy(group="Info", name="Name")] = Field(
            default_factory=lambda: "新账号", description="账号名称"
        )
        notes: Annotated[
            str, legacy(group="Info", name="Notes"), ui(widget="textarea")
        ] = Field(default_factory=lambda: "无", description="备注")
        remained_day: Annotated[
            int,
            Field(ge=-1, le=9999),
            none_as(-1),
            legacy(group="Info", name="RemainedDay"),
        ] = Field(default_factory=lambda: -1, description="剩余天数")
        enabled: Annotated[bool, legacy(group="Info", name="Status")] = Field(
            default_factory=lambda: True, description="是否启用"
        )
        if_script_after_task: Annotated[
            bool, legacy(group="Info", name="IfScriptAfterTask")
        ] = Field(default_factory=lambda: False, description="是否在任务后执行脚本")
        if_script_before_task: Annotated[
            bool, legacy(group="Info", name="IfScriptBeforeTask")
        ] = Field(default_factory=lambda: False, description="是否在任务前执行脚本")
        script_after_task: Annotated[
            FilePath, legacy(group="Info", name="ScriptAfterTask")
        ] = Field(default_factory=lambda: None, description="任务后脚本路径")
        script_before_task: Annotated[
            FilePath, legacy(group="Info", name="ScriptBeforeTask")
        ] = Field(default_factory=lambda: None, description="任务前脚本路径")
        plan_mode: Annotated[
            UUID | Literal["Fixed"],
            ref(
                "PlanConfig",
                default="Fixed",
                allow_values=("Fixed",),
                entry_types=(OkwwPlanConfig,),
                display_field="Info.Name",
            ),
            legacy(group="Info", name="PlanMode"),
        ] = Field(default="Fixed", description="固定配置或 Okww 计划表")
        mode: Annotated[
            Literal["shared", "independent", "native"],
            legacy(
                group="Info",
                name="Mode",
                convert=_utils_constants.normalize_base_source,
            ),
            legacy(group="Info", name="Base"),
        ] = Field(
            description="base 来源（shared=共享、independent=独立、native=脚本原生配置）",
            default_factory=lambda: "shared",
        )
        id: Annotated[str, encrypted(), legacy(group="Info", name="Id")] = Field(
            description="账号", default_factory=lambda: ""
        )
        if_quick_config: Annotated[bool, legacy(group="Info", name="IfQuickConfig")] = (
            Field(
                default_factory=lambda: True,
                description="是否启用 MAS 覆写常规配置覆盖高频任务字段",
            )
        )
        server: Annotated[
            Literal["官服", "国际服"], legacy(group="Info", name="Resource")
        ] = Field(default_factory=lambda: "官服", description="游戏服务器")

    info: InfoFields = Field(default_factory=InfoFields)

    class NotifyFields(UserEntry.Notify):
        if_send_statistic: Annotated[
            bool,
            legacy(group="Notify", name="IfSendStatistic"),
            ui(visibility=lambda entry: entry._notify_visibility()),
        ] = Field(default_factory=lambda: False, description="是否发送账号统计信息")
        push_log_mode: Annotated[
            Literal["关闭", "逐条", "汇总"],
            legacy(
                group="Notify",
                name="PushLogEnabled",
                convert=lambda value: "关闭" if value is False else "汇总",
            ),
            legacy(group="Notify", name="PushLogMode"),
            ui(visibility=lambda entry: entry._notify_visibility()),
        ] = Field(
            default_factory=lambda: "汇总",
            description="任务报告节点详情的推送模式（log_box 采集的关键节点）： 关闭 = 不采集；逐条 = 采集并逐条带回时间戳；汇总 = 采集并按状态聚合",
        )

    notify: NotifyFields = Field(default_factory=NotifyFields)

    class TaskFields(OkwwTaskFields):
        NativeConfigs: dict[str, dict[str, Any]] = Field(
            default_factory=dict, description="专项高级面板的原生配置"
        )

        DailyConfig: dict[str, Any] = Field(
            default_factory=dict, description="日常任务原生配置面板"
        )

        FarmEchoConfig: dict[str, Any] = Field(
            default_factory=dict, description="4C 声骸原生配置覆写，空值继承来源配置"
        )

        IfCustomArguments: bool = Field(
            default_factory=lambda: False, description="启用自定义启动参数"
        )
        CustomArguments: str = Field(
            default_factory=lambda: "-t DailyTask",
            description="自定义启动参数，开启后原样传递给 ok-ww",
        )

    Task: TaskFields = Field(default_factory=TaskFields)
    custom_webhooks: Annotated[
        ConfigCollection[Webhook], legacy(group="", name="Notify_CustomWebhooks")
    ] = collection(Webhook)

    def getTags(self) -> list[dict[str, str]]:
        tags = []
        last_status = self.Data.LastProxyStatus
        tags.append(
            {
                "text": f"上次：{_tag_last_status(last_status)}",
                "color": "red" if last_status == "失败" else "green",
            }
        )
        last_task_index = int(self.Data.LastTaskIndex or 0)
        task_label = self.OKWW_TASK_BOOK.get(last_task_index, "未知")
        if self.Data.LastTaskName == "MultiAccountConfigTask":
            task_label = "原生多账号配置"
        elif self.Data.LastTaskName == "CustomTask":
            task_label = "自定义任务"
        tags.append({"text": f"任务：{task_label}", "color": "orange"})
        tags.append(_tag_remained_days(self))
        tags.append(_tag_notes(self))
        return tags

    @virtual_field("info.tags")
    def compute_tags(self) -> list[TagItem]:
        try:
            return [TagItem(**item) for item in self.getTags()]
        except Exception as exc:
            return [TagItem(text=str(exc), color="red")]

    @virtual_field("info.plan_id")
    def plugin_plan(self):
        return "-" if self.info.plan_mode == "Fixed" else self.info.plan_mode

    @virtual_field("info.config_path")
    def plugin_config_path(self):
        users = self.parent
        script = users.parent if users is not None else None
        if script is None:
            return ""
        if self.info.mode == "native":
            return (
                str(script.Info.RootPath / "data/apps/ok-ww/working/configs")
                if script.Info.RootPath
                else ""
            )
        owner = self.uid if self.info.mode == "independent" else "Default"
        return str(Config.data_path / str(script.uid) / str(owner) / "ConfigFile")


class OkwwConfig(ScriptEntry):
    "OK-WW 配置（ok-script 线）"

    game: Annotated[
        ClientBinding,
        ui(
            visibility=lambda entry: (
                UiVisibility.SHOW if entry.Game.Enabled else UiVisibility.HIDE
            )
        ),
    ] = Field(default_factory=ClientBinding)

    class Action(ConfigGroup):
        import_native: Trigger = trigger(timeout=300, description="导入原生配置")
        update_game: Trigger = Field(default=None, description="检查鸣潮客户端更新")

    action: Action = Field(default_factory=Action)

    @trigger_field("action.update_game", finish_on_cancel=True)
    async def update_game(self) -> None:
        from auto_mas_core.host.core import TaskManager

        await TaskManager.start(
            TaskMode.SCRIPT_CONFIG,
            {
                0: {
                    "uid": str(self.uid),
                    "children": {0: {"uid": "default"}},
                    "params": {"operation": "update_game"},
                }
            },
        )

    @ui_visibility("action.import_native")
    def _import_native_visibility(self) -> UiVisibility:
        return UiVisibility.SHOW if self.Info.RootPath else UiVisibility.HIDE

    @trigger_field("action.import_native", finish_on_cancel=True)
    async def import_native(self) -> None:
        from .tools.config_dir import import_native_config

        await import_native_config(self)

    class GameFields(ConfigGroup):
        AccountSwitchMethod: Annotated[
            Literal["NONE", "MAS", "OKWW_SINGLE", "OKWW"],
            legacy(
                group="Game",
                name="AccountSwitch",
                convert=lambda value: "MAS" if parse_legacy_bool(value) else "NONE",
            ),
        ] = Field(
            default="MAS",
            description="账号切换方式：NONE 不切换；MAS 切换（推荐）；OKWW_SINGLE 由脚本逐账号切换、分别运行和重试；OKWW 批量切换并补跑未完成账号",
        )

        Arguments: CliArgumentString = Field(
            default_factory=lambda: "",
            description="鸣潮启动参数（直启默认补充 -krqlv=hd，可用 -krqlv=sd 或 -krqlv=uhd 覆盖，需已安装对应资源）",
        )

        ClientPath: FilePath = Field(
            default_factory=lambda: None,
            description="直启模式下手动指定的客户端程序路径（留空则由启动器路径自动定位）",
        )

        Enabled: bool = Field(
            default_factory=lambda: False, description="是否由 MAS 管理游戏进程"
        )

        IfAutoUpdate: bool = Field(
            default_factory=lambda: True,
            description="任务前是否由 MAS 检查并接管更新游戏",
        )

        Path: FilePath = Field(
            default_factory=lambda: None,
            description="鸣潮官方启动器路径（两种启动方式均由它定位游戏安装目录）",
        )

        Type: Literal["Client", "Launcher"] = Field(
            default_factory=lambda: "Client",
            description="游戏启动方式：Client=直启客户端（资源档位默认 HD，可通过启动参数覆盖），Launcher=经官方启动器 默认值必须排首位：值非法时 correct() 回落到 options[0]",
        )

        UpdateFullSyncLimit: Annotated[int, Field(ge=1, le=9999), none_as(1)] = Field(
            default_factory=lambda: 30,
            description="整文件同步体积上限（GB），超过则中止并提示手动处理",
        )

        WaitTime: Annotated[int, Field(ge=0, le=9999), none_as(0)] = Field(
            default_factory=lambda: 60, description="等待游戏启动时间"
        )

    Game: GameFields = Field(default_factory=GameFields)

    class InfoFields(ConfigGroup):
        Name: str = Field(
            default_factory=lambda: "新 OK-WW 托管", description="托管名称"
        )

        RootPath: FolderPath = Field(
            default_factory=lambda: None, description="OK-WW 脚本根目录"
        )

        @field_validator("RootPath", mode="before")
        @classmethod
        def validate_root_path(
            cls, path: str | Path | None, info: ValidationInfo
        ) -> str | Path | None:
            from .discovery import validate_root

            if info.context and info.context.get("config_update") and path:
                validate_root(Path(path))
            return path

    Info: InfoFields = Field(default_factory=InfoFields)

    class RunFields(ConfigGroup):
        HardTimeLimit: Annotated[int, Field(ge=1, le=9999), none_as(1)] = Field(
            default_factory=lambda: 120,
            description="单账号运行总时限（分钟），包含等待和全部重试",
        )

        ProxyTimesLimit: Annotated[int, Field(ge=0, le=9999), none_as(0)] = Field(
            default_factory=lambda: 0, description="每日代理次数上限"
        )

        RunTimeLimit: Annotated[int, Field(ge=1, le=9999), none_as(1)] = Field(
            default_factory=lambda: 60, description="单次运行超时时间"
        )

        RunTimesLimit: Annotated[int, Field(ge=1, le=9999), none_as(1)] = Field(
            default_factory=lambda: 3, description="单次任务重试次数"
        )

        failure_replay_enabled: Annotated[bool, ui(span=8)] = Field(
            default=False, description="OBS 失败回放"
        )

    Run: RunFields = Field(default_factory=RunFields)

    @ui_visibility("Run.failure_replay_enabled")
    def _failure_replay_visibility(self) -> UiVisibility:
        return (
            UiVisibility.SHOW
            if Plugin.services.get("obs.save_replay") is not None
            else UiVisibility.HIDE
        )

    users: ConfigCollection[OkwwUserConfig] = collection(OkwwUserConfig)

    class Metadata(ScriptEntry.Info):
        name: Virtual[str] = None

    info: Metadata = Field(default_factory=Metadata)

    @virtual_field("info.name")
    def plugin_name(self):
        return self.Info.Name

    @property
    def UserData(self):
        return self.users

    @virtual_field("ui.hints")
    def _get_ui_hints(self):
        hints = super()._get_ui_hints()
        # 游戏路径由绑定目标维护。旧路径和旧下载器的体积限制仍随存档往返。
        hints["Game"] = [
            hint
            for hint in hints["Game"]
            if hint["field"] not in {"Path", "ClientPath", "UpdateFullSyncLimit"}
        ]
        hints["Run"] = [
            hint for hint in hints["Run"] if hint["field"] != "ExecutionSession"
        ]
        for hint in hints["Game"]:
            if not self.Game.Enabled and hint["field"] not in {
                "Enabled",
                "AccountSwitchMethod",
            }:
                hint["editable"] = False
        return hints

    @classmethod
    def normalize_payload(cls, document: dict[str, Any]) -> dict[str, Any]:
        """接手内置托管的账号集合与旧版子集合索引。"""
        data = dict(document)
        if "UserData" in data:
            data.setdefault("users", data.pop("UserData"))
        sub = data.get("SubConfigsInfo")
        if isinstance(sub, dict) and "UserData" in sub:
            sub = dict(sub)
            sub.setdefault("users", sub.pop("UserData"))
            data["SubConfigsInfo"] = sub
        return data

    async def _activate_from_payload(self, payload, *, regenerate_uuids=False):
        await super()._activate_from_payload(
            self.normalize_payload(payload), regenerate_uuids=regenerate_uuids
        )

    @model_serializer(mode="wrap")
    def _serialize(
        self, handler: SerializerFunctionWrapHandler, info: SerializationInfo
    ):
        document = super()._serialize(handler, info)
        if (
            info.mode == "json"
            and ExportContext.from_dump(info.context).audience in ("persist", "export")
            and self.activation_state == NodeState.ACTIVE
        ):
            # 旧宿主仍按 UserData 加载账号；只在框架已经展开集合后写回旧键。
            document["UserData"] = document.pop("users")
        return document

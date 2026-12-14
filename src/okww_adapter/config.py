"""托管与账号使用原有字段和集合标识。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any, ClassVar, Literal
from uuid import UUID

from auto_mas_core import (
    Config,
    DesktopSessionRunFields,
    ScriptEntry,
    TaskMode,
    Trigger,
    UserEntry,
)
from auto_mas_core.host.config import (
    ConfigCollection,
    ConfigGroup,
    DeclarativeBlock,
    ExportContext,
    HostBlock,
    NodeState,
    PluginBlock,
    UiVisibility,
    Virtual,
    collection,
    encrypted,
    legacy,
    ref,
    trigger_field,
    ui,
    ui_visibility,
    virtual_field,
)
from auto_mas_core.host.config_types import CliArgumentString, FilePath, FolderPath
from auto_mas_core.host.models_config_queue import Webhook
from auto_mas_core.host.models_config_shared import (
    AccountNameFields,
    AccountRunFields,
    AccountRunStatusFields,
    AccountScriptHookFields,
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
    notes = config.Info.Notes
    return {
        "text": (f"备注：{notes}" if len(notes) <= 20 else f"备注：{notes[:20]}..."),
        "color": "default",
    }


def _tag_remained_days(config: Any) -> dict:
    """剩余天数标签。"""
    remained_day = config.Info.RemainedDay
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

    @ui_visibility("action.edit_native")
    def _edit_native_visibility(self) -> UiVisibility:
        return self.native_config_visibility()

    @ui_visibility("action.import_native")
    def _import_native_visibility(self) -> UiVisibility:
        return (
            UiVisibility.HIDE
            if self.Info.Base == _utils_constants.BASE_NATIVE
            else UiVisibility.SHOW
        )

    @trigger_field("action.import_native", finish_on_cancel=True)
    async def import_native(self) -> None:
        from .tools.config_dir import import_native_config

        await import_native_config(self)

    ui_auto_save: ClassVar[bool] = True
    ui_blocks = (
        HostBlock("game_binding"),
        DeclarativeBlock(("Info",)),
        DeclarativeBlock(("action",)),
        HostBlock("config_restore"),
        PluginBlock("tasks", fallback_groups=("Task",)),
        DeclarativeBlock(("Notify",)),
        HostBlock("webhooks"),
    )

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

    class InfoFields(AccountNameFields, AccountScriptHookFields):
        PlanMode: Annotated[
            UUID | Literal["Fixed"],
            ref(
                "PlanConfig",
                default="Fixed",
                allow_values=("Fixed",),
                entry_types=(OkwwPlanConfig,),
                display_field="Info.Name",
            ),
        ] = Field(default="Fixed", description="固定配置或 Okww 计划表")

        Base: Annotated[
            Literal["shared", "independent", "native"],
            legacy(
                group="Info",
                name="Mode",
                convert=_utils_constants.normalize_base_source,
            ),
        ] = Field(
            description="base 来源（shared=共享、independent=独立、native=脚本原生配置）",
            default_factory=lambda: "shared",
        )

        Id: Annotated[str, encrypted()] = Field(
            description="账号", default_factory=lambda: ""
        )

        IfQuickConfig: bool = Field(
            default_factory=lambda: True,
            description="是否启用 MAS 覆写常规配置覆盖高频任务字段",
        )

        Resource: Literal["官服", "国际服"] = Field(
            default_factory=lambda: "官服", description="游戏服务器"
        )

    Info: InfoFields = Field(default_factory=InfoFields)

    class NotifyFields(ConfigGroup):
        Enabled: bool = Field(
            default_factory=lambda: False, description="是否启用账号通知"
        )

        IfSendMail: bool = Field(
            default_factory=lambda: False, description="是否发送邮件"
        )

        IfSendStatistic: bool = Field(
            default_factory=lambda: False, description="是否发送账号统计信息"
        )

        IfServerChan: bool = Field(
            default_factory=lambda: False, description="是否启用 Server 酱"
        )

        PushLogMode: Annotated[
            Literal["关闭", "逐条", "汇总"],
            legacy(
                group="Notify",
                name="PushLogEnabled",
                convert=lambda value: "关闭" if value is False else "汇总",
            ),
        ] = Field(
            default_factory=lambda: "汇总",
            description="任务报告节点详情的推送模式（log_box 采集的关键节点）： 关闭 = 不采集；逐条 = 采集并逐条带回时间戳；汇总 = 采集并按状态聚合",
        )

        ServerChanKey: Annotated[str, ui(secret=True)] = Field(
            default_factory=lambda: "", description="Server 酱密钥"
        )

        ToAddress: str = Field(
            default_factory=lambda: "", description="账号通知收件地址"
        )

    Notify: NotifyFields = Field(default_factory=NotifyFields)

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
    Notify_CustomWebhooks: ConfigCollection[Webhook] = collection(Webhook)

    @virtual_field("ui.hints")
    def _get_ui_hints(self):
        hints = super()._get_ui_hints()
        mail = self.Notify.IfSendMail
        server_chan = self.Notify.IfServerChan
        for hint in hints["Notify"]:
            name = hint["field"]
            if name in {"Enabled", "PushLogMode"}:
                continue
            if (
                not self.Notify.Enabled
                or (name == "ToAddress" and not mail)
                or (name == "ServerChanKey" and not server_chan)
            ):
                hint["editable"] = False
        for hint in hints["Info"]:
            name = hint["field"]
            if (name == "ScriptBeforeTask" and not self.Info.IfScriptBeforeTask) or (
                name == "ScriptAfterTask" and not self.Info.IfScriptAfterTask
            ):
                hint["editable"] = False
        return hints

    def getTags(self) -> str:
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
        return json.dumps(tags, ensure_ascii=False)

    @virtual_field("Info.Tag")
    def compute_Info_Tag(self):
        try:
            return self.getTags()
        except Exception as exc:
            return str(exc)

    class Metadata(UserEntry.Info):
        name: Virtual[str] = None
        enabled: Virtual[bool] = None
        plan_id: Virtual[UUID | str] = None
        config_path: Virtual[str] = None

    info: Metadata = Field(default_factory=Metadata)

    @virtual_field("info.name")
    def plugin_name(self):
        return self.Info.Name

    @virtual_field("info.enabled")
    def plugin_enabled(self):
        return self.Info.Status

    @virtual_field("info.plan_id")
    def plugin_plan(self):
        return "-" if self.Info.PlanMode == "Fixed" else self.Info.PlanMode

    @virtual_field("info.config_path")
    def plugin_config_path(self):
        users = self.parent
        script = users.parent if users is not None else None
        if script is None:
            return ""
        if self.Info.Base == "native":
            return (
                str(script.Info.RootPath / "data/apps/ok-ww/working/configs")
                if script.Info.RootPath
                else ""
            )
        owner = self.uid if self.Info.Base == "independent" else "Default"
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

    class Action(ScriptEntry.Action):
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

    @ui_visibility("action.edit_native")
    def _edit_native_visibility(self) -> UiVisibility:
        return self.native_config_visibility()

    @ui_visibility("action.import_native")
    def _import_native_visibility(self) -> UiVisibility:
        return UiVisibility.SHOW if self.Info.RootPath else UiVisibility.HIDE

    @trigger_field("action.import_native", finish_on_cancel=True)
    async def import_native(self) -> None:
        from .tools.config_dir import import_native_config

        await import_native_config(self)

    ui_auto_save: ClassVar[bool] = True
    ui_blocks = (
        PluginBlock("install", fallback_groups=("Info",)),
        DeclarativeBlock(("Game",)),
        HostBlock("game_binding"),
        DeclarativeBlock(("Run",)),
        DeclarativeBlock(("action",)),
    )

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

    class RunFields(DesktopSessionRunFields):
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

    Run: RunFields = Field(default_factory=RunFields)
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

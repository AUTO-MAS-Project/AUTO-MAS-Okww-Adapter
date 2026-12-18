"""在同一物理安装独占期间执行 ok-ww，按真实账号节点记录批次结果。"""

import asyncio
from contextlib import AsyncExitStack, ExitStack, asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime

from auto_mas_core import TaskMode, UiVisibility, UserExpander
from auto_mas_core.devices.task import acquire_configured_device
from auto_mas_core.host.config import config_manager
from auto_mas_core.host.core import GameManager, Notify, Publisher
from auto_mas_core.host.core_notify_report import (
    render_aggregate_push_log,
    render_scatter_push_log,
    render_user_result_text,
)
from auto_mas_core.host.core_notify_task_content import push_maintenance_notice
from auto_mas_core.host.models_notification_report import (
    TaskResultReport,
    UserReportText,
)
from auto_mas_core.host.models_schema import (
    HistoryWrite,
    WSTaskConfigDiscardedData,
    WSTaskNoticeData,
)
from auto_mas_core.host.services import script_install
from auto_mas_core.host.task_client import ClientProcess
from auto_mas_core.host.utils import LOG_TYPE_ERROR, constants, get_logger, log_box
from auto_mas_core.services import wait_until_settled

from .tools.backup_archive import archive_native_backup
from .tools.batch_config import normalize_account_key
from .tools.config_paths import _OKWW_REL_APP_JSON, _OKWW_REL_EXE
from .tools.installation import NativeSnapshot, installation_access

logger = get_logger("OK-WW 调度")


@dataclass
class AccountReport:
    maintenance_skipped: bool = False
    push_log_mode: str = "关闭"
    push_log: list = field(default_factory=list)


class OkwwExpander(UserExpander):
    def __init__(self, script, config, *, device=None):
        super().__init__(script, config, device=device)
        self._manual_update = (
            self.task_info.mode == TaskMode.SCRIPT_CONFIG
            and self.context.params.get("operation") == "update_game"
        )
        self._access = ExitStack()
        self.snapshot = None
        self._ran_proxy = False
        self._stop_unconfirmed = False
        self._keep_native = False
        self._discard_reason = None
        self.reports = {}
        self.begin_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def hold_snapshot(self):
        if not self._stop_unconfirmed:
            self._stop_unconfirmed = True
            script_install.defer_installation_release(self.script_config.Info.RootPath)

    def report_for(self, user):
        return self.reports.setdefault(user.uid, AccountReport())

    def daily_limit_skip_reason(self, entry) -> str | None:
        # 直接运行不中断；旧日期的计数不影响今天的准入。
        limit = self.script_config.Run.ProxyTimesLimit
        if (
            self.task_info.mode == TaskMode.AUTO_PROXY
            and self.task_info.is_queue_task
            and limit != 0
            and entry.Data.LastProxyDate.date()
            == datetime.now(tz=constants.UTC4).date()
            and entry.Data.ProxyTimes >= limit
        ):
            return "今日代理次数已达上限, 跳过该账号"
        return None

    def can_run_user(self, entry):
        return super().can_run_user(entry) and (
            self.task_info.mode != TaskMode.AUTO_PROXY or entry.Info.RemainedDay != 0
        )

    async def prepare(self):
        root = self.script_config.Info.RootPath
        if self._manual_update:
            if not self.script_config.Game.Enabled:
                raise ValueError("请先在托管配置中启用游戏配置")
            if root is not None:
                self._access.enter_context(installation_access(root))
            return
        if (
            root is None
            or not (root / _OKWW_REL_EXE).is_file()
            or not (root / _OKWW_REL_APP_JSON).is_file()
        ):
            raise ValueError("请先设置有效的 OK-WW 脚本路径")
        self._access.enter_context(installation_access(root))
        self.snapshot = NativeSnapshot(root)
        self.snapshot.begin(root)
        try:
            archive_native_backup(self.snapshot.live)
        except OSError as error:
            logger.warning(f"无法归档 OK-WW 原生配置：{error}")

    def build_worker(self, user, config, *, device=None):
        if self._manual_update:
            from .Update import WuwaUpdateTask

            return WuwaUpdateTask(self, user, config, device=None)
        if self.task_info.mode == TaskMode.SCRIPT_CONFIG:
            from .ScriptConfig import ScriptConfigTask

            return ScriptConfigTask(self, user, config, device=device)
        if self.task_info.mode == TaskMode.SCRIPT_VIEW:
            from .ScriptConfig import ScriptViewTask

            return ScriptViewTask(self, user, config, device=device)
        if self.script_config.Game.AccountSwitchMethod in {"OKWW", "OKWW_SINGLE"}:
            from .BatchProxy import BatchProxyTask

            return BatchProxyTask(
                self, user, config, participants=[user], device=device
            )
        from .AutoProxy import AutoProxyTask

        return AutoProxyTask(self, user, config, device=device)

    async def account_ready(self, worker):
        reason = await worker.check_account()
        if reason == "Pass":
            return True
        user = worker.user_info
        status = "跳过" if user.status == "跳过" else "异常"
        await self._record_account_rejection(user, status=status, reason=reason)
        return False

    async def _record_account_rejection(self, user, *, status, reason):
        await self.record_user_state(user, status=status, reason=reason)
        await Publisher.send(
            id=str(self.task_info.uid),
            type="task.notice",
            data=WSTaskNoticeData(
                level="warning" if status == "跳过" else "error", message=reason
            ),
        )

    async def spawn(self, worker):
        if self.task_info.mode == TaskMode.AUTO_PROXY:
            if await self.account_ready(worker):
                await self._run_proxy(worker)
            return
        try:
            await super().spawn(worker)
        finally:
            if not self._manual_update and self.task_info.mode in {
                TaskMode.SCRIPT_CONFIG,
                TaskMode.SCRIPT_VIEW,
            }:
                self._keep_native = worker.native_config_saved
                self._discard_reason = worker.discard_reason

    async def _run_proxy(self, worker):
        # 批量账号预检发生在订阅之前，普通和批量都在设备解析完成后判定。
        if self.script_config.Game.Enabled and worker.device is None:
            for user in getattr(worker, "participants", [worker.user_info]):
                await self.record_user_state(
                    user,
                    status="异常",
                    reason="账号未选择游戏设备，请配置独立设备或继承托管设备",
                )
            return
        self._ran_proxy = True
        try:
            await super().spawn(worker)
        finally:
            if self._stop_unconfirmed:
                raise RuntimeError("脚本进程未确认退出，后续账号已停止")
            self.snapshot.restore()

    @asynccontextmanager
    async def _lock_accounts(self, users):
        remaining = dict.fromkeys(user.info.user_id for user in users)
        if len(remaining) != len(users) or "default" in remaining:
            raise ValueError("OK-WW多实例运行需要不同的真实账号")
        last_message = None
        while True:
            if self.task_info.info.status == "cancelled":
                raise asyncio.CancelledError
            async with AsyncExitStack() as locks:
                locked = []
                for user in users:
                    if user.info.user_id not in remaining:
                        continue
                    entry = self.resolve_user(user)
                    if entry is None:
                        remaining.pop(user.info.user_id)
                        await self.record_user_state(
                            user, status="异常", reason="账号配置已删除或替换"
                        )
                        continue
                    ticket = await entry.try_lock_x(cascade=True)
                    if ticket is None:
                        waiting = user
                        break
                    locks.push_async_callback(entry.unlock, ticket)
                    if self.resolve_user(user) is not entry:
                        remaining.pop(user.info.user_id)
                        await self.record_user_state(
                            user, status="异常", reason="账号配置已删除或替换"
                        )
                    elif not self.can_run_user(entry):
                        remaining.pop(user.info.user_id)
                        await self.record_user_state(
                            user,
                            status="跳过",
                            reason="账号已禁用或剩余天数不足",
                        )
                    else:
                        locked.append((user, entry))
                else:
                    self.report_account_admission(bool(locked))
                    yield tuple(locked)
                    return
            message = f"等待OK-WW批次账号「{waiting.info.name}」释放配置锁。"
            if message != last_message:
                await self.script_info.append_log(message + "\n")
                last_message = message
            await asyncio.sleep(1)

    async def dispatch_users(self, users):
        if (
            self.task_info.mode != TaskMode.AUTO_PROXY
            or self.script_config.Game.AccountSwitchMethod != "OKWW"
        ):
            await super().dispatch_users(users)
            return
        self.report_account_admission(False)
        async with AsyncExitStack() as group_stack:
            if self.account_group_scope is not None:
                entries = await group_stack.enter_async_context(
                    self.account_group_scope(users)
                )
                self.group_entries = dict(entries)
                group_stack.callback(setattr, self, "group_entries", {})
                users = tuple(user for user in users if user.info.user_id in entries)
                if not users:
                    return
            await self._dispatch_okww_batch(users)

    @asynccontextmanager
    async def _batch_game_scope(self, worker):
        config = worker.user_config
        if (
            self.account_game_scope is not None
            and config._ui_visibility("game", "game_id") != UiVisibility.HIDE
            and config.game.game_id != "@parent"
        ):
            # 分身只加载托管设备。独立目标由已有账号租约按号装配，
            # 不能在 RPC 装配前拿回落的绑定或客户端路径分组。
            async with self.account_game_scope(worker.user_info):
                yield
        else:
            yield

    async def _dispatch_okww_batch(self, users):
        from .BatchProxy import batch_run_arguments

        async with self._lock_accounts(users) as locked:
            candidates = []
            keys = set()
            duplicate = False
            for user, config in locked:
                try:
                    batch_run_arguments(config)
                except ValueError as error:
                    await self._record_account_rejection(
                        user, status="异常", reason=f"OK-WW 启动参数错误：{error}"
                    )
                    continue
                # 业务跳过不撤销已成立的账号准入，也不应申请设备。
                if reason := self.daily_limit_skip_reason(config):
                    await self._record_account_rejection(
                        user, status="跳过", reason=reason
                    )
                    continue
                worker = self.build_worker(user, config)
                try:
                    async with self._batch_game_scope(worker):
                        if not await self.account_ready(worker):
                            continue
                        key = normalize_account_key(config.Info.Id)
                    duplicate |= key in keys
                    keys.add(key)
                    candidates.append(worker)
                except (ValueError, OSError, RuntimeError) as error:
                    await self.record_user_state(user, status="异常", reason=str(error))
            if duplicate:
                for worker in candidates:
                    await self.record_user_state(
                        worker.user_info,
                        status="异常",
                        reason="本轮参与账号的 ok-ww 登录标识重复",
                    )
                return
            index = 0
            while index < len(candidates):
                if self.task_info.info.status == "cancelled":
                    raise asyncio.CancelledError
                now = datetime.now(tz=constants.UTC4)
                first = None
                group_key = None
                participants = []
                snapshots = {}
                configs = {}
                while index < len(candidates):
                    candidate = candidates[index]
                    try:
                        panels = candidate.snapshot_panels(now)
                        key = candidate.grouping_key(panels)
                    except (ValueError, OSError) as error:
                        # 安装内的单个账号配置损坏时，其余可运行账号继续参与。
                        await self.record_user_state(
                            candidate.user_info, status="异常", reason=str(error)
                        )
                        index += 1
                        continue
                    if first is None:
                        first, group_key = candidate, key
                    elif key != group_key:
                        break
                    participants.append(candidate.user_info)
                    user_id = candidate.user_info.info.user_id
                    snapshots[user_id] = panels
                    configs[user_id] = candidate.user_config
                    index += 1
                if first is None:
                    continue
                first.participants = participants
                first.panel_snapshots = snapshots
                first.participant_configs = configs
                ticket = None
                game_scope = AsyncExitStack()
                try:
                    try:
                        if (
                            first.user_config._ui_visibility("game", "game_id")
                            == UiVisibility.HIDE
                        ):
                            device = None
                        elif first.user_config.game.game_id == "@parent":
                            device = self.device
                        else:
                            # 预检只短暂取票；正式执行为批次领跑账号重新取得票据。
                            await game_scope.enter_async_context(
                                self._batch_game_scope(first)
                            )
                            ticket, device = await acquire_configured_device(
                                first.user_config,
                                subscriber_id=self.task_info.uid,
                                usage=self.script_info.info.name,
                            )
                        first.device = device
                        first.game_manager = (
                            ClientProcess(device=device)
                            if self.script_config.Game.Enabled
                            else None
                        )
                    except Exception as error:
                        for user in participants:
                            await self.record_user_state(
                                user, status="异常", reason=str(error)
                            )
                            try:
                                await self.history.save_user_history(
                                    [
                                        HistoryWrite(
                                            time=datetime.now().astimezone(),
                                            username=user.info.name,
                                            script_name=self.script_info.info.name,
                                            status="error",
                                            message=f"账号游戏资源准备失败，未进入 OK-WW 批次：{error}",
                                            logs=self.script_info.current.log
                                            + str(error),
                                        )
                                    ],
                                    script=self.script_info,
                                    user=user,
                                    log_warning=logger.warning,
                                    collect_attachments=False,
                                )
                            except Exception as failure:
                                logger.warning(f"资源准备失败历史保存失败：{failure}")
                        continue
                    await self._run_proxy(first)
                finally:

                    async def release_game():
                        try:
                            if ticket is not None:
                                await GameManager.unsubscribe(ticket)
                        finally:
                            await game_scope.aclose()

                    await wait_until_settled(asyncio.create_task(release_game()))

    async def finish(self):
        try:
            if self.snapshot is not None and not self._stop_unconfirmed:
                self.snapshot.finish(keep_native=self._keep_native)
            if self._discard_reason is not None and not self._stop_unconfirmed:
                await Publisher.send(
                    id=str(self.task_info.uid),
                    type="task.config.discarded",
                    data=WSTaskConfigDiscardedData(reason=self._discard_reason),
                )
            if self.task_info.mode != TaskMode.AUTO_PROXY:
                return
            await config_manager.flush()
            users = self.script_info.user_list
            if not users or (
                not self._ran_proxy
                and not any(user.status in {"完成", "跳过"} for user in users)
            ):
                return
            if all(self.report_for(user).maintenance_skipped for user in users):
                self._skipped = "鸣潮正在维护"
                try:
                    await push_maintenance_notice(
                        message=self._skipped, task_info=self.task_info
                    )
                except Exception as error:
                    logger.opt(exception=True).warning(f"发送鸣潮维护通知失败：{error}")
                return
            completed = sum(user.status == "完成" for user in users)
            failed = (
                len(users) - completed - sum(user.status == "跳过" for user in users)
            )
            rows = []
            for user in users:
                summary = self.report_for(user)
                entries = [
                    entry
                    if isinstance(entry, log_box.LogEntry)
                    else log_box.LogEntry.from_legacy(entry)
                    for entry in summary.push_log
                ]
                if not failed:
                    entries = [
                        entry for entry in entries if entry.log_type != LOG_TYPE_ERROR
                    ]
                details = ()
                if summary.push_log_mode != "关闭":
                    render = (
                        render_aggregate_push_log
                        if summary.push_log_mode == "汇总"
                        else render_scatter_push_log
                    )
                    details = tuple(render(entries))
                user.set_completion_details(details)
                rows.append(
                    UserReportText(
                        name=user.name, result=user.result, detail_lines=details
                    )
                )
            result = render_user_result_text(rows)
            if result:
                await self.script_info.append_log("\n" + result)
            report = TaskResultReport.from_message(
                {
                    "title": "自动代理任务报告",
                    "script_name": self.script_info.name or "空白",
                    "start_time": self.begin_time,
                    "end_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "completed_count": completed,
                    "uncompleted_count": failed,
                    "result": result,
                }
            )
            try:
                await Notify.push_proxy_result(
                    title=f"{datetime.now():%m-%d} | {self.script_info.name or '空白'}的自动代理任务报告",
                    report=report,
                    task_info=self.task_info,
                )
            except Exception as error:
                await Publisher.send(
                    id=str(self.task_info.uid),
                    type="task.notice",
                    data=WSTaskNoticeData(
                        level="error", message=f"推送代理结果失败：{error}"
                    ),
                )
        finally:
            self._access.close()

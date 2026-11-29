"""在同一物理安装独占期间执行 ok-ww，按真实账号节点记录批次结果。"""

import asyncio
from contextlib import ExitStack
from dataclasses import dataclass, field
from datetime import datetime

from auto_mas_core import TaskMode, UserExpander
from auto_mas_core.host.config import config_manager
from auto_mas_core.host.core import Notify, Publisher
from auto_mas_core.host.core_notify_report import (
    render_aggregate_push_log,
    render_scatter_push_log,
    render_user_result_text,
)
from auto_mas_core.host.core_notify_task_content import push_maintenance_notice
from auto_mas_core.host.core_ws import protocol
from auto_mas_core.host.models_notification_report import (
    TaskResultReport,
    UserReportText,
)
from auto_mas_core.host.models_schema import WSTaskConfigDiscardedData, WSTaskNoticeData
from auto_mas_core.host.services import script_install
from auto_mas_core.host.utils import LOG_TYPE_ERROR, constants, get_logger, log_box

from .AutoProxy import _OKWW_REL_APP_JSON, _OKWW_REL_EXE, AutoProxyTask
from .BatchProxy import BatchProxyTask
from .ScriptConfig import ScriptConfigTask, ScriptViewTask
from .tools.backup_archive import archive_native_backup
from .tools.batch_config import normalize_account_key
from .tools.installation import NativeSnapshot, installation_access
from .Update import WuwaUpdateTask

logger = get_logger("OK-WW 调度")


@dataclass
class AccountReport:
    maintenance_skipped: bool = False
    push_log_mode: str = "关闭"
    push_log: list = field(default_factory=list)


class OkwwExpander(UserExpander):
    defer_game_session = True
    maintenance = False

    def __init__(self, script, config):
        super().__init__(script, config)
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

    def can_run_user(self, entry):
        return super().can_run_user(entry) and (
            self.task_info.mode != TaskMode.AUTO_PROXY or entry.Info.RemainedDay != 0
        )

    async def prepare(self):
        root = self.script_config.Info.RootPath
        if self.maintenance:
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

    def build_worker(self, user, config):
        if self.maintenance:
            return WuwaUpdateTask(self, user, config)
        if self.task_info.mode == TaskMode.SCRIPT_CONFIG:
            return ScriptConfigTask(self, user, config)
        if self.task_info.mode == TaskMode.SCRIPT_VIEW:
            return ScriptViewTask(self, user, config)
        if self.script_config.Game.AccountSwitchMethod in {"OKWW", "OKWW_SINGLE"}:
            return BatchProxyTask(self, user, config, participants=[user])
        return AutoProxyTask(self, user, config)

    async def account_ready(self, worker):
        reason = await worker.check_account()
        if reason == "Pass":
            return True
        user = worker.user_info
        status = "跳过" if user.status == "跳过" else "异常"
        await self.record_user_state(user, status=status, reason=reason)
        await Publisher.send(
            id=str(self.task_info.uid),
            type=protocol.TASK_NOTICE,
            data=WSTaskNoticeData(
                level="warning" if status == "跳过" else "error", message=reason
            ),
        )
        return False

    async def spawn(self, worker):
        if isinstance(worker, AutoProxyTask):
            if await self.account_ready(worker):
                await self._run_proxy(worker)
            return
        try:
            await super().spawn(worker)
        finally:
            if isinstance(worker, ScriptConfigTask):
                self._keep_native = worker.native_config_saved
                self._discard_reason = worker.discard_reason

    async def _run_proxy(self, worker):
        self._ran_proxy = True
        try:
            await super().spawn(worker)
        finally:
            if self._stop_unconfirmed:
                raise RuntimeError("脚本进程未确认退出，后续账号已停止")
            self.snapshot.restore()

    async def dispatch_users(self, users):
        if (
            self.task_info.mode != TaskMode.AUTO_PROXY
            or self.script_config.Game.AccountSwitchMethod != "OKWW"
        ):
            await super().dispatch_users(users)
            return
        async with self.lock_user_group(users) as locked:
            candidates = []
            keys = set()
            duplicate = False
            for user, config in locked:
                worker = self.build_worker(user, config)
                try:
                    if self.game_session is not None:
                        await self.game_session.select(config)
                    if await self.account_ready(worker):
                        key = normalize_account_key(config.Info.Id)
                        duplicate |= key in keys
                        keys.add(key)
                        candidates.append(worker)
                except (ValueError, OSError, RuntimeError) as error:
                    await self.record_user_state(user, status="异常", reason=str(error))
                finally:
                    if self.game_session is not None:
                        await self.game_session.release()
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
                    snapshots[candidate.user_info.info.user_id] = panels
                    index += 1
                if first is None:
                    continue
                first.participants = participants
                first.panel_snapshots = snapshots
                try:
                    if self.game_session is not None:
                        try:
                            await self.game_session.select(first.user_config)
                        except Exception as error:
                            for user in participants:
                                await self.record_user_state(
                                    user, status="异常", reason=str(error)
                                )
                            continue
                    await self._run_proxy(first)
                finally:
                    if self.game_session is not None:
                        await self.game_session.release()

    async def finish(self):
        try:
            if self.snapshot is not None and not self._stop_unconfirmed:
                self.snapshot.finish(keep_native=self._keep_native)
            if self._discard_reason is not None and not self._stop_unconfirmed:
                await Publisher.send(
                    id=str(self.task_info.uid),
                    type=protocol.TASK_CONFIG_DISCARDED,
                    data=WSTaskConfigDiscardedData(reason=self._discard_reason),
                )
            if self.task_info.mode != TaskMode.AUTO_PROXY or self.maintenance:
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
                    type=protocol.TASK_NOTICE,
                    data=WSTaskNoticeData(
                        level="error", message=f"推送代理结果失败：{error}"
                    ),
                )
        finally:
            self._access.close()


class OkwwUpdateExpander(OkwwExpander):
    maintenance = True

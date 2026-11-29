#   AUTO-MAS: A Multi-Script, Multi-Config Management and Automation Software
#   Copyright © 2025-2026 AUTO-MAS Team
#
#   This file is part of AUTO-MAS.
#
#   AUTO-MAS is free software: you can redistribute it and/or modify
#   it under the terms of the GNU Affero General Public License as
#   published by the Free Software Foundation, either version 3 of
#   the License, or (at your option) any later version.
#
#   AUTO-MAS is distributed in the hope that it will be useful,
#   but WITHOUT ANY WARRANTY; without even the implied warranty of
#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
#   GNU Affero General Public License for more details.
#
#   You should have received a copy of the GNU Affero General Public License
#   along with AUTO-MAS. If not, see <https://www.gnu.org/licenses/>.
import asyncio
import uuid
from contextlib import suppress

from auto_mas_core import ScriptConfigWorker, TaskMode
from auto_mas_core.host.core import Publisher
from auto_mas_core.host.core_ws import protocol
from auto_mas_core.host.models_schema import WSTaskNoticeData
from auto_mas_core.host.utils import (
    BASE_INDEPENDENT,
    BASE_NATIVE,
    BASE_SHARED,
    ProcessManager,
    get_logger,
    process,
)
from auto_mas_core.host.utils import io as _utils_io

from okww_adapter.config import OkwwUserConfig

from .AutoProxy import (
    _OKWW_REL_EXE,
    _OKWW_REL_PYTHONW,
    _configure_okww_launcher,
    _update_json,
)
from .tools.backup_archive import (
    archive_mas_runtime_backup,
    owner_for_mode,
    read_overlay_values,
)
from .tools.config_paths import (
    _OKWW_REL_CONFIG_DIR,
    _okww_config_base,
    _okww_mas_config_dir,
)

logger = get_logger("OK-WW 脚本设置")


class ScriptConfigTask(ScriptConfigWorker):
    mark_user_cancelled = False
    """无参数启动 OK-WW 本体，供用户修改程序设置。

    view_only=True 时为查看会话：只读预览（如「查看历史备份」）——账号级
    会话下发的 MAS 目录即刚恢复的备份（所见即备份），托管级会话跳过下发
    （原生目录即备份）；结束不回写 MAS 配置，原生目录由 manager 的任务前
    快照还原（临时注入，看完还原）。
    """

    def __init__(self, expander, user, config):
        super().__init__(expander, user, config)
        self.panel_user: OkwwUserConfig | None = None
        self.panel_originals: dict[str, bytes | None] = {}
        self.panel_plan: dict[str, dict] = {}

        self.script_config = expander.script_config
        self.view_only = self.mode == TaskMode.SCRIPT_VIEW
        self.cur_user_item = user
        self.process_manager = ProcessManager()
        self.wait_event = asyncio.Event()
        self.crashed = False
        self.native_config_saved = False
        self.discard_reason = None
        self.gui_ready = False
        root_path = self.script_config.Info.RootPath
        if root_path is None:
            raise ValueError("RootPath未配置，请检查路径设置")
        self.root_path = root_path
        self.exe_path = self.root_path / _OKWW_REL_EXE
        self.script_config_path = self.root_path / _OKWW_REL_CONFIG_DIR
        target_user_id = self.cur_user_item.user_id
        mode = BASE_SHARED
        if target_user_id != "Default":
            target_user_config = self.script_config.users[uuid.UUID(target_user_id)]
            mode = _okww_config_base(target_user_config.Info.Base)
        self.use_mas_config = mode != BASE_NATIVE
        # MAS 配置目录 owner（shared 共享 Default、independent 独立目录；native 无 MAS 配置）
        self.mas_owner = (
            owner_for_mode(mode, target_user_id) if self.use_mas_config else None
        )
        # 本会话涉及用户的覆盖层字段（托管级 Default 入口无单一用户，不带侧车）
        self.mas_overlay = (
            read_overlay_values(self.script_config.users[uuid.UUID(target_user_id)])
            if self.use_mas_config and target_user_id != "Default"
            else None
        )
        self.mas_config_dir = (
            _okww_mas_config_dir(self.script_info.script_id, target_user_id, mode)
            if self.use_mas_config
            else None
        )

    async def main_logic(self) -> None:
        await self._kill_processes()
        _configure_okww_launcher(self.root_path)

        # 下发前归档 MAS 配置到账号池（下发源，会话保存会覆盖它；指纹去重，
        # 失败不阻断会话）。native 池由 manager.prepare 在任务级一次性归档
        if self.use_mas_config and self.mas_owner and self.mas_config_dir:
            archive_mas_runtime_backup(
                self.script_info.script_id,
                self.cur_user_item.user_id,
                self.mas_config_dir,
                overlay=self.mas_overlay,
                # 备份标注来源：tri_state 池跨来源恢复靠它切回
                base=(
                    BASE_INDEPENDENT
                    if self.mas_owner == self.cur_user_item.user_id
                    else BASE_SHARED
                ),
            )

        # 查看会话的托管级入口：原生目录即所选备份，跳过下发
        if self.view_only and self.cur_user_item.user_id == "Default":
            logger.info("OK-WW 查看会话跳过配置下发: 原生目录即所选备份")
        elif (
            self.use_mas_config
            and self.mas_config_dir
            and self.mas_config_dir.is_dir()
            and any(item.is_file() for item in self.mas_config_dir.rglob("*"))
        ):
            _utils_io.swap_in_dir(self.mas_config_dir, self.script_config_path)
            _utils_io.mark_native_config_injected(
                self.expander.snapshot.path,
                self.script_config_path,
                script_id=self.expander.snapshot.owner,
            )
        if not self.view_only and self.cur_user_item.user_id != "Default":
            user = self.script_config.users[uuid.UUID(self.cur_user_item.user_id)]
            if user.Info.IfQuickConfig:
                from .tools.config_fields import PANEL_FILES, runtime_panels
                from .tools.plan import plan_panels

                self.panel_user = user
                self.panel_plan = plan_panels(user)
                overrides = runtime_panels(user, planned=self.panel_plan)
                for filename in PANEL_FILES.values():
                    path = self.script_config_path / filename
                    self.panel_originals[filename] = (
                        path.read_bytes() if path.exists() else None
                    )
                    if overrides.get(filename):
                        _update_json(path, overrides[filename])
                _utils_io.mark_native_config_injected(
                    self.expander.snapshot.path,
                    self.script_config_path,
                    script_id=self.expander.snapshot.owner,
                )
        logger.info(f"启动 OK-WW 设置: {self.exe_path}")
        await self.cur_user_item.set_state(status="运行")
        await self.process_manager.open_process(self.exe_path)
        self.gui_ready = True
        await self.wait_event.wait()

    async def finish(self) -> None:
        self.wait_event.set()
        await self._kill_processes()
        for path in (self.exe_path, self.root_path / _OKWW_REL_PYTHONW):
            if not await process.is_process_stopped(path):
                self.expander.hold_snapshot()
                raise RuntimeError("无法确认 OK-WW 设置窗口已退出，保留原始快照")

        # 查看会话：只读预览，不把原生目录回写 MAS 配置（原生现场由 manager
        # 的任务前快照还原）；GUI 内的改动一律丢弃
        if not self.gui_ready or self.crashed:
            return
        intent = self.task_info.native_config_action
        if self.view_only or intent in {"close", "timeout"}:
            if not self.view_only:
                self.discard_reason = "timeout" if intent == "timeout" else "closed"
            logger.success("OK-WW 查看结束（只读，不回写配置）")
            await self.cur_user_item.set_state(status="完成")
            return

        if not self.crashed and self.panel_user is not None:
            from auto_mas_core.host.utils import io

            from .tools.config_fields import PANEL_FILES
            from .tools.plan import account_panel_values, daily_panel_patch

            advanced = dict(self.panel_user.Task.NativeConfigs)
            for kind, filename in PANEL_FILES.items():
                path = self.script_config_path / filename
                if not path.exists():
                    continue
                # 会话跨过 04:00 时，仍按打开窗口时注入的计划字段过滤。
                managed = set(self.panel_plan.get(filename, {}))
                values = io.read_dict_file(path)
                if kind == "daily":
                    for field, value in daily_panel_patch(
                        self.panel_user, values, managed=managed
                    ).items():
                        setattr(self.panel_user.Task, field, value)
                elif kind == "echo":
                    self.panel_user.Task.FarmEchoConfig = account_panel_values(
                        self.panel_user, kind, values, managed=managed
                    )
                else:
                    advanced[filename] = account_panel_values(
                        self.panel_user, kind, values, managed=managed
                    )
            self.panel_user.Task.NativeConfigs = advanced
            await self.panel_user.commit()
            # 面板的原生文件只临时注入，不固化进共享或独立基础来源。
            for filename, original in self.panel_originals.items():
                path = self.script_config_path / filename
                if original is None:
                    path.unlink(missing_ok=True)
                else:
                    _utils_io.atomic_write(path, original)

        if not self.crashed and self.use_mas_config and self.mas_config_dir:
            _configure_okww_launcher(self.root_path)
            if not self.script_config_path.is_dir():
                raise FileNotFoundError(
                    "未找到 OK-WW 配置目录，请先在 OK-WW 中保存设置"
                )
            # 不在这里注入 Basic Options.json：它是运行期 overlay 值，写入后
            # 随即随整目录回写进 base，而配置会话没有还原路径——会把这个非面板
            # 字段永久固化进 base。运行期由 AutoProxy._apply_mas_overrides 覆盖，
            # 任务结束由整目录快照还原，base 只保留用户在 ok-ww GUI 里的设置。
            self.mas_config_dir.parent.mkdir(parents=True, exist_ok=True)
            _utils_io.swap_in_dir(self.script_config_path, self.mas_config_dir)
            logger.success(f"OK-WW 配置已保存到: {self.mas_config_dir}")
            await self.cur_user_item.set_state(status="完成")
        elif not self.crashed:
            logger.success("OK-WW 原生来源配置已由脚本原生 GUI 保存")
            await self.cur_user_item.set_state(status="完成")
            self.native_config_saved = True

    async def on_crash(self, e: Exception) -> None:
        self.crashed = True
        await self.cur_user_item.set_state(status="异常")
        logger.opt(exception=True).warning(f"OK-WW 设置任务出现异常: {e}")
        with suppress(Exception):
            await self._kill_processes()
        await Publisher.send(
            id=self.task_info.task_id,
            type=protocol.TASK_NOTICE,
            data=WSTaskNoticeData(
                level="error", message=f"OK-WW 设置任务出现异常: {e}"
            ),
        )

    async def _kill_processes(self) -> None:
        try:
            await self.process_manager.kill()
        except Exception as e:
            logger.opt(exception=True).warning(f"通过进程管理器中止 OK-WW 失败: {e}")

        for path in (self.exe_path, self.root_path / _OKWW_REL_PYTHONW):
            try:
                await process.kill_process(path)
            except Exception as e:
                logger.opt(exception=True).warning(f"中止 OK-WW 进程失败 ({path}): {e}")


class ScriptViewTask(ScriptConfigTask):
    mode = TaskMode.SCRIPT_VIEW

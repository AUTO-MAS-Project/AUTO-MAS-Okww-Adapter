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
#   but WITHOUT ANY WARRANTY; without even the implied warranty
#   of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See
#   the GNU Affero General Public License for more details.
#
#   You should have received a copy of the GNU Affero General Public License
#   along with AUTO-MAS. If not, see <https://www.gnu.org/licenses/>.

"""OK-WW 账号配置目录初始化：上游脚本默认配置 → MAS 账号配置目录。

MAS 账号配置目录的 owner 由 ``info.mode`` 三态决定（shared=共享 Default、
independent=当前账号独立目录、native=不建 MAS 平行全量配置），统一经
:func:`~app.task.Okww.tools.backup_archive.owner_for_mode` 解析；上游默认
配置取自脚本共享目录内的 ok-ww 原生 working 配置。目录初始化原属
app/core/config.py，迁入本模块由 OK-WW 专项自己维护。
"""

import asyncio
import shutil
import uuid
from pathlib import Path

from auto_mas_core.host.config_errors import ReportableError
from auto_mas_core.host.utils import (
    BASE_INDEPENDENT,
    BASE_NATIVE,
    BASE_SHARED,
    get_logger,
)
from auto_mas_core.host.utils import io as _utils_io

from okww_adapter.config import OkwwConfig, OkwwUserConfig

from .backup_archive import (
    mas_rollback_point,
    read_overlay_values,
    restore_mas_backup,
)
from .config_paths import (
    _OKWW_REL_CONFIG_DIR,
    _okww_config_base,
    _okww_mas_config_dir,
)

logger = get_logger("OK-WW 配置目录")


async def ensure_user_config_dir(
    script_config: OkwwConfig, user_id: str, base: str
) -> Path:
    """从 OK-WW 脚本当前配置初始化 MAS 账号配置目录。

    已存在配置文件时保留账号配置；仅当目标目录为空时复制外部脚本目录中的默认配置。
    shared 来源使用脚本共享目录，independent 来源使用当前账号独立目录。
    本函数只服务 shared/independent 来源的 MAS 目录初始化；native 来源不调用
    ——原生来源直接使用脚本原生配置，MAS 不建平行全量配置。

    Args:
        script_config: 已解析的 OK-WW 脚本配置。
        user_id: OK-WW 账号 ID。
        base: base 来源（shared/independent/native 三态）；本函数只接受 shared /
            independent，旧字面量「简洁」/「详细」仅兼容存量数据，误传 native
            会抛 ValueError。

    Returns:
        MAS 账号配置目录路径。

    Raises:
        TypeError: 脚本不是 OK-WW 类型。
        ValueError: 配置来源非法或目标路径冲突。
        FileNotFoundError: OK-WW 默认配置目录不存在或为空。
    """

    script_id = str(script_config.uid)
    if not isinstance(script_config, OkwwConfig):
        raise TypeError(f"托管配置类型错误: {script_id} 不是 OK-WW 类型")
    base = _okww_config_base(base)
    if base not in (BASE_SHARED, BASE_INDEPENDENT):
        raise ValueError(f"不支持的 OK-WW 配置来源: {base}")
    target_config_dir = _okww_mas_config_dir(script_id, user_id, base)
    if target_config_dir.exists() and not target_config_dir.is_dir():
        raise ValueError(f"OK-WW 账号配置路径不是目录: {target_config_dir}")
    if target_config_dir.is_dir() and any(
        item.is_file() for item in target_config_dir.rglob("*")
    ):
        return target_config_dir

    script_root = script_config.Info.RootPath
    if script_root is None:
        raise ValueError("RootPath未配置，请检查路径设置")
    script_root = script_root.expanduser()
    source_config_dir = script_root / _OKWW_REL_CONFIG_DIR
    if not source_config_dir.is_dir() or not any(
        item.is_file() for item in source_config_dir.rglob("*")
    ):
        raise FileNotFoundError("未找到 OK-WW 默认设置，请先运行一次 OK-WW 并保存设置")

    temporary_path = target_config_dir.with_name(
        f".{target_config_dir.name}.{uuid.uuid4().hex}.tmp"
    )
    try:
        shutil.copytree(source_config_dir, temporary_path)
        target_config_dir.parent.mkdir(parents=True, exist_ok=True)
        _utils_io.force_rmtree(target_config_dir)
        temporary_path.rename(target_config_dir)
    finally:
        _utils_io.force_rmtree(temporary_path)

    logger.info(
        f"已从 OK-WW 脚本默认配置初始化账号配置: {script_id} - {target_config_dir.parent.name}"
    )
    return target_config_dir


async def import_native_config(owner: OkwwConfig | OkwwUserConfig) -> None:
    """使用触发配置的身份与来源导入工作配置，并持锁等待文件操作结束。"""
    from auto_mas_core import Config

    script = (
        owner
        if isinstance(owner, OkwwConfig)
        else (owner.parent.parent if owner.parent is not None else None)
    )
    if (
        not isinstance(script, OkwwConfig)
        or script.deleted
        or Config.ScriptConfig.get(script.uid) is not script
    ):
        raise ReportableError("托管配置已不存在，请刷新后重试")
    ticket = await script.try_lock_x(cascade=True)
    if ticket is None:
        raise ReportableError("托管或账号正在使用，无法导入配置")
    try:
        if owner.deleted or (
            owner is not script and script.users.get(owner.uid) is not owner
        ):
            raise ReportableError("账号配置已不存在，请刷新后重试")
        base = (
            _okww_config_base(owner.info.mode)
            if isinstance(owner, OkwwUserConfig)
            else BASE_SHARED
        )
        if base == BASE_NATIVE:
            raise ReportableError("原生来源直接使用 OK-WW 原有配置，不支持导入")
        directory = "Default" if base == BASE_SHARED else str(owner.uid)
        try:
            target = (
                Config.data_path.resolve() / str(script.uid) / directory / "ConfigFile"
            )
            if target.resolve() != target:
                raise ReportableError("配置导入目录不能指向其他位置")
        except (OSError, RuntimeError) as error:
            raise ReportableError("无法确认配置导入目录，请检查目录权限") from error
        try:
            await asyncio.to_thread(
                _import_config,
                script,
                target,
                base=base,
                account=owner if isinstance(owner, OkwwUserConfig) else None,
            )
        except OSError as error:
            logger.opt(exception=True).warning("OK-WW 原生配置导入失败")
            raise ReportableError(
                "OK-WW 原生配置导入失败，请检查配置目录权限"
            ) from error
    finally:
        await script.unlock(ticket)


def _import_config(
    script: OkwwConfig,
    target_directory: Path,
    *,
    base: str,
    account: OkwwUserConfig | None,
) -> None:
    """覆盖前按账号归档；替换失败时按归档回滚。"""
    script_id = str(script.uid)
    if script.Info.RootPath is None:
        raise ReportableError("请先设置 OK-WW 脚本路径")
    from .installation import original_access

    root = script.Info.RootPath.resolve()
    with original_access(root):
        source_config_dir = root / _OKWW_REL_CONFIG_DIR
        if (
            source_config_dir.resolve() != source_config_dir
            or source_config_dir.is_relative_to(target_directory)
            or target_directory.is_relative_to(source_config_dir)
            or (target_directory.exists() and not target_directory.is_dir())
            or any(
                path.is_symlink() or path.is_junction()
                for directory in (source_config_dir, target_directory)
                for path in directory.rglob("*")
            )
        ):
            raise ReportableError("OK-WW 原生配置目录与导入目标冲突，或包含目录链接")
        if not source_config_dir.is_dir() or not any(
            item.is_file() for item in source_config_dir.rglob("*")
        ):
            raise ReportableError(
                "未找到 OK-WW 默认设置，请先运行一次 OK-WW 并保存设置"
            )

        target_config_dir = target_directory
        owner = target_config_dir.parent.name
        target_config_dir.parent.mkdir(parents=True, exist_ok=True)

        # 托管导入会覆盖共享配置，给每个受影响账号留下独立可见的恢复记录。
        accounts = (
            [account]
            if account is not None
            else [
                user
                for user in script.users.values()
                if _okww_config_base(user.info.mode) == BASE_SHARED
            ]
        )
        rollback = None
        for user in accounts or [None]:
            user_id = str(user.uid) if user is not None else owner
            overlay = read_overlay_values(user) if user is not None else None
            timestamp = mas_rollback_point(
                script_id=script_id,
                user_id=user_id,
                mas_dir=target_config_dir,
                overlay=overlay,
                base=base,
            )
            if timestamp is not None and rollback is None:
                rollback = (user_id, overlay, timestamp)

        temporary_path = target_config_dir.with_name(
            f".{target_config_dir.name}.{uuid.uuid4().hex}.tmp"
        )

        target_touched = False
        try:
            shutil.copytree(source_config_dir, temporary_path)
            target_touched = True
            _utils_io.force_rmtree(target_config_dir)
            temporary_path.rename(target_config_dir)
        except Exception as exc:
            if not target_touched:
                raise ReportableError("导入配置失败，原配置未修改") from exc
            if rollback is None:
                raise ReportableError("导入配置失败，导入前没有可回滚的配置") from exc
            user_id, overlay, rollback_ts = rollback
            try:
                restore_mas_backup(
                    script_id=script_id,
                    user_id=user_id,
                    ts=rollback_ts,
                    mas_dir=target_config_dir,
                    overlay=overlay,
                    base=base,
                )
            except Exception as rollback_exc:
                logger.opt(exception=True).error(
                    f"{script_id} - {owner} 导入失败后回滚失败: {rollback_exc}"
                )
                raise ReportableError(
                    "导入配置失败，自动恢复失败，请从配置恢复页面重试"
                ) from exc
            logger.opt(exception=True).error(
                f"{script_id} - {owner} 导入配置失败，已回滚到备份 {rollback_ts}"
            )
            raise ReportableError("导入配置失败，已恢复到导入前的配置") from exc
        finally:
            _utils_io.force_rmtree(temporary_path)

        logger.info(f"{script_id} - {owner} 已从 OK-WW 目录导入配置文件")

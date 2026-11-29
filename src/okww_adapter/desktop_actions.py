"""通过宿主的分身管道在目标 Windows 会话运行 ok-ww 窗口操作。"""

import json
from pathlib import Path

from auto_mas_core.host.task_desktop_session_worker import (
    request_desktop_action as _request,
)

from .tools.maintenance import GameMaintenanceDetected

MAINTENANCE_RETURN_CODE = 2


async def request_desktop_action(desktop, action, arguments, *, on_log=None):
    return await _request(
        desktop,
        action,
        {**arguments, "plugin_path": str(Path(__file__).resolve().parents[1])},
        on_log=on_log,
    )


async def run_desktop_action(desktop, action, arguments, on_log=None):
    code, value = await request_desktop_action(
        desktop, action, arguments, on_log=on_log
    )
    if code == MAINTENANCE_RETURN_CODE:
        raise GameMaintenanceDetected(str(value))
    return code == 0


async def detect_desktop_maintenance(desktop, action, arguments):
    code, value = await request_desktop_action(desktop, action, arguments)
    if code != 0:
        raise RuntimeError(f"分身游戏画面检测失败 ({code})")
    return value


def run_action(action, arguments, *, on_log):
    from .tools import account_switch, launcher_start

    arguments = dict(arguments)
    for key in ("launcher_path", "client_path"):
        if key in arguments:
            arguments[key] = Path(arguments[key]) if arguments[key] else None

    try:
        if action == "okww_start_game":
            pid = launcher_start.start_game_via_launcher(**arguments, on_log=on_log)
            return 0, json.dumps(pid)
        if action == "okww_has_launcher_window":
            return int(
                not launcher_start.has_launcher_window(arguments["launcher_path"])
            ), None
        if action == "okww_detect_maintenance":
            pids = launcher_start.find_client_pids(
                arguments["client_path"], arguments["launcher_path"]
            )
            return 0, json.dumps(launcher_start.detect_game_maintenance_text(pids))
        if action == "okww_switch_account":
            return int(
                not account_switch.account_switch(**arguments, on_log=on_log)
            ), None
        raise ValueError(f"未知的 ok-ww 桌面动作: {action}")
    except GameMaintenanceDetected as error:
        return MAINTENANCE_RETURN_CODE, json.dumps(error.text)

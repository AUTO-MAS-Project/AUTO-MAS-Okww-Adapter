"""OK-WW 普通模式启动参数。"""

import argparse
import json
from pathlib import Path

from auto_mas_core.host.task_proxy_helpers import split_args
from packaging.version import InvalidVersion, Version


def build_custom_arguments(arguments: str) -> list[str]:
    """按原样拆分用户参数，不补充或替换选项。"""
    return split_args(arguments)


def selects_native_batch(arguments: list[str]) -> bool:
    """按上游 -t/--task 选项识别唯一批次任务，其他启动参数继续透传。"""
    parser = argparse.ArgumentParser(add_help=False, exit_on_error=False)
    parser.add_argument("-t", "--task", action="append")
    # -e 和 -h 可与 -t 合并为短选项，上游 --help 则直接退出。
    parser.add_argument("-e", action="store_true")
    parser.add_argument("-h", action="store_true")
    parser.add_argument("--help", action="store_true")
    try:
        options, _ = parser.parse_known_args(arguments)
    except argparse.ArgumentError:
        return False
    return not options.help and options.task == ["MultiAccountConfigTask"]


def daily_task_argument(script_root: Path) -> str:
    """按已安装版本选择上游支持的日常任务参数。"""
    app_config = json.loads(
        (script_root / "data/apps/ok-ww/app.json").read_text(encoding="utf-8-sig")
    )
    if not isinstance(app_config, dict):
        raise ValueError("OK-WW 启动器配置格式错误，请先在脚本启动器中完成安装或更新")
    raw_version = app_config.get("current_version")
    try:
        version = Version(str(raw_version))
    except InvalidVersion as exc:
        raise ValueError(
            "无法识别 OK-WW 当前版本，请先在脚本启动器中完成安装或更新"
        ) from exc
    # 上游 f09ac771（ok-script 2.0.7b1）；首个含此变更的预发布 tag。
    return "DailyTask" if version >= Version("3.6.7b2") else "1"

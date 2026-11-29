"""从 Windows 卸载记录识别已安装的 ok-ww。"""

import os
import re
from pathlib import Path


def validate_root(root: Path) -> None:
    if not all(
        (root / name).is_file() for name in ("ok-ww.exe", "data/apps/ok-ww/app.json")
    ):
        raise ValueError(
            "请选择同时包含 ok-ww.exe 和 data/apps/ok-ww/app.json 的安装目录"
        )


def _candidate_roots(value: str):
    text = os.path.expandvars(value.strip())
    if not text:
        return
    if text.startswith('"'):
        text = text.partition('"')[2].partition('"')[0]
    else:
        match = re.search(r"\.exe(?=,|\s|$)", text, re.IGNORECASE)
        if match:
            text = text[: match.end()]
    path = Path(text)
    if not path.is_absolute():
        return
    root = path.parent if path.suffix.casefold() == ".exe" else path
    yield root
    yield from list(root.parents)[:2]


def discover_installations() -> list[dict[str, str]]:
    if os.name != "nt":
        raise ValueError("一键发现仅支持 Windows，请手动选择目录")
    import winreg

    uninstall = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    candidates: dict[Path, str] = {}
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                parent = winreg.OpenKey(hive, uninstall, 0, winreg.KEY_READ | view)
            except FileNotFoundError:
                continue
            with parent:
                for index in range(winreg.QueryInfoKey(parent)[0]):
                    key = winreg.EnumKey(parent, index)
                    try:
                        entry = winreg.OpenKey(parent, key)
                    except (FileNotFoundError, PermissionError):
                        continue
                    with entry:
                        values = {}
                        for field in (
                            "DisplayName",
                            "Publisher",
                            "InstallLocation",
                            "DisplayIcon",
                            "UninstallString",
                        ):
                            try:
                                raw, _ = winreg.QueryValueEx(entry, field)
                            except FileNotFoundError:
                                continue
                            if isinstance(raw, str):
                                values[field] = raw
                    identity = (
                        key
                        + values.get("DisplayName", "")
                        + values.get("Publisher", "")
                    )
                    if "okww" not in re.sub(r"[^a-z0-9]", "", identity.casefold()):
                        continue
                    for name in ("InstallLocation", "DisplayIcon", "UninstallString"):
                        for root in _candidate_roots(values.get(name, "")):
                            try:
                                validate_root(root)
                            except ValueError:
                                continue
                            candidates[root.resolve()] = str(root)
                            break
    return [{"path": path} for path in candidates.values()]

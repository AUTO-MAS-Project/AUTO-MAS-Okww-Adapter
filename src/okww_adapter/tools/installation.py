"""锁定同一个物理安装，并在换入账号配置前恢复上次的工作目录。"""

from contextlib import contextmanager
from pathlib import Path

from auto_mas_core.host.core import Config
from auto_mas_core.host.services import script_install
from auto_mas_core.host.utils import io
from auto_mas_core.host.utils_common_process_operations import iter_process_info

from .config_paths import _OKWW_REL_CONFIG_DIR

installation_access = script_install.installation_access


class NativeSnapshot:
    """新快照按物理安装定位。旧快照仅在能唯一对应安装时读入。"""

    def __init__(self, root: Path):
        self.live = root / _OKWW_REL_CONFIG_DIR
        self.path = script_install.record_path(root, "okww-native")
        self.owner = self.path.parent.name
        self.ready = False
        self.original_exists = False

    def recover(self, root: Path) -> None:
        candidates = [(self.path, self.owner)]
        script_config = getattr(Config, "ScriptConfig", None)
        scripts = (
            script_config.values()
            if script_config is not None and hasattr(script_config, "values")
            else ()
        )
        for script in scripts:
            if type(script).__name__ != "OkwwConfig":
                continue
            info = getattr(script, "Info", None)
            root_path = getattr(info, "RootPath", None)
            if not root_path:
                continue
            if root_path.resolve() == root.resolve():
                candidates.append(
                    (Config.data_path / str(script.uid) / "Temp", str(script.uid))
                )
        present = []
        for path, owner in candidates:
            if list(path.parent.glob(f"{path.name}.unresolved*")) or list(
                path.parent.glob(f"{path.name}.legacy*")
            ):
                raise RuntimeError(
                    f"上次 ok-ww 快照归属不明，请核对并移开保留副本后重试：{path.parent}"
                )
            marker = path.with_name(path.name + ".ready.json")
            if path == self.path and path.is_dir() and not marker.exists():
                # 新布局先复制后提交标记。复制中断时还未触碰现场，可安全重试。
                io.clear_native_config_snapshot(path)
                continue
            if path.exists() or marker.exists():
                present.append((path, owner))
        if len(present) > 1:
            raise RuntimeError(
                f"发现多个中断的 ok-ww 配置快照，请核对后恢复：{present}"
            )
        if present:
            self._require_idle(root)
        for path, owner in present:
            saved = io.read_native_config_snapshot(path, expected_script_id=owner)
            if saved is None:
                raise RuntimeError(f"ok-ww 快照缺少有效归属，请核对：{path}")
            if (
                saved.original_exists
                and saved.fingerprint_version == io.NATIVE_CONFIG_FINGERPRINT_VERSION
                and io.dir_fingerprint(path) != saved.baseline
            ):
                raise RuntimeError(f"ok-ww 快照校验失败，保留原件：{path}")
            outcome = io.recover_native_config(
                path, self.live, expected_script_id=owner, preserve_on_mismatch=True
            )
            if outcome in {"skipped", "legacy"}:
                raise RuntimeError(
                    f"现场与 ok-ww 快照不一致，已保留原件，请先核对：{path.parent}"
                )

    @staticmethod
    def _require_idle(root: Path) -> None:
        # 运行进程可能留在另一个桌面会话，仅查询归属、绝不结束其他会话的进程。
        paths = {
            p.name.casefold(): p.resolve()
            for p in (root / "ok-ww.exe", root / "data/apps/ok-ww/python/pythonw.exe")
        }
        for proc, info in iter_process_info(["name", "exe"]):
            path = paths.get(str(info.get("name") or "").casefold())
            if path is None:
                continue
            image = info.get("exe")
            if not image or Path(image).resolve() == path:
                raise RuntimeError(
                    f"请先关闭仍可能占用 ok-ww 配置的进程（PID {proc.pid}），再恢复上次的配置"
                )

    def begin(self, root: Path) -> None:
        self.recover(root)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.original_exists = io.commit_native_config_snapshot(
            self.path, self.live, script_id=self.owner
        )
        if not self.original_exists:
            self.path.mkdir(parents=True, exist_ok=True)
            io.write_native_config_snapshot(
                self.path,
                script_id=self.owner,
                original_exists=False,
                baseline=io.dir_fingerprint(self.live),
            )
        self.ready = True

    def restore(self) -> None:
        if not self.ready:
            return
        if self.original_exists:
            io.swap_in_dir(self.path, self.live)
        elif self.live.exists():
            io.force_rmtree(self.live)
            if self.live.exists():
                raise OSError(f"无法清理 ok-ww 任务期配置：{self.live}")

    def finish(self, *, keep_native: bool) -> None:
        if self.ready:
            if not keep_native:
                self.restore()
            io.clear_native_config_snapshot(self.path)
            self.ready = False


@contextmanager
def original_access(root: Path):
    """归还任务前的原生配置，再允许面板、归档或导入读取它。"""
    with installation_access(root):
        NativeSnapshot(root).recover(root)
        yield

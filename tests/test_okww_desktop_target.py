"""分身用序列化后的路径限定窗口，重启后只接受同一安装的新进程。"""

import os
import shutil
import subprocess
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace

import pytest

from okww_adapter import desktop_actions
from okww_adapter.tools import account_switch as switch
from okww_adapter.tools import launcher_start


def test_launcher_window_and_maintenance_accept_serialized_paths(monkeypatch, tmp_path):
    launcher = tmp_path / "launcher.exe"
    client = tmp_path / "client.exe"
    monkeypatch.setattr(
        launcher_start._game_window, "find_window", lambda *args, **kwargs: None
    )

    def client_pids(client_path, launcher_path):
        assert client_path == client
        assert launcher_path == launcher
        return set()

    monkeypatch.setattr(launcher_start, "find_client_pids", client_pids)
    code, _ = desktop_actions.run_action(
        "okww_has_launcher_window", {"launcher_path": str(launcher)}, on_log=None
    )
    assert code == 1
    code, value = desktop_actions.run_action(
        "okww_detect_maintenance",
        {"launcher_path": str(launcher), "client_path": str(client)},
        on_log=None,
    )
    assert (code, value) == (0, "null")


@pytest.mark.skipif(os.name != "nt", reason="用同名的临时 Windows 进程模拟两个安装")
def test_switch_follows_only_the_selected_install_after_restart(monkeypatch, tmp_path):
    name = "okww-window-fixture.exe"
    monkeypatch.setattr(launcher_start, "_GAME_PROCESS", name)
    monkeypatch.setattr(switch, "_WUWA_PROCESS", name)
    monkeypatch.setattr(switch, "_GAME_WINDOW_WAIT_SECONDS", 3)
    paths = []
    for directory in ("managed", "unrelated"):
        path = tmp_path / directory / name
        path.parent.mkdir()
        shutil.copy2(Path(os.environ["SystemRoot"]) / "System32/cmd.exe", path)
        paths.append(path)
    managed, other = paths
    windows = {}
    activated = []
    gui = SimpleNamespace(
        EnumWindows=lambda visit, arg: [visit(handle, arg) for handle in windows],
        IsWindowVisible=lambda hwnd: hwnd in windows,
        IsWindow=lambda hwnd: hwnd in windows,
        GetClassName=lambda _: switch._WUWA_CLASS,
        GetWindowRect=lambda hwnd: (0, 0, hwnd, hwnd),
    )
    processes = SimpleNamespace(
        GetWindowThreadProcessId=lambda hwnd: (0, windows[hwnd])
    )
    monkeypatch.setattr(
        switch._game_window, "_win32", lambda: (None, None, gui, processes)
    )
    monkeypatch.setattr(switch, "win32gui", gui)
    monkeypatch.setattr(switch, "_activate_window", activated.append)

    with ExitStack() as cleanup:

        def start(path, hwnd):
            process = cleanup.enter_context(
                subprocess.Popen(
                    [str(path), "/d", "/q"],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
            )
            cleanup.callback(process.terminate)
            windows[hwnd] = process.pid
            return process

        old = start(managed, 10)
        start(other, 90)
        launcher = managed.parent / "launcher.exe"
        assert switch._switch_client_path(None, launcher) == managed
        with pytest.raises(RuntimeError, match="指定客户端程序路径"):
            switch._switch_client_path(None, tmp_path / "launcher.exe")
        target = switch._switch_client_path(managed, launcher)
        assert switch._find_game_hwnd(client_path=target, fail_on_exit=True) == 10

        old.terminate()
        old.wait(timeout=5)
        del windows[10]
        assert switch._probe_game_hwnd(target) is None

        def relaunch(_seconds):
            assert 20 not in windows
            start(managed, 20)

        monkeypatch.setattr(switch, "_pause", relaunch)
        assert switch._wait_game_restart(10, lambda _: None, client_path=target) == 20
        assert activated == [20]

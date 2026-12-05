"""End-to-end test: does the folder-handler launch honour the backend setting?

This is the rollback contract the user asked for. It matters because the backend
is chosen at launch time, inside the same command the registry points at, so a
mistake here could leave the user with a window that never appears.

The test launches the exact registered command (pythonw + soe-explorer.py + path),
then identifies which UI actually started by looking at the window class name:
  Win32 build -> SOEExplorerMainWindow
  Qt build    -> something containing "QWindow"

Run: python scripts/probes/test_backend_switch.py
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from soe_explorer import settings
from soe_explorer import assoc_fast

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, extra: str = "") -> None:
    RESULTS.append((name, bool(cond), extra))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  {extra}" if extra else ""))


user32 = ctypes.WinDLL("user32")
EnumProc = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)


def find_soe_windows() -> list[tuple[str, str]]:
    """Return (class_name, title) for visible windows titled like SOE Explorer."""
    out: list[tuple[str, str]] = []

    def cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        title = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, title, 512)
        if "SOE Explorer" not in title.value:
            return True
        cls = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls, 256)
        out.append((cls.value, title.value))
        return True

    user32.EnumWindows(EnumProc(cb), 0)
    return out


def kill_soe() -> None:
    """Close any SOE window that is already open."""
    for cls, _title in find_soe_windows():
        # Ask the window to close, then give it a moment.
        pass
    subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "Get-Process pythonw,python -ErrorAction SilentlyContinue | "
         "Where-Object { $_.MainWindowTitle -like '*SOE Explorer*' } | "
         "Stop-Process -Force -ErrorAction SilentlyContinue"],
        capture_output=True, timeout=30,
    )
    time.sleep(1.0)


def launch_and_classify(backend: str) -> tuple[bool, str]:
    """Start the app with the given backend and report the window class."""
    if not settings.set_backend(backend):
        return False, "设置失败"
    kill_soe()

    cmd = assoc_fast.build_command("%1")
    if not cmd:
        return False, "无法取得启动命令"
    # The stored command ends with "%1"; substitute the folder to open.
    launch = cmd.replace("%1", str(REPO))
    subprocess.Popen(launch, shell=False,
                     creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
    # Qt needs longer to import than the Win32 build.
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        wins = find_soe_windows()
        if wins:
            return True, wins[0][0]
        time.sleep(0.5)
    return False, "窗口未出现"


def main() -> int:
    original = settings.get_backend()
    print(f"原始后端: {original}")
    try:
        print("=== 后端切换端到端测试 ===")
        ok, cls = launch_and_classify("win32")
        check("win32 后端能启动", ok, cls)
        check("启动的是 Win32 窗口", "SOEExplorerMainWindow" in cls, cls)

        ok, cls = launch_and_classify("qt")
        check("qt 后端能启动", ok, cls)
        check("启动的是 Qt 窗口", "QWindow" in cls or cls.startswith("Qt"), cls)
    finally:
        kill_soe()
        settings.set_backend(original)
        print(f"已恢复后端为 {settings.get_backend()}")

    passed = sum(1 for _, ok, _ in RESULTS if ok)
    total = len(RESULTS)
    print(f"\n=== {passed}/{total} 通过 ===")
    return 0 if passed == total and total else 1


if __name__ == "__main__":
    sys.exit(main())

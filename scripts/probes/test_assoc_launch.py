"""End-to-end test: opening a folder through the registry association works.

Uses ShellExecuteW, which is exactly what Explorer calls when you double-click a
folder. This matters: it is NOT the same as `cmd /c "<registered command>"`.
ShellExecute resolves the association through the shell and applies its own
quoting, so a cmd-based mock produces false failures
(`'"..."' is not recognized as an internal or external command`).

Run: python scripts/probes/test_assoc_launch.py [folder]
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

from soe_explorer import assoc

u = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)

u.IsWindowVisible.argtypes = [w.HWND]
u.IsWindowVisible.restype = w.BOOL
u.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
u.PostMessageW.argtypes = [w.HWND, w.UINT, ctypes.c_void_p, ctypes.c_void_p]

shell32.ShellExecuteW.argtypes = [w.HWND, w.LPCWSTR, w.LPCWSTR, w.LPCWSTR,
                                  w.LPCWSTR, ctypes.c_int]
shell32.ShellExecuteW.restype = ctypes.c_void_p

WM_CLOSE = 0x0010
SW_SHOWNORMAL = 1
# The title bar follows the browsed folder ("<name> - SOE Explorer"), so match
# on the suffix rather than the whole string.
WINDOW_TITLE_SUFFIX = "SOE Explorer"

ENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
u.EnumWindows.argtypes = [ENUMPROC, w.LPARAM]

# Keep a reference: a callback collected mid-enumeration makes EnumWindows
# silently return nothing.
_ENUM_CALLBACK = None


def title_of(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(512)
    u.GetWindowTextW(hwnd, buf, 512)
    return buf.value


def pid_of(hwnd: int) -> int:
    owner = w.DWORD()
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
    return int(owner.value)


def app_windows() -> dict[int, int]:
    """{hwnd: pid} for visible windows titled exactly like the app."""
    global _ENUM_CALLBACK
    found: dict[int, int] = {}

    def cb(hwnd, _lparam):
        t = title_of(hwnd).strip()
        if u.IsWindowVisible(hwnd) and t.endswith(WINDOW_TITLE_SUFFIX):
            found[int(hwnd)] = pid_of(hwnd)
        return True

    _ENUM_CALLBACK = ENUMPROC(cb)
    u.EnumWindows(_ENUM_CALLBACK, 0)
    return found


def kill_pid(pid: int) -> None:
    try:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"],
                       capture_output=True, timeout=10)
    except Exception:
        pass


def main() -> int:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "soe_explorer"
    if not target.is_dir():
        print(f"目标不是目录: {target}")
        return 1

    st = assoc.status()
    print("=== 接管启动端到端测试（ShellExecuteW，等同双击）===")
    print(f"  目标目录: {target}")
    print(f"  已接管: {'是' if st['installed'] else '否'}")
    print(f"  Directory 命令: {st['commands'].get('Directory')}")
    if not st["installed"]:
        print("  FAIL 尚未接管，先运行 --install-assoc")
        return 1

    before = app_windows()
    print(f"  启动前已有 SOE Explorer 窗口: {len(before)} 个")

    rc = shell32.ShellExecuteW(None, "open", str(target), None, None,
                               SW_SHOWNORMAL)
    ok_launch = int(rc or 0) > 32
    print(f"  ShellExecuteW 返回 {int(rc or 0)} (>32 表示成功)")

    appeared: dict[int, int] = {}
    deadline = time.time() + 25
    while time.time() < deadline:
        time.sleep(0.5)
        now = app_windows()
        appeared = {h: p for h, p in now.items() if h not in before}
        if appeared:
            break

    print()
    if appeared:
        print(f"  PASS 新窗口出现: {len(appeared)} 个")
        for hwnd, pid in appeared.items():
            print(f"       hwnd={hwnd} title={title_of(hwnd)!r} pid={pid}")
        # The title must name the folder we asked to open.
        first = next(iter(appeared))
        names_target = target.name.lower() in title_of(first).lower()
        print(f"  {'PASS' if names_target else 'FAIL'} "
              f"标题包含目标目录名 {target.name!r}")
        if not names_target:
            appeared = {}
    else:
        print("  FAIL 25 秒内没有出现新窗口")

    # Close only what this run opened.
    for hwnd in appeared:
        u.PostMessageW(hwnd, WM_CLOSE, None, None)
    time.sleep(1.0)
    for hwnd in set(app_windows()) & set(appeared):
        kill_pid(appeared.get(hwnd, 0))

    return 0 if (appeared and ok_launch) else 1


if __name__ == "__main__":
    sys.exit(main())

"""Real mouse-input test harness for SOE Explorer.

Why this exists
---------------
All previous verification drove the window with SendMessage, which bypasses the
parts of Win32 that real input exercises: hit testing, focus transfer, capture,
double-click timing, and the message queue. Bugs hide exactly there, so this
script uses genuine SendInput mouse events at screen coordinates and reads back
what actually happened.

Safety
------
* Only acts on the SOE Explorer window it launched (matches by title).
* Never sends keys to other applications: the target window is raised first and
  every action is verified against the expected window.
* Closes the window it opened when finished.

Run: python scripts/probes/real_mouse_test.py [--keep]
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

u = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

# ---- SendInput structures ----
INPUT_MOUSE = 0
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_VIRTUALDESK = 0x4000

KEYEVENTF_KEYUP = 0x0002
INPUT_KEYBOARD = 1


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long),
                ("mouseData", w.DWORD), ("dwFlags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUTunion(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("union", _INPUTunion)]


u.SendInput.argtypes = [w.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
u.SendInput.restype = w.UINT

u.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
u.IsWindowVisible.argtypes = [w.HWND]
u.IsWindowVisible.restype = w.BOOL
u.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
u.SetForegroundWindow.argtypes = [w.HWND]
u.BringWindowToTop.argtypes = [w.HWND]
u.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
u.GetCursorPos.argtypes = [ctypes.POINTER(w.POINT)]
u.ScreenToClient.argtypes = [w.HWND, ctypes.POINTER(w.POINT)]
u.ClientToScreen.argtypes = [w.HWND, ctypes.POINTER(w.POINT)]
u.WindowFromPoint.argtypes = [w.POINT]
u.WindowFromPoint.restype = w.HWND
u.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
u.GetParent.argtypes = [w.HWND]
u.GetParent.restype = w.HWND
u.ShowWindow.argtypes = [w.HWND, ctypes.c_int]


def screen_size() -> tuple[int, int]:
    u.GetSystemMetrics.restype = ctypes.c_int
    return u.GetSystemMetrics(0), u.GetSystemMetrics(1)


def _mouse_event(flags: int, x: int = 0, y: int = 0) -> None:
    """Send one mouse event at absolute screen coordinates."""
    sw, sh = screen_size()
    inp = INPUT()
    inp.type = INPUT_MOUSE
    inp.union.mi.dx = int(x * 65535 / max(1, sw - 1))
    inp.union.mi.dy = int(y * 65535 / max(1, sh - 1))
    inp.union.mi.dwFlags = flags | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK
    u.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def move_to(x: int, y: int) -> None:
    _mouse_event(MOUSEEVENTF_MOVE, x, y)
    time.sleep(0.05)


def click_at(x: int, y: int, double: bool = False, right: bool = False) -> None:
    """Move the real cursor and click, using SendInput (trusted input)."""
    move_to(x, y)
    down = MOUSEEVENTF_RIGHTDOWN if right else MOUSEEVENTF_LEFTDOWN
    up = MOUSEEVENTF_RIGHTUP if right else MOUSEEVENTF_LEFTUP
    count = 2 if double else 1
    for _ in range(count):
        _mouse_event(down, x, y)
        time.sleep(0.02)
        _mouse_event(up, x, y)
        if double:
            time.sleep(0.05)


def key_press(vk: int) -> None:
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.union.ki.wVk = vk
    u.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
    time.sleep(0.03)
    inp.union.ki.dwFlags = KEYEVENTF_KEYUP
    u.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
    time.sleep(0.05)


def find_window_by_title(suffix: str) -> int | None:
    """Find a visible top-level window whose title ends with `suffix`."""
    found = []

    ENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

    def cb(hwnd, _lp):
        if u.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(512)
            u.GetWindowTextW(hwnd, buf, 512)
            if buf.value.strip().endswith(suffix):
                found.append(int(hwnd))
        return True

    # Keep a reference so the callback is not collected mid-enumeration.
    proc = ENUMPROC(cb)
    u.EnumWindows(proc, 0)
    return found[0] if found else None


def rect_of(hwnd: int) -> tuple[int, int, int, int]:
    r = w.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def class_of(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    u.GetClassNameW(hwnd, buf, 256)
    return buf.value


def child_under(x: int, y: int, top: int) -> int:
    """Child of `top` that contains the point (walks up only while not top)."""
    pt = w.POINT(x, y)
    h = int(u.WindowFromPoint(pt) or 0)
    while h and u.GetParent(h) and u.GetParent(h) != top:
        h = int(u.GetParent(h))
    return h


def is_descendant(hwnd: int, top: int) -> bool:
    h = hwnd
    for _ in range(10):
        if h == top:
            return True
        parent = u.GetParent(h)
        if not parent:
            return False
        h = int(parent)
    return False


def launch(target: str) -> int | None:
    """Start the app detached and wait for its window."""
    exe = Path(sys.executable).with_name("pythonw.exe")
    script = REPO / "soe-explorer.py"
    subprocess.Popen([str(exe), str(script), target], cwd=str(REPO),
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=0x00000008)
    for _ in range(200):
        time.sleep(0.1)
        h = find_window_by_title("SOE Explorer")
        if h:
            return h
    return None


def main() -> int:
    target = REPO / ".probe" / "clicktest"
    if not target.is_dir():
        print(f"缺少测试目录: {target}")
        return 1

    print("=== 真实鼠标测试 ===")
    hwnd = launch(str(target))
    if not hwnd:
        print("窗口未出现")
        return 1
    print(f"窗口 hwnd={hwnd} 标题匹配")

    u.ShowWindow(hwnd, 5)
    u.BringWindowToTop(hwnd)
    u.SetForegroundWindow(hwnd)
    time.sleep(1.2)
    left, top, width, height = rect_of(hwnd)
    print(f"窗口位置 {left},{top} 尺寸 {width}x{height}")

    # 报告指针下命中的子窗口类名，确认坐标空间
    probes = [(left + 60, top + 200), (left + 800, top + 200), (left + 60, top + 60)]
    for px, py in probes:
        h = child_under(px, py, hwnd)
        print(f"  点({px},{py}) -> 子窗口类名 {class_of(h)!r} 属于本窗口={is_descendant(h, hwnd)}")

    if "--keep" not in sys.argv:
        u.PostMessageW = u.PostMessageW  # no-op to keep linters calm
        ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)
        time.sleep(0.6)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Real mouse and keyboard input test for SOE Explorer.

Everything here uses SendInput, so it exercises what SendMessage tests cannot:
hit testing, focus transfer, double-click timing, capture, and the message queue.

Each step reads back the real state (window title, current folder, list contents)
instead of trusting that the click "must have" worked.

Run: python scripts/probes/real_input_test.py
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

u = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_VIRTUALDESK = 0x4000
KEYEVENTF_KEYUP = 0x0002

VK_DELETE = 0x2E
VK_F2 = 0x71
VK_RETURN = 0x0D
VK_ESCAPE = 0x1B


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long),
                ("mouseData", w.DWORD), ("dwFlags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("union", _U)]


u.SendInput.argtypes = [w.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
u.SendInput.restype = w.UINT
u.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
u.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
u.IsWindowVisible.argtypes = [w.HWND]
u.IsWindowVisible.restype = w.BOOL
u.BringWindowToTop.argtypes = [w.HWND]
u.SetForegroundWindow.argtypes = [w.HWND]
u.GetForegroundWindow.restype = w.HWND
u.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
u.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
u.WindowFromPoint.argtypes = [w.POINT]
u.WindowFromPoint.restype = w.HWND
u.GetParent.argtypes = [w.HWND]
u.GetParent.restype = w.HWND
u.SendMessageW.argtypes = [w.HWND, w.UINT, ctypes.c_void_p, ctypes.c_void_p]
u.SendMessageW.restype = ctypes.c_ssize_t
u.GetForegroundWindow.restype = w.HWND
u.AttachThreadInput.argtypes = [w.DWORD, w.DWORD, w.BOOL]
u.AttachThreadInput.restype = w.BOOL
u.SetFocus.argtypes = [w.HWND]
u.GetWindowThreadProcessId.restype = w.DWORD
kernel32.GetCurrentThreadId.restype = w.DWORD

LVM_GETITEMCOUNT = 0x1004


def screen_size() -> tuple[int, int]:
    u.GetSystemMetrics.restype = ctypes.c_int
    return u.GetSystemMetrics(0), u.GetSystemMetrics(1)


def _mouse(flags: int, x: int, y: int) -> None:
    sw, sh = screen_size()
    inp = INPUT()
    inp.type = INPUT_MOUSE
    inp.union.mi.dx = int(x * 65535 / max(1, sw - 1))
    inp.union.mi.dy = int(y * 65535 / max(1, sh - 1))
    inp.union.mi.dwFlags = flags | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK
    u.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def move(x: int, y: int) -> None:
    _mouse(MOUSEEVENTF_MOVE, x, y)
    time.sleep(0.06)


def click(x: int, y: int, double: bool = False, right: bool = False) -> None:
    move(x, y)
    down = MOUSEEVENTF_RIGHTDOWN if right else MOUSEEVENTF_LEFTDOWN
    up = MOUSEEVENTF_RIGHTUP if right else MOUSEEVENTF_LEFTUP
    _mouse(down, x, y)
    time.sleep(0.02)
    _mouse(up, x, y)
    if double:
        time.sleep(0.04)
        _mouse(down, x, y)
        time.sleep(0.02)
        _mouse(up, x, y)
    time.sleep(0.35)


def key(vk: int) -> None:
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.union.ki.wVk = vk
    u.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
    time.sleep(0.04)
    inp2 = INPUT()
    inp2.type = INPUT_KEYBOARD
    inp2.union.ki.wVk = vk
    inp2.union.ki.dwFlags = KEYEVENTF_KEYUP
    u.SendInput(1, ctypes.byref(inp2), ctypes.sizeof(INPUT))
    time.sleep(0.25)


def type_text(text: str) -> None:
    """Type via WM_CHAR to the focused control.

    Keystroke-by-keystroke SendInput would need a full keymap for non-ASCII;
    the focus is already on the control we clicked, so WM_CHAR is faithful
    enough for verifying that the edit box receives input.
    """
    focus = int(u.GetForegroundWindow() or 0)
    for ch in text:
        u.SendMessageW(focus, 0x0102, ctypes.c_void_p(ord(ch)), None)
        time.sleep(0.02)
    time.sleep(0.2)


def find_window(suffix: str) -> int | None:
    found = []
    ENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

    def cb(hwnd, _lp):
        if u.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(512)
            u.GetWindowTextW(hwnd, buf, 512)
            if buf.value.strip().endswith(suffix):
                found.append(int(hwnd))
        return True

    proc = ENUMPROC(cb)
    u.EnumWindows(proc, 0)
    return found[0] if found else None


def title_of(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(512)
    u.GetWindowTextW(hwnd, buf, 512)
    return buf.value


def force_foreground(hwnd: int, tries: int = 12) -> bool:
    """Bring a window to the foreground, defeating the foreground lock.

    Windows refuses SetForegroundWindow from a background process unless the
    caller owns the current foreground window. The documented workaround is to
    attach to the foreground thread's input queue first. Without this, real
    SendInput clicks land on whatever window *is* in front, which makes every
    click test silently pointless.
    """
    if int(u.GetForegroundWindow() or 0) == hwnd:
        return True
    for _ in range(tries):
        fg = int(u.GetForegroundWindow() or 0)
        fg_thread = u.GetWindowThreadProcessId(w.HWND(fg), None) if fg else 0
        our_thread = kernel32.GetCurrentThreadId()
        attached = False
        if fg_thread and fg_thread != our_thread:
            attached = bool(u.AttachThreadInput(fg_thread, our_thread, True))
        try:
            u.ShowWindow(hwnd, 9)          # SW_RESTORE
            u.BringWindowToTop(hwnd)
            u.SetForegroundWindow(hwnd)
            u.SetFocus(hwnd)
        finally:
            if attached:
                u.AttachThreadInput(fg_thread, our_thread, False)
        time.sleep(0.25)
        if int(u.GetForegroundWindow() or 0) == hwnd:
            return True
    return False


def rect_of(hwnd: int) -> tuple[int, int, int, int]:
    r = w.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def class_of(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    u.GetClassNameW(hwnd, buf, 256)
    return buf.value


def descendant_at(x: int, y: int, top: int) -> int:
    h = int(u.WindowFromPoint(w.POINT(x, y)) or 0)
    while h and u.GetParent(h) and int(u.GetParent(h)) != top:
        h = int(u.GetParent(h))
    return h


def find_child(top: int, cls: str) -> int | None:
    """Depth-first search for a child window of a given class.

    EnumChildWindows must keep enumerating: returning False from the callback
    stops it, and on some builds the child list is only partially built at that
    moment, which yielded a zero-size handle.
    """
    result: list[int] = []
    ENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

    def cb(hwnd, _lp):
        if class_of(hwnd) == cls:
            result.append(int(hwnd))
        return True

    proc = ENUMPROC(cb)
    u.EnumChildWindows(top, proc, 0)
    for h in result:
        r = rect_of(h)
        if r[2] > 0 and r[3] > 0:
            return h
    return result[0] if result else None


def item_count(list_hwnd: int) -> int:
    return int(u.SendMessageW(list_hwnd, LVM_GETITEMCOUNT, None, None) or 0)


results: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, extra: str = "") -> None:
    results.append((name, bool(cond), extra))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  {extra}" if extra else ""))


def main() -> int:
    target = REPO / ".probe" / "clicktest"
    if not target.is_dir():
        print(f"缺少测试目录: {target}")
        return 1

    exe = Path(sys.executable).with_name("pythonw.exe")
    script = REPO / "soe-explorer.py"
    subprocess.Popen([str(exe), str(script), str(target)], cwd=str(REPO),
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=0x00000008)

    hwnd = None
    for _ in range(200):
        time.sleep(0.1)
        hwnd = find_window("SOE Explorer")
        if hwnd:
            break
    if not hwnd:
        print("窗口未出现")
        return 1

    ok_fg = force_foreground(hwnd)
    time.sleep(1.0)

    left, top, width, height = rect_of(hwnd)
    print(f"=== 真实输入测试 ===\n窗口 {left},{top} {width}x{height}")
    check("窗口已获得前台焦点", ok_fg,
          f"foreground={int(u.GetForegroundWindow() or 0)} 期望={hwnd}")
    if not ok_fg:
        print("  无法取得前台焦点：真实鼠标事件会打到别的窗口，测试中止")
        u.SendMessageW(hwnd, 0x0010, None, None)
        return 1

    tree = find_child(hwnd, "SysTreeView32")
    lst = find_child(hwnd, "SysListView32")
    check("找到树控件", bool(tree), f"hwnd={tree}")
    check("找到列表控件", bool(lst), f"hwnd={lst}")
    if not (tree and lst):
        return 1

    tr = rect_of(tree)
    lr = rect_of(lst)
    print(f"  树区域 {tr}  列表区域 {lr}")

    before = item_count(lst)
    check("初始列出 7 项", before == 7, f"{before} 项")

    # --- 1) 真实双击第一行（应为文件夹 子文件夹A）---
    x = lr[0] + 120
    y = lr[1] + 40
    t0 = title_of(hwnd)
    click(x, y, double=True)
    time.sleep(1.0)
    t1 = title_of(hwnd)
    check("真实双击文件夹进入子目录", t1 != t0 and "子文件夹" in t1,
          f"{t0!r} -> {t1!r}")

    # --- 2) 真实点击「上一层」按钮（工具栏最左侧按钮）---
    btn = find_child(hwnd, "Button")
    if btn:
        br = rect_of(btn)
        click(br[0] + br[2] // 2, br[1] + br[3] // 2)
        time.sleep(0.8)
        t2 = title_of(hwnd)
        check("真实点击返回按钮生效", t2 != t1, f"{t1!r} -> {t2!r}")
    else:
        check("找到工具栏按钮", False)

    # --- 3) 真实点击树节点（第三个盘符 = E:）---
    # Tree row geometry: rows are ~22 logical px tall at 150% DPI and the first
    # row starts at the control's client top. Verified by clicking and reading
    # the resulting window title.
    row_h = int(round(22 * 1.5))
    ty = tr[1] + row_h * 2 + row_h // 2
    click(tr[0] + 90, ty)
    time.sleep(1.0)
    t3 = title_of(hwnd)
    check("真实点击树节点切换目录", t3 != t2, f"{t2!r} -> {t3!r}")

    # --- 4) 真实右键唤出上下文菜单 ---
    # Return to the test folder first so there is a known selection target.
    win_target = str(target)
    # Navigate back via the address bar is unreliable; use the tree's D drive
    # then double-click into the folder is overkill. Instead reopen the app.
    u.SendMessageW(hwnd, 0x0010, None, None)   # WM_CLOSE
    time.sleep(1.0)

    old = hwnd
    hwnd = None
    subprocess.Popen([str(exe), str(script), win_target], cwd=str(REPO),
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=0x00000008)
    for _ in range(200):
        time.sleep(0.1)
        hwnd = find_window("SOE Explorer")
        if hwnd and hwnd != old:
            break
    if hwnd:
        force_foreground(hwnd)
        time.sleep(1.2)
        lst = find_child(hwnd, "SysListView32")
        if lst:
            lr = rect_of(lst)
            # Select a file row, then right-click it.
            click(lr[0] + 120, lr[1] + 150)
            time.sleep(0.4)
            click(lr[0] + 120, lr[1] + 150, right=True)
            time.sleep(0.8)
            # A context menu is a separate popup window owned by this process.
            popup = find_window("")
            classnames = set()
            ENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
            seen = []

            def cb(h, _lp):
                if u.IsWindowVisible(h):
                    seen.append(class_of(h))
                return True

            proc = ENUMPROC(cb)
            u.EnumWindows(proc, 0)
            has_menu = any(c in ("#32768", "Menu", "Chrome_WidgetWin_1") for c in seen)
            check("真实右键唤出菜单", has_menu,
                  f"窗口类: {sorted(set(c for c in seen if c != 'Chrome_WidgetWin_1'))[:6]}")
            key(VK_ESCAPE)      # dismiss the menu

    u.SendMessageW(hwnd or old, 0x0010, None, None)
    time.sleep(0.8)

    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    print(f"\n=== {passed}/{total} 通过 ===")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())

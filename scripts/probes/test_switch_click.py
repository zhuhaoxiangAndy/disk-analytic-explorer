"""Click the real "换界面" button with the mouse and verify the switch happens.

Previous tests called switch_ui_backend() directly, which never proved the button
is actually wired to it or that a click reaches it. This drives real Windows input
at the button's screen coordinates.

The confirmation dialog is handled by pressing Enter (the default button is "Yes"),
which also exercises the dialog path.

Run: python scripts/probes/test_switch_click.py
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
from soe_explorer.assoc_fast import build_command

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, extra: str = "") -> None:
    RESULTS.append((name, bool(cond), extra))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  {extra}" if extra else ""))


user32 = ctypes.WinDLL("user32")
EnumProc = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)


def find_windows(title_part: str = "SOE Explorer") -> list[tuple[int, str, str]]:
    out: list[tuple[int, str, str]] = []

    def cb(hwnd, _l):
        if not user32.IsWindowVisible(hwnd):
            return True
        t = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, t, 512)
        if title_part not in t.value:
            return True
        c = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, c, 256)
        out.append((int(hwnd), c.value, t.value))
        return True

    user32.EnumWindows(EnumProc(cb), 0)
    return out


def kill_soe() -> None:
    subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "Get-Process pythonw,python -ErrorAction SilentlyContinue | "
         "Where-Object { $_.MainWindowTitle -like '*SOE Explorer*' } | "
         "Stop-Process -Force -ErrorAction SilentlyContinue"],
        capture_output=True, timeout=30)
    time.sleep(1.0)


def click_at(x: int, y: int) -> None:
    user32.SetCursorPos(x, y)
    time.sleep(0.15)
    user32.mouse_event(0x0002, 0, 0, 0, 0)      # LEFTDOWN
    time.sleep(0.06)
    user32.mouse_event(0x0004, 0, 0, 0, 0)      # LEFTUP


def press_enter() -> None:
    user32.keybd_event(0x0D, 0, 0, 0)
    time.sleep(0.05)
    user32.keybd_event(0x0D, 0, 0x0002, 0)


def main() -> int:
    original = settings.get_backend()
    print(f"原始后端: {original}")
    try:
        # Start in the Win32 build so the button under test is the Win32 one.
        settings.set_backend("win32")
        kill_soe()
        cmd = build_command(str(REPO))
        subprocess.Popen(cmd, shell=False,
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))

        wins = []
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            wins = find_windows()
            if wins:
                break
            time.sleep(0.5)

        print("=== 真实点击「换界面」按钮 ===")
        check("Win32 窗口已打开", bool(wins),
              wins[0][1] if wins else "未出现")
        if not wins:
            return 1
        hwnd, cls, _title = wins[0]

        # Locate the button by walking the child windows for the label text.
        buttons: list[tuple[int, str]] = []

        def child_cb(h, _l):
            b = ctypes.create_unicode_buffer(128)
            user32.GetWindowTextW(h, b, 128)
            if b.value:
                buttons.append((int(h), b.value))
            return True

        ChildProc = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        user32.EnumChildWindows(hwnd, ChildProc(child_cb), 0)
        labels = [t for _h, t in buttons]
        check("命令栏含「换界面」按钮", "换界面" in labels,
              f"{len(labels)} 个子控件")

        target = next(((h, t) for h, t in buttons if t == "换界面"), None)
        if target is None:
            check("定位到按钮", False)
            return 1
        bh, _bt = target

        rect = w.RECT()
        user32.GetWindowRect(bh, ctypes.byref(rect))
        cx = (rect.left + rect.right) // 2
        cy = (rect.top + rect.bottom) // 2
        check("按钮有可点击的位置", cx > 0 and cy > 0, f"({cx},{cy})")

        user32.SetForegroundWindow(hwnd)
        time.sleep(0.4)
        click_at(cx, cy)
        time.sleep(1.5)

        # Is a confirmation dialog up? It is a separate top-level window owned by
        # the same process, titled 「切换界面」.
        dialogs = find_windows("切换界面")
        check("点击后弹出确认框", bool(dialogs),
              dialogs[0][1] if dialogs else "未出现")
        if dialogs:
            dh = dialogs[0][0]
            user32.SetForegroundWindow(dh)
            time.sleep(0.3)
            # Press the "Yes" button directly rather than relying on focus.
            dlg_buttons: list[tuple[int, str]] = []

            def db_cb(h, _l):
                b = ctypes.create_unicode_buffer(128)
                user32.GetWindowTextW(h, b, 128)
                if b.value:
                    dlg_buttons.append((int(h), b.value))
                return True

            ChildProc2 = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
            user32.EnumChildWindows(dh, ChildProc2(db_cb), 0)
            check("确认框里有「是」按钮",
                  any("是" in t for _h, t in dlg_buttons),
                  f"{[t for _h, t in dlg_buttons]}")
            yes = next(((h, t) for h, t in dlg_buttons if "是" in t), None)
            if yes:
                r2 = w.RECT()
                user32.GetWindowRect(yes[0], ctypes.byref(r2))
                click_at((r2.left + r2.right) // 2, (r2.top + r2.bottom) // 2)
            else:
                press_enter()
        time.sleep(7.0)

        after = settings.get_backend()
        check("点击后后端已切换为 qt", after == "qt", after)

        wins2 = find_windows()
        check("切换后仍有窗口", bool(wins2),
              wins2[0][1] if wins2 else "无")
        if wins2:
            check("切换后是 Qt 窗口", "QWindow" in wins2[0][1], wins2[0][1])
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

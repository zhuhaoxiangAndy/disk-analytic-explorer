"""Drive the Qt build with real Windows mouse and keyboard input.

Every Qt test so far called methods directly. That cannot catch the failures that
actually hurt a user: a button that is not where it looks, a shortcut swallowed by
another widget, a double-click that never arrives. This posts real input at real
screen coordinates and checks the resulting state.

Run: python scripts/probes/test_qt_real_input.py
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

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer, Qt, QPoint

from soe_explorer.app import Controller
from soe_explorer.qt_app import ExplorerWindow

user32 = ctypes.WinDLL("user32")
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.mouse_event.argtypes = [w.DWORD, w.DWORD, w.DWORD, w.DWORD, ctypes.c_size_t]
user32.keybd_event.argtypes = [w.BYTE, w.BYTE, w.DWORD, ctypes.c_size_t]
user32.SetForegroundWindow.argtypes = [w.HWND]
kernel32 = ctypes.WinDLL("kernel32")
user32.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
user32.GetWindowThreadProcessId.restype = w.DWORD
kernel32.GetCurrentThreadId.restype = w.DWORD
user32.AttachThreadInput.argtypes = [w.DWORD, w.DWORD, w.BOOL]


def force_foreground(hwnd: int) -> bool:
    """Bring a window to the foreground, defeating Windows' foreground lock.

    SetForegroundWindow alone fails when our process is not already foreground:
    the call returns 0 and every synthesized key/mouse event lands on whatever
    window happens to be in front, which silently makes an input test meaningless.
    Attaching to the foreground thread's input queue lifts that restriction.
    """
    fg = user32.GetForegroundWindow()
    if fg == hwnd:
        return True
    target_tid = user32.GetWindowThreadProcessId(hwnd, None)
    fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    cur = kernel32.GetCurrentThreadId()
    attached = []
    for tid in {fg_tid, cur}:
        if tid and tid != target_tid:
            if user32.AttachThreadInput(tid, target_tid, True):
                attached.append(tid)
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        user32.SetFocus(hwnd)
    finally:
        for tid in attached:
            user32.AttachThreadInput(tid, target_tid, False)
    return user32.GetForegroundWindow() == hwnd

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, extra: str = "") -> None:
    RESULTS.append((name, bool(cond), extra))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  {extra}" if extra else ""))


def click(x: int, y: int, double: bool = False) -> None:
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.12)
    for _ in range(2 if double else 1):
        user32.mouse_event(0x0002, 0, 0, 0, 0)      # LEFTDOWN
        time.sleep(0.03)
        user32.mouse_event(0x0004, 0, 0, 0, 0)      # LEFTUP
        time.sleep(0.05)


VK = {"ctrl": 0x11, "shift": 0x10, "esc": 0x1B, "enter": 0x0D, "f5": 0x74,
      "a": 0x41, "l": 0x4C, "t": 0x54, "w": 0x57, "back": 0x08}


def key(name: str, ctrl: bool = False, shift: bool = False) -> None:
    if ctrl:
        user32.keybd_event(VK["ctrl"], 0, 0, 0)
    if shift:
        user32.keybd_event(VK["shift"], 0, 0, 0)
    user32.keybd_event(VK[name], 0, 0, 0)
    time.sleep(0.03)
    user32.keybd_event(VK[name], 0, 0x0002, 0)
    if shift:
        user32.keybd_event(VK["shift"], 0, 0x0002, 0)
    if ctrl:
        user32.keybd_event(VK["ctrl"], 0, 0x0002, 0)
    time.sleep(0.12)


def main() -> int:
    work = REPO / ".probe" / "qt-real"
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    (work / "alpha.txt").write_text("a", encoding="utf-8")
    (work / "beta.txt").write_text("b", encoding="utf-8")
    (work / "sub").mkdir()
    (work / "sub" / "inner.txt").write_text("i", encoding="utf-8")

    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    ctl = Controller(db_path=str(REPO / ".probe" / "gui-regress.db"))
    ctl.init_db()
    win = ExplorerWindow(ctl, str(work))
    win.show()
    win.raise_()
    win.activateWindow()

    def centre(widget) -> tuple[int, int]:
        p = widget.mapToGlobal(QPoint(widget.width() // 2, widget.height() // 2))
        return p.x(), p.y()

    def step() -> None:
        try:
            time.sleep(0.8)
            got = force_foreground(int(win.winId()))
            time.sleep(0.4)
            check("窗口已获得前台焦点", got,
                  f"fg={user32.GetForegroundWindow()} want={int(win.winId())}")
            print("=== Qt 真实输入测试 ===")

            # --- 1) 双击文件夹行进入子目录 ---
            target_row = None
            for r, ei in win._data_rows.items():
                if win._entries[ei]["name"] == "sub":
                    target_row = r
                    break
            check("找到 sub 行", target_row is not None, f"row={target_row}")
            if target_row is not None:
                idx = win.table.model().index(target_row, 0)
                rect = win.table.visualRect(idx)
                gp = win.table.viewport().mapToGlobal(rect.center())
                click(gp.x(), gp.y(), double=True)
                time.sleep(1.2)
                check("双击文件夹进入子目录",
                      os.path.normcase(win.current_path)
                      == os.path.normcase(str(work / "sub")),
                      win.current_path)

            # --- 2) Backspace 返回上一级 ---
            key("back")
            time.sleep(1.0)
            check("Backspace 返回上级",
                  os.path.normcase(win.current_path)
                  == os.path.normcase(str(work)),
                  win.current_path)

            # --- 3) Ctrl+L 进入地址栏编辑 ---
            key("l", ctrl=True)
            time.sleep(0.6)
            check("Ctrl+L 进入地址栏编辑", win._addr_editing)
            key("esc")
            time.sleep(0.4)
            check("Esc 退出地址栏编辑", not win._addr_editing)

            # --- 4) 单击按钮：刷新 ---
            refresh_btn = None
            for b in win._cmd_buttons:
                if b.text() == "刷新":
                    refresh_btn = b
                    break
            check("找到刷新按钮", refresh_btn is not None)
            if refresh_btn is not None:
                cx, cy = centre(refresh_btn)
                click(cx, cy)
                time.sleep(0.8)
                check("点击刷新后窗口存活",
                      bool(win.isVisible()),
                      win._status_left.text())

            # --- 5) 点击树节点导航 ---
            tree = win.tree
            found = False
            for i in range(tree.topLevelItemCount()):
                top = tree.topLevelItem(i)
                for j in range(top.childCount()):
                    child = top.child(j)
                    path = child.data(0, Qt.UserRole)
                    if path and os.path.isdir(path):
                        rect = tree.visualItemRect(child)
                        gp = tree.viewport().mapToGlobal(rect.center())
                        click(gp.x(), gp.y())
                        time.sleep(1.2)
                        check("点击导航树跳到该目录",
                              os.path.normcase(win.current_path)
                              == os.path.normcase(path),
                              win.current_path)
                        found = True
                        break
                if found:
                    break
            check("导航树有可点击节点", found)

            # --- 6) F5 刷新快捷键 ---
            key("f5")
            time.sleep(0.8)
            check("F5 后窗口存活", bool(win.isVisible()))
        except Exception:
            import traceback
            traceback.print_exc()
            RESULTS.append(("异常", False, ""))
        finally:
            win.close()
            app.quit()

    QTimer.singleShot(600, step)
    app.exec()
    ctl.close()

    passed = sum(1 for _, ok, _ in RESULTS if ok)
    total = len(RESULTS)
    print(f"\n=== {passed}/{total} 通过 ===")
    return 0 if passed == total and total else 1


if __name__ == "__main__":
    sys.exit(main())

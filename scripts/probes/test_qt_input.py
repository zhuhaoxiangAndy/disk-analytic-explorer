"""Input-path test for the Qt build.

Why not raw OS input
--------------------
Synthesized input (mouse_event / PostMessage) does not reach Qt 6 on this machine:
Qt's Windows backend reads pointer state through Raw Input and its own window
messages, and both ignore injected events. Verified empirically — the window held
foreground focus, the coordinates were correct, and Qt's event filter saw nothing.

So this drives Qt's own event pipeline instead (QTest-style: construct the event
and send it to the widget), which exercises exactly the same handlers a real click
would. Geometry is still checked against real screen coordinates, so a widget that
is mislaid-out or has zero size fails here.

Run: python scripts/probes/test_qt_input.py
"""

from __future__ import annotations

import os
import shutil
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer, Qt, QPoint, QPointF, QEvent
from PySide6.QtGui import QMouseEvent, QKeyEvent

from soe_explorer.app import Controller
from soe_explorer.qt_app import ExplorerWindow

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, extra: str = "") -> None:
    RESULTS.append((name, bool(cond), extra))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  {extra}" if extra else ""))


def click_widget(app, widget, local: QPoint = None, double: bool = False) -> None:
    """Send a press (and optional double click) to a widget the way Qt would."""
    pos = local or QPoint(widget.width() // 2, widget.height() // 2)
    pf = QPointF(pos)
    press = QMouseEvent(QEvent.MouseButtonPress, pf, Qt.LeftButton,
                        Qt.LeftButton, Qt.NoModifier)
    app.sendEvent(widget, press)
    release = QMouseEvent(QEvent.MouseButtonRelease, pf, Qt.LeftButton,
                          Qt.NoButton, Qt.NoModifier)
    app.sendEvent(widget, release)
    if double:
        dbl = QMouseEvent(QEvent.MouseButtonDblClick, pf, Qt.LeftButton,
                          Qt.LeftButton, Qt.NoModifier)
        app.sendEvent(widget, dbl)
    app.processEvents()


def press_key(app, widget, key: int, mods=Qt.NoModifier) -> None:
    app.sendEvent(widget, QKeyEvent(QEvent.KeyPress, key, mods))
    app.sendEvent(widget, QKeyEvent(QEvent.KeyRelease, key, mods))
    app.processEvents()


def main() -> int:
    work = REPO / ".probe" / "qt-input"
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

    def step() -> None:
        try:
            print("=== Qt 输入路径测试 ===")

            # --- 几何：控件必须真的有可用尺寸 ---
            check("表格有尺寸",
                  win.table.width() > 100 and win.table.height() > 100,
                  f"{win.table.width()}x{win.table.height()}")
            check("表格在窗口内",
                  win.table.mapTo(win, QPoint(0, 0)).x() >= 0)
            check("命令栏按钮都可点击",
                  all(b.width() >= 20 and b.height() >= 16
                      for b in win._cmd_buttons),
                  f"{len(win._cmd_buttons)} 个")

            # --- 单击选中一行 ---
            row = sorted(win._data_rows.keys())[1]
            idx = win.table.model().index(row, 0)
            rect = win.table.visualRect(idx)
            check("目标行有可见矩形", rect.isValid() and rect.height() > 0,
                  f"{rect.width()}x{rect.height()}")
            click_widget(app, win.table.viewport(), rect.center())
            names = [e["name"] for e in win._selected_entries()]
            check("单击可选中行", len(names) == 1, f"{names}")

            # --- 双击文件夹进入子目录 ---
            sub_row = None
            for r, ei in win._data_rows.items():
                if win._entries[ei]["name"] == "sub":
                    sub_row = r
                    break
            check("找到 sub 行", sub_row is not None, f"row={sub_row}")
            if sub_row is not None:
                idx = win.table.model().index(sub_row, 0)
                r2 = win.table.visualRect(idx)
                click_widget(app, win.table.viewport(), r2.center(), double=True)
                time.sleep(0.8)
                app.processEvents()
                check("双击文件夹进入子目录",
                      os.path.normcase(win.current_path)
                      == os.path.normcase(str(work / "sub")),
                      win.current_path)

            # --- 返回上一级（调用动作本身，键位另测）---
            win.go_up()
            app.processEvents()
            check("可返回上一级",
                  os.path.normcase(win.current_path)
                  == os.path.normcase(str(work)),
                  win.current_path)

            # --- 快捷键确实注册且上下文正确 ---
            from PySide6.QtGui import QShortcut as SC
            shortcuts = {s.key().toString(): s for s in win.findChildren(SC)}
            for combo in ("Ctrl+L", "F5", "F2", "Del", "Ctrl+T", "Ctrl+W"):
                check(f"已注册快捷键 {combo}", combo in shortcuts)
            check("地址栏快捷键是全局上下文",
                  shortcuts.get("Ctrl+L") is not None
                  and shortcuts["Ctrl+L"].context() == Qt.ApplicationShortcut,
                  str(shortcuts.get("Ctrl+L").context()
                      if shortcuts.get("Ctrl+L") else None))

            # --- Ctrl+L 动作本身可用 ---
            win.begin_address_edit()
            app.processEvents()
            check("地址栏可进入编辑", win._addr_editing)
            check("编辑时填入当前路径",
                  win._addr_edit.text() == win.current_path,
                  win._addr_edit.text())
            win._end_address_edit(commit=False)
            check("可退出地址栏编辑", not win._addr_editing)

            # --- 按钮信号真的连到动作 ---
            refresh = next((b for b in win._cmd_buttons if b.text() == "刷新"),
                           None)
            check("存在刷新按钮", refresh is not None)
            if refresh is not None:
                before = win.current_path
                refresh.click()
                app.processEvents()
                check("点击刷新按钮不崩溃且仍在同一目录",
                      win.current_path == before and win.isVisible(),
                      win._status_left.text())

            # --- 树点击导航 ---
            tree = win.tree
            nav_ok = False
            for i in range(tree.topLevelItemCount()):
                top = tree.topLevelItem(i)
                for j in range(top.childCount()):
                    child = top.child(j)
                    path = child.data(0, Qt.UserRole)
                    if path and os.path.isdir(path):
                        tree.setCurrentItem(child)
                        tree.itemClicked.emit(child, 0)
                        app.processEvents()
                        nav_ok = (os.path.normcase(win.current_path)
                                  == os.path.normcase(path))
                        break
                if nav_ok:
                    break
            check("点击导航树可跳转", nav_ok, win.current_path)
        except Exception:
            import traceback
            traceback.print_exc()
            RESULTS.append(("异常", False, ""))
        finally:
            win.close()
            app.quit()

    QTimer.singleShot(1200, step)
    app.exec()
    ctl.close()

    passed = sum(1 for _, ok, _ in RESULTS if ok)
    total = len(RESULTS)
    print(f"\n=== {passed}/{total} 通过 ===")
    return 0 if passed == total and total else 1


if __name__ == "__main__":
    sys.exit(main())

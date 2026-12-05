"""Test the address bar's edit mode.

Explorer lets you type a path in the address bar; only clicking breadcrumbs was
supported before. This checks the mode switch, navigation, invalid input and the
shorthand forms (env vars, relative names, bare drive letters).

Run: python scripts/probes/test_qt_address_bar.py
"""
from __future__ import annotations
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer

from soe_explorer.app import Controller
from soe_explorer.qt_app import ExplorerWindow

RESULTS = []
def check(n, c, e=""):
    RESULTS.append(bool(c))
    print(f"  {'PASS' if c else 'FAIL'}  {n}" + (f"  {e}" if e else ""))


def main() -> int:
    app = QApplication(sys.argv[:1]); app.setStyle("Fusion")
    ctl = Controller(db_path=str(REPO / ".probe" / "gui-regress.db")); ctl.init_db()
    win = ExplorerWindow(ctl, str(REPO)); win.show()

    def step():
        try:
            print("=== 地址栏测试 ===")
            check("初始不在编辑模式", not win._addr_editing)

            # --- 进入编辑模式时填入当前路径 ---
            win.begin_address_edit()
            check("可进入编辑模式", win._addr_editing)
            check("输入框填入当前路径",
                  win._addr_edit.text() == win.current_path,
                  win._addr_edit.text())

            # --- 输入有效路径后跳转 ---
            target = str(REPO / ".probe")
            win._addr_edit.setText(target)
            win._commit_address()
            app.processEvents()
            check("回车后跳转到该路径",
                  os.path.normcase(win.current_path) == os.path.normcase(target),
                  win.current_path)
            check("跳转后退出编辑模式", not win._addr_editing)

            # --- 无效路径不跳转，且给出提示 ---
            before = win.current_path
            win.begin_address_edit()
            win._addr_edit.setText(r"Z:\no_such_dir_xyzzy")
            win._commit_address()
            app.processEvents()
            check("无效路径不跳转",
                  os.path.normcase(win.current_path) == os.path.normcase(before),
                  win.current_path)
            check("无效路径有提示", "不存在" in win._status_left.text(),
                  win._status_left.text())

            # --- Esc 取消不跳转 ---
            before = win.current_path
            win.begin_address_edit()
            win._addr_edit.setText(r"D:\Downloads")
            win._end_address_edit(commit=False)
            app.processEvents()
            check("取消后不跳转",
                  os.path.normcase(win.current_path) == os.path.normcase(before),
                  win.current_path)
            check("取消后退出编辑模式", not win._addr_editing)

            # --- 路径简写解析 ---
            home = os.path.expanduser("~")
            check("解析 %USERPROFILE%",
                  win._resolve_address("%USERPROFILE%") is not None,
                  str(win._resolve_address("%USERPROFILE%")))
            check("解析 ~", win._resolve_address("~") == os.path.abspath(home),
                  str(win._resolve_address("~")))
            rel = win._resolve_address(".probe")
            check("解析相对路径", rel is not None and os.path.isdir(rel), str(rel))
            check("解析裸盘符 E:", win._resolve_address("E:") == "E:\\",
                  str(win._resolve_address("E:")))
            check("空输入返回 None", win._resolve_address("") is None)
            check("不存在的相对路径返回 None",
                  win._resolve_address("definitely_not_here_xyz") is None)

            # --- 导航后编辑框仍然可用（曾被面包屑重建删掉） ---
            win.navigate_to(str(REPO))
            app.processEvents()
            win.begin_address_edit()
            check("导航后地址栏仍可编辑", win._addr_editing,
                  win._addr_edit.text())
            win._end_address_edit(commit=False)
        except Exception:
            import traceback; traceback.print_exc(); RESULTS.append(False)
        finally:
            win.close(); app.quit()

    QTimer.singleShot(1400, step)
    app.exec(); ctl.close()
    p = sum(1 for r in RESULTS if r); t = len(RESULTS)
    print(f"\n=== {p}/{t} 通过 ===")
    return 0 if p == t and t else 1

if __name__ == "__main__":
    sys.exit(main())

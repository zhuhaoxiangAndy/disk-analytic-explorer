"""Test the status bar's selection summary.

Explorer switches the left text to "N items selected" and shows the combined size
on the right. This asserts both, plus that clearing the selection restores the
folder total.

Run: python scripts/probes/test_qt_statusbar.py
"""
from __future__ import annotations
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer

from soe_explorer.app import Controller
from soe_explorer.qt_app import ExplorerWindow, _fmt_size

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
            print("=== 状态栏测试 ===")
            n = len(win._entries)
            total = sum(e.get("size") or 0 for e in win._entries)
            check("有条目", n > 0, f"{n}")

            # No selection: folder summary.
            win.table.clearSelection(); app.processEvents()
            left = win._status_left.text()
            check("无选中时显示总数", f"{n} 项" in left, left)
            check("无选中时显示文件夹与文件数",
                  "个文件夹" in left and "个文件" in left, left)
            check("无选中时右侧显示总大小",
                  win._status_right.text() == _fmt_size(total),
                  win._status_right.text())

            # One selection: count + size + percentage.
            rows = sorted(getattr(win, "_data_rows", {}).keys())
            first = rows[1]
            win.table.clearSelection(); win.table.selectRow(first)
            app.processEvents()
            left = win._status_left.text()
            check("选中 1 项后文案变化", "已选择 1 项" in left, left)
            size = win._entries[win._data_rows[first]]["size"]
            right = win._status_right.text()
            check("右侧显示选中项大小", _fmt_size(size) in right, right)
            if total > 0:
                check("右侧带百分比", "%" in right, right)

            # Multi selection: selectRow() replaces the selection, so add a
            # second row through the selection model instead.
            from PySide6.QtCore import QItemSelectionModel
            model = win.table.model()
            idx2 = model.index(rows[2], 0)
            win.table.selectionModel().select(
                idx2, QItemSelectionModel.Select | QItemSelectionModel.Rows)
            app.processEvents()
            left = win._status_left.text()
            check("选 2 项后计数增加", "已选择 2 项" in left, left)

            # Clearing restores the folder summary.
            win.table.clearSelection(); app.processEvents()
            check("清空选择后恢复总数",
                  f"{n} 项" in win._status_left.text(), win._status_left.text())

            # Checkbox text takes priority over row selection.
            if not win._checkboxes:
                win.toggle_checkboxes()
            win.check_all(); app.processEvents()
            left = win._status_left.text()
            check("勾选时文案用「已勾选」", "已勾选" in left or "已全选" in left, left)
            check("勾选时右侧显示合计",
                  _fmt_size(total) in win._status_right.text(),
                  win._status_right.text())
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

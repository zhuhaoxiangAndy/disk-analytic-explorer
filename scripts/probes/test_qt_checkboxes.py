"""Test Explorer-style checkbox mode in the Qt build.

Check boxes change which items an operation acts on, so a wrong implementation
could delete the wrong files. This verifies the mapping from table row to entry
survives grouping, that check state drives the operation targets, and that
unticked items are excluded.

Run: python scripts/probes/test_qt_checkboxes.py
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer, Qt

from soe_explorer.app import Controller
from soe_explorer.qt_app import ExplorerWindow

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, extra: str = "") -> None:
    RESULTS.append((name, bool(cond), extra))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  {extra}" if extra else ""))


def main() -> int:
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    ctl = Controller(db_path=str(REPO / ".probe" / "gui-regress.db"))
    ctl.init_db()
    win = ExplorerWindow(ctl, str(REPO))
    win.show()

    def step() -> None:
        try:
            print("=== 复选框测试 ===")
            def model_now():
                """Re-fetch: toggling checkboxes rebuilds the model."""
                return win.table.model()

            model = model_now()
            rows = sorted(getattr(win, "_data_rows", {}).keys())
            check("有数据行", bool(rows), f"{len(rows)} 行 / {len(win._entries)} 项")

            check("默认关闭复选框", not win._checkboxes)
            # With check boxes off, none of the items may report a check state.
            off_states = [model.item(r, 0).checkState() for r in rows]
            check("关闭时没有勾选状态",
                  all(s != Qt.Checked for s in off_states),
                  f"{set(s.name for s in off_states)}")

            win.toggle_checkboxes()
            check("可开启复选框", win._checkboxes)
            model = model_now()
            rows = sorted(getattr(win, "_data_rows", {}).keys())
            missing = [r for r in rows if model.item(r, 0) is None
                       or not model.item(r, 0).isCheckable()]
            check("数据行都可勾选", not missing, f"不可勾选的行 {missing}")
            check("开启后初始全部未勾选",
                  all(model.item(r, 0).checkState() == Qt.Unchecked
                      for r in rows))

            # --- 勾选两项，确认操作目标只含这两项 ---
            model.item(rows[0], 0).setCheckState(Qt.Checked)
            model.item(rows[2], 0).setCheckState(Qt.Checked)
            checked = win._checked_entries()
            check("勾选两项后计数正确", len(checked) == 2, f"{len(checked)}")
            targets = win._action_targets()
            check("操作目标跟随勾选", len(targets) == 2, f"{len(targets)}")
            check("操作目标是勾选的那两项",
                  {t["name"] for t in targets} == {checked[0]["name"],
                                                   checked[1]["name"]},
                  f"{[t['name'] for t in targets]}")

            # --- 勾选的行必须映射回正确的 entry（分组标题会错位行号）---
            expect = {win._entries[win._data_rows[rows[0]]]["name"],
                      win._entries[win._data_rows[rows[2]]]["name"]}
            check("行号到条目的映射正确",
                  {t["name"] for t in targets} == expect,
                  f"期望 {expect}")

            # --- 全选 / 取消全选 ---
            win.check_all()
            check("全选勾中全部条目",
                  len(win._checked_entries()) == len(win._entries),
                  f"{len(win._checked_entries())}/{len(win._entries)}")
            win.uncheck_all()
            check("取消全选后为 0", len(win._checked_entries()) == 0)

            # --- 关闭后不再影响操作目标 ---
            win.toggle_checkboxes()
            check("可关闭复选框", not win._checkboxes)
            check("关闭后勾选集合为空", len(win._checked_entries()) == 0)
        except Exception:
            import traceback
            traceback.print_exc()
            RESULTS.append(("异常", False, ""))
        finally:
            win.close()
            app.quit()

    QTimer.singleShot(1400, step)
    app.exec()
    ctl.close()

    passed = sum(1 for _, ok, _ in RESULTS if ok)
    total = len(RESULTS)
    print(f"\n=== {passed}/{total} 通过 ===")
    return 0 if passed == total and total else 1


if __name__ == "__main__":
    sys.exit(main())

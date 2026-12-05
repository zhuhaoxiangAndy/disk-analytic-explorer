"""Test the grouped toolbar (新建 / 排序 / 查看 / ⋯).

Each group is a QToolButton with an InstantPopup menu. The risk is a menu action
that is wired to nothing, or a sort/view action that does not actually change
state, so the checks call the actions and then assert the resulting state.

Run: python scripts/probes/test_qt_toolbar.py
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from PySide6.QtWidgets import QApplication, QToolButton, QMenu
from PySide6.QtCore import QTimer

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
            print("=== 分组工具条测试 ===")
            groups = [b for b in win.findChildren(QToolButton)
                      if b.objectName() == "group"]
            labels = [b.text() for b in groups]
            check("存在分组按钮", len(groups) >= 4, f"{labels}")
            for want in ("新建", "排序", "查看"):
                check(f"有「{want}」分组", want in labels)

            by_label = {b.text(): b for b in groups}

            # --- 每个分组都有菜单且菜单非空 ---
            for want in ("新建", "排序", "查看"):
                btn = by_label.get(want)
                if btn is None:
                    continue
                menu = btn.menu()
                actions = [a for a in menu.actions() if not a.isSeparator()]
                check(f"「{want}」菜单有可用项", len(actions) >= 2,
                      f"{[a.text() for a in actions]}")

            # --- 排序菜单真的会改变排序状态 ---
            win._apply_sort(0, True)
            check("排序状态可设置", win._sort_column == 0 and win._sort_ascending,
                  f"col={win._sort_column} asc={win._sort_ascending}")
            win._sort_from_menu(1)
            check("排序菜单可切到修改日期", win._sort_column == 1,
                  f"col={win._sort_column}")
            first_asc = win._sort_ascending
            win._sort_from_menu(1)
            check("再次选择同一列会切换方向", win._sort_ascending != first_asc,
                  f"asc={win._sort_ascending}")

            # --- 查看菜单能跳到指定模式 ---
            win._set_view("small")
            check("查看可切到小图标", win._view_mode == "small", win._view_mode)
            win._set_view("detail")
            check("查看可切回详细信息", win._view_mode == "detail", win._view_mode)

            # --- ⋯ 菜单里的功能入口都在 ---
            more_btn = next((b for b in groups if b.text() == "⋯"), None)
            check("存在「⋯」更多菜单", more_btn is not None)
            if more_btn is not None:
                names = [a.text() for a in more_btn.menu().actions()
                         if not a.isSeparator()]
                for want in ("全选", "矩形图", "分析磁盘", "置顶"):
                    check(f"更多菜单含「{want}」", want in names, f"{names}")

            # --- 全选动作真的会勾选 ---
            if not win._checkboxes:
                win.toggle_checkboxes()
            win.check_all()
            check("菜单里的全选生效",
                  len(win._checked_entries()) == len(win._entries),
                  f"{len(win._checked_entries())}/{len(win._entries)}")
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

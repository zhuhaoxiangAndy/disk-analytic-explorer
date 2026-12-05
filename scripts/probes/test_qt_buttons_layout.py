"""Verify every Qt command-bar button is laid out and clickable.

Companion to test_buttons_layout.py (Win32). Qt lays widgets out automatically,
so the risk here is different: a widget can exist with zero size if it was never
added to a layout, or be pushed outside the visible area by a wide window.

Run: python scripts/probes/test_qt_buttons_layout.py
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from PySide6.QtWidgets import QApplication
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
            print("=== Qt 按钮布局检查 ===")
            buttons = win._cmd_buttons
            # The primary toolbar is deliberately short; the rest of the
            # actions moved into the grouped 新建/排序/查看/⋯ menus.
            check("命令栏按钮数量合理", 6 <= len(buttons) <= 10,
                  f"{len(buttons)} 个")

            zero = [b.text() for b in buttons if b.width() < 20 or b.height() < 16]
            check("所有按钮有实际尺寸", not zero,
                  ", ".join(zero) if zero else "OK")

            hidden = [b.text() for b in buttons if not b.isVisible()]
            check("所有按钮可见", not hidden,
                  ", ".join(hidden) if hidden else "OK")

            enabled = [b.text() for b in buttons if not b.isEnabled()]
            check("所有按钮可用", not enabled,
                  ", ".join(enabled) if enabled else "OK")

            # All buttons must be inside the window's client area.
            outside = []
            for b in buttons:
                top_left = b.mapTo(win, b.rect().topLeft())
                if top_left.x() < 0 or top_left.y() < 0:
                    outside.append(b.text())
            check("所有按钮在窗口内", not outside,
                  ", ".join(outside) if outside else "OK")

            # Neighbours must not overlap horizontally.
            ordered = sorted(buttons, key=lambda b: b.mapTo(win, b.rect().topLeft()).x())
            overlaps = []
            for i in range(1, len(ordered)):
                prev = ordered[i - 1]
                p_tl = prev.mapTo(win, prev.rect().topLeft())
                c_tl = ordered[i].mapTo(win, ordered[i].rect().topLeft())
                if p_tl.x() + prev.width() > c_tl.x() + 1:
                    overlaps.append(f"{prev.text()}∩{ordered[i].text()}")
            check("按钮之间不重叠", not overlaps,
                  ", ".join(overlaps) if overlaps else "OK")

            labels = {b.text() for b in buttons}
            for must in ("←", "↑", "剪切", "复制", "粘贴", "重命名", "删除",
                         "刷新"):
                check(f"命令栏含「{must}」", must in labels)

            # Actions moved off the toolbar must still be reachable in a menu.
            from PySide6.QtWidgets import QToolButton
            group_buttons = [b for b in win.findChildren(QToolButton)
                             if b.objectName() == "group"]
            menu_texts: set[str] = set()
            for gb in group_buttons:
                if gb.menu() is not None:
                    menu_texts.update(a.text() for a in gb.menu().actions()
                                      if not a.isSeparator())
            for moved in ("矩形图", "置顶", "切换界面", "全选", "分析磁盘"):
                check(f"菜单里能找到「{moved}」", moved in menu_texts,
                      f"{sorted(menu_texts)[:6]}")

            # Breadcrumbs get created during navigation; confirm they have size.
            crumbs = [b for b in win._crumbs if b.isVisible()]
            bad_crumbs = [b.text() for b in crumbs
                          if b.width() < 16 or b.height() < 14]
            check("面包屑有实际尺寸", bool(crumbs) and not bad_crumbs,
                  f"{len(crumbs)} 段" + (f", 异常 {bad_crumbs}" if bad_crumbs else ""))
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

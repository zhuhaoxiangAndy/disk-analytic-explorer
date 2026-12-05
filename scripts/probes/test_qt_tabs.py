"""Test the multi-tab bar.

Tabs each keep their own folder. The dangerous part is the bookkeeping: closing a
tab must not resurrect it, and the last tab must not be closable. Both regressed
during development, so both are asserted here.

Run: python scripts/probes/test_qt_tabs.py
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
from soe_explorer.qt_tabs import TabManager

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, extra: str = "") -> None:
    RESULTS.append((name, bool(cond), extra))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  {extra}" if extra else ""))


def test_manager() -> None:
    """Pure bookkeeping checks, no Qt needed."""
    print("--- TabManager 逻辑 ---")
    m = TabManager("D:\\a")
    check("初始 1 个标签", m.count() == 1, f"{m.count()}")
    m.add("D:\\b")
    check("add 后 2 个且焦点在新标签",
          m.count() == 2 and m.active_index() == 1,
          f"{m.count()} / {m.active_index()}")
    check("唯一标签不可关闭", not TabManager("D:\\x").close())
    m2 = TabManager("D:\\a")
    m2.add("D:\\b")
    m2.add("D:\\c")
    m2.activate(1)
    m2.close(2)
    check("关闭非活动标签后焦点不变",
          m2.active_index() == 1 and m2.active().path == "D:\\b",
          f"{m2.active_index()} {m2.active().path}")
    m2.close(1)
    check("关闭活动标签后焦点回退",
          m2.count() == 1 and m2.active().path == "D:\\a",
          f"{m2.count()} {m2.active().path}")
    check("set_path 更新当前标签",
          (m2.set_path("D:\\z"), m2.active().path == "D:\\z")[1])


def main() -> int:
    test_manager()

    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    ctl = Controller(db_path=str(REPO / ".probe" / "gui-regress.db"))
    ctl.init_db()
    win = ExplorerWindow(ctl, str(REPO))
    win.show()

    def step() -> None:
        try:
            print("--- 界面标签 ---")
            check("初始 1 个标签", win.tabbar.count() == 1,
                  f"{win.tabbar.count()}")
            check("唯一标签不显示关闭按钮",
                  not win.tabbar.tabsClosable() or win.tabbar.count() > 1)

            win.new_tab(str(REPO / ".probe"))
            check("新建后 2 个标签", win.tabbar.count() == 2,
                  f"{win.tabbar.count()}")
            check("新标签跳到指定目录",
                  os.path.normcase(win.current_path)
                  == os.path.normcase(str(REPO / ".probe")),
                  win.current_path)
            check("新标签标题是目录名",
                  win.tabbar.tabText(1) == ".probe",
                  win.tabbar.tabText(1))

            # --- 切回第一个标签，路径要跟着回来 ---
            win.tabbar.setCurrentIndex(0)
            app.processEvents()
            check("切回标签恢复各自路径",
                  os.path.normcase(win.current_path)
                  == os.path.normcase(str(REPO)),
                  win.current_path)

            # --- 关闭第二个标签 ---
            win._on_tab_close(1)
            check("关闭后剩 1 个标签", win.tabbar.count() == 1,
                  f"{win.tabbar.count()}")

            # --- 关闭最后一个应被拒绝 ---
            win._on_tab_close(0)
            check("最后一个标签关不掉", win.tabbar.count() == 1,
                  f"{win.tabbar.count()}")

            # --- 三个标签下关闭中间那个 ---
            win.new_tab(str(REPO / ".probe"))
            win.new_tab(str(REPO / "scripts"))
            check("现在 3 个标签", win.tabbar.count() == 3,
                  f"{win.tabbar.count()}")
            win._on_tab_close(1)
            check("关中间标签后剩 2 个", win.tabbar.count() == 2,
                  f"{win.tabbar.count()}")
            check("关中间后焦点仍在有效标签", win._tabs.active_index() < 2,
                  f"active={win._tabs.active_index()}")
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

"""Test live refresh in the Qt build.

Creates and deletes files in the open folder and asserts the table picks them up
without any user action.

Run: python scripts/probes/test_qt_live_refresh.py
"""

from __future__ import annotations

import shutil
import sys
import time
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
    work = REPO / ".probe" / "qt-live"
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    for i in range(3):
        (work / f"seed{i}.txt").write_text("x", encoding="utf-8")

    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    ctl = Controller(db_path=str(REPO / ".probe" / "gui-regress.db"))
    ctl.init_db()
    win = ExplorerWindow(ctl, str(work))
    win.show()

    state = {"step": 0, "seen_4": False, "seen_5": False, "seen_3": False}

    def rows() -> int:
        """Real entry count; group headers occupy rows but are not entries."""
        return len(win._entries)

    def tick() -> None:
        """Drive the scenario; the watcher timer does the refresh on its own."""
        try:
            if state["step"] == 0:
                check("初始 3 个文件", rows() == 3, f"{rows()} 行")
                # Let the watcher settle before changing anything.
                (work / "added.txt").write_text("y", encoding="utf-8")
                state["step"] = 1
            elif state["step"] == 1:
                if rows() == 4:
                    state["seen_4"] = True
                    (work / "added2.txt").write_text("z", encoding="utf-8")
                    state["step"] = 2
                elif state["elapsed"] > 40:
                    check("新增文件后自动出现", False, f"仍为 {rows()} 行")
                    finish()
                    return
            elif state["step"] == 2:
                if rows() == 5:
                    state["seen_5"] = True
                    (work / "added.txt").unlink()
                    state["step"] = 3
                elif state["elapsed"] > 40:
                    check("第二个新增文件出现", False, f"仍为 {rows()} 行")
                    finish()
                    return
            elif state["step"] == 3:
                if rows() == 4:
                    state["seen_3"] = True
                    finish()
                    return
                elif state["elapsed"] > 40:
                    check("删除文件后自动消失", False, f"仍为 {rows()} 行")
                    finish()
                    return
        except Exception:
            import traceback
            traceback.print_exc()
            finish()
            return

        state["elapsed"] = state.get("elapsed", 0) + 1
        if state["elapsed"] > 200:
            finish()

    def finish() -> None:
        check("新增文件后自动出现", state["seen_4"])
        check("第二个新增文件出现", state["seen_5"])
        check("删除文件后自动消失", state["seen_3"])
        timer.stop()
        win.close()
        app.quit()

    timer = QTimer()
    timer.timeout.connect(tick)
    timer.start(100)
    app.exec()
    ctl.close()

    passed = sum(1 for _, ok, _ in RESULTS if ok)
    total = len(RESULTS)
    print(f"\n=== {passed}/{total} 通过 ===")
    return 0 if passed == total and total else 1


if __name__ == "__main__":
    sys.exit(main())

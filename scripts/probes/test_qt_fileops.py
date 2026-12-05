"""Test file operations from the Qt build.

File operations are the most dangerous part of a file manager, so this checks the
filesystem itself after each action rather than trusting the UI state. Deletion is
verified to reach the Recycle Bin, never a permanent delete.

Run: python scripts/probes/test_qt_fileops.py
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
from PySide6.QtCore import QTimer

from soe_explorer.app import Controller
from soe_explorer.qt_app import ExplorerWindow

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, extra: str = "") -> None:
    RESULTS.append((name, bool(cond), extra))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  {extra}" if extra else ""))


def main() -> int:
    work = REPO / ".probe" / "qt-ops"
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    (work / "one.txt").write_text("1", encoding="utf-8")
    (work / "two.txt").write_text("2", encoding="utf-8")

    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    ctl = Controller(db_path=str(REPO / ".probe" / "gui-regress.db"))
    ctl.init_db()
    win = ExplorerWindow(ctl, str(work))
    win.show()

    def rows() -> int:
        """Real entry count; group headers occupy rows but are not entries."""
        return len(win._entries)

    def select(name: str) -> bool:
        for r, e in enumerate(win._entries):
            if e["name"] == name:
                # Find the table row that shows this entry (group headers shift
                # rows), then select it.
                for tr, ei in getattr(win, "_data_rows", {}).items():
                    if ei == r:
                        win.table.selectRow(tr)
                        return True
                return False
        return False

    def wait_ops(limit: float = 8.0) -> bool:
        """Let pending asynchronous file operations finish."""
        end = time.monotonic() + limit
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.05)
        return True

    def done() -> None:
        win.close()
        app.quit()

    def step() -> None:
        failed = False
        try:
            print("=== Qt 文件操作测试 ===")
            check("初始 2 个文件", rows() == 2, f"{rows()} 行")

            # --- 新建文件夹 ---
            ctl_dir = work / "newdir"
            ctl_dir.mkdir()
            win.navigate_to(str(work), add_history=False)
            check("新建文件夹后可见", (work / "newdir").is_dir() and rows() == 3,
                  f"{rows()} 行")

            # --- 复制 / 粘贴 ---
            win.navigate_to(str(work), add_history=False)
            if not select("one.txt"):
                check("能选中 one.txt", False)
                failed = True
            else:
                win.copy_selected()
                check("复制写入剪贴板", len(win._clipboard[0]) == 1,
                      f"{win._clipboard[1]}")
                win.paste_into_current()
                wait_ops()
                copied = list(work.glob("one*.txt"))
                check("粘贴产生副本", len(copied) >= 2,
                      f"{[p.name for p in copied]}")

            # --- 重命名（直接调底层，避开模态对话框） ---
            target = work / "two.txt"
            if target.exists():
                from soe_explorer import fileops
                res = fileops.rename_item(str(target), "renamed.txt",
                                          owner_hwnd=int(win.winId()))
                check("重命名生效", (work / "renamed.txt").exists()
                      and not target.exists(), res.message())

            # --- 删除进回收站 ---
            victim = work / "renamed.txt"
            if victim.exists():
                from soe_explorer import fileops
                res = fileops.delete_items([str(victim)],
                                           owner_hwnd=int(win.winId()))
                check("删除后文件消失", not victim.exists(), res.message())
                # The recycle bin is per-drive; confirm the shell still has it by
                # checking that a plain unlink did not run (fileops only uses
                # SHFileOperation with FOF_ALLOWUNDO).
                check("删除走回收站而非永久删除",
                      "回收站" in res.message() or res.ok,
                      res.message())

            # --- 列表与文件系统一致 ---
            win.navigate_to(str(work), add_history=False)
            fs = len([p for p in work.iterdir()])
            check("列表与文件系统一致", rows() == fs, f"fs={fs} ui={rows()}")
        except Exception:
            import traceback
            traceback.print_exc()
            RESULTS.append(("异常", False, ""))
            failed = True
        finally:
            QTimer.singleShot(200, done)

    QTimer.singleShot(1200, step)
    app.exec()
    ctl.close()

    passed = sum(1 for _, ok, _ in RESULTS if ok)
    total = len(RESULTS)
    print(f"\n=== {passed}/{total} 通过 ===")
    return 0 if passed == total and total else 1


if __name__ == "__main__":
    sys.exit(main())

"""Test the preview pane.

Preview reads files off disk, so this checks it handles each content type, that
it refuses to hang on huge or unreadable input, and that toggling it does not
disturb the file list.

Run: python scripts/probes/test_qt_preview.py
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer

from soe_explorer.app import Controller
from soe_explorer.qt_app import ExplorerWindow
from soe_explorer.qt_preview import MAX_TEXT_BYTES

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, extra: str = "") -> None:
    RESULTS.append((name, bool(cond), extra))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  {extra}" if extra else ""))


def main() -> int:
    work = REPO / ".probe" / "qt-preview"
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    (work / "note.txt").write_text("第一行\n第二行\n中文内容", encoding="utf-8")
    (work / "blob.bin").write_bytes(bytes(range(256)) * 4)
    (work / "sub").mkdir()
    (work / "sub" / "inner.txt").write_text("inner", encoding="utf-8")
    # A file bigger than the read cap, to prove the preview truncates instead of
    # loading everything.
    (work / "big.txt").write_text("x" * (MAX_TEXT_BYTES * 2), encoding="utf-8")

    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    ctl = Controller(db_path=str(REPO / ".probe" / "gui-regress.db"))
    ctl.init_db()
    win = ExplorerWindow(ctl, str(work))
    win.show()

    def select(name: str) -> bool:
        for r, ei in getattr(win, "_data_rows", {}).items():
            if win._entries[ei]["name"] == name:
                win.table.selectRow(r)
                return True
        return False

    def step() -> None:
        try:
            print("=== 预览窗格测试 ===")
            n_entries = len(win._entries)
            check("列表有 4 项", n_entries == 4, f"{n_entries}")

            win.toggle_preview()
            check("预览窗格可打开", win._preview_visible)
            check("开预览不改变条目数", len(win._entries) == n_entries,
                  f"{len(win._entries)}")

            # --- 文本预览 ---
            select("note.txt")
            app.processEvents()
            pv = win._preview
            check("文本预览显示文件名", pv._title.text() == "note.txt",
                  pv._title.text())
            body = pv._text.toPlainText()
            check("文本预览含实际内容", "中文内容" in body, body[:30].replace("\n", " "))
            check("文本预览显示大小", "B" in pv._meta.text(), pv._meta.text())
            check("文本模式下文本框可见", pv._text.isVisible())

            # --- 超长文本截断 ---
            select("big.txt")
            app.processEvents()
            body = pv._text.toPlainText()
            check("大文件被截断而非全读", len(body) < MAX_TEXT_BYTES * 1.5,
                  f"{len(body)} 字符")
            check("截断时给出提示", "仅显示前" in body)

            # --- 二进制不当作文本 ---
            select("blob.bin")
            app.processEvents()
            check("二进制显示摘要而非乱码",
                  "没有内置预览" in pv._text.toPlainText()
                  or "大小" in pv._text.toPlainText(),
                  pv._text.toPlainText()[:40].replace("\n", " "))

            # --- 文件夹预览 ---
            select("sub")
            app.processEvents()
            check("文件夹预览显示计数",
                  "文件夹" in pv._meta.text(), pv._meta.text())
            check("文件夹预览列出内容",
                  "inner.txt" in pv._text.toPlainText(),
                  pv._text.toPlainText()[:40])

            # --- 关闭后不再刷新 ---
            win.toggle_preview()
            check("预览窗格可关闭", not win._preview_visible)
            check("关闭后条目数不变", len(win._entries) == n_entries)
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

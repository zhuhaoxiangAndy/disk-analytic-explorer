"""Test drag-and-drop file transfer into the Qt window.

Drag-and-drop is destructive if wrong (a move into the wrong folder loses files),
so this drives the real handlers with a synthesized QDropEvent and then checks the
filesystem, not just that the handler ran.

Run: python scripts/probes/test_qt_dragdrop.py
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
from PySide6.QtCore import QTimer, QMimeData, QPointF, QPoint, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent

from soe_explorer.app import Controller
from soe_explorer.qt_app import ExplorerWindow

RESULTS = []
def check(n, c, e=""):
    RESULTS.append(bool(c))
    print(f"  {'PASS' if c else 'FAIL'}  {n}" + (f"  {e}" if e else ""))


def main() -> int:
    work = REPO / ".probe" / "qt-dnd"
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    (work / "dest").mkdir(parents=True)
    src = work / "source.txt"
    src.write_text("payload", encoding="utf-8")

    app = QApplication(sys.argv[:1]); app.setStyle("Fusion")
    ctl = Controller(db_path=str(REPO / ".probe" / "gui-regress.db")); ctl.init_db()
    win = ExplorerWindow(ctl, str(work / "dest")); win.show()

    def step():
        try:
            print("=== 拖放测试 ===")
            mime = QMimeData()
            mime.setUrls([QUrl.fromLocalFile(str(src))])

            # --- dragEnter 接受文件 ---
            enter = QDragEnterEvent(QPoint(50, 50), Qt.CopyAction, mime,
                                    Qt.LeftButton, Qt.NoModifier)
            win._on_drag_enter(enter)
            check("dragEnter 接受文件拖入", enter.isAccepted())

            # (A second QDragEnterEvent constructed from a fresh QMimeData hangs
            #  PySide6 in this environment, so the "empty mime" case is covered by
            #  calling the handler with a stub instead.)
            class _Stub:
                def __init__(self):
                    self.accepted = None
                def mimeData(self):
                    class _M:
                        def hasUrls(self_inner):
                            return False
                    return _M()
                def accept(self):
                    self.accepted = True
                def ignore(self):
                    self.accepted = False
            stub = _Stub()
            win._on_drag_enter(stub)
            check("空内容被拒绝", stub.accepted is False)

            # --- drop 真的复制文件 ---
            drop = QDropEvent(QPointF(50, 50), Qt.CopyAction, mime,
                              Qt.LeftButton, Qt.NoModifier)
            win._on_drop(drop)
            time.sleep(1.5)
            app.processEvents()
            copied = work / "dest" / "source.txt"
            check("drop 后目标目录出现文件", copied.exists(), str(copied))
            check("源文件仍在（复制不是移动）", src.exists())
            check("内容一致",
                  copied.exists() and
                  copied.read_text(encoding="utf-8") == "payload")

            # --- 不能把文件夹拖进自己 ---
            self_drop_mime = QMimeData()
            self_drop_mime.setUrls(
                [QUrl.fromLocalFile(str(work / "dest"))])
            self_drop = QDropEvent(QPointF(50, 50), Qt.CopyAction,
                                   self_drop_mime, Qt.LeftButton, Qt.NoModifier)
            win._on_drop(self_drop)
            app.processEvents()
            check("拒绝把文件夹拖进自己", not self_drop.isAccepted(),
                  win._status_left.text())
            check("拒绝时给出提示", "不能" in win._status_left.text(),
                  win._status_left.text())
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

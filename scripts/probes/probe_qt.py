"""Can Qt actually run here? Smart App Control blocks newly built binaries, and
PySide6 ships large native DLLs, so this must be proven before redesigning the UI.
"""
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

try:
    from PySide6.QtWidgets import QApplication, QMainWindow, QListView, QTreeView
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QStandardItemModel, QStandardItem
    print("Qt 模块导入成功")
except Exception as exc:
    print(f"导入失败: {type(exc).__name__}: {exc}")
    sys.exit(1)

app = QApplication(sys.argv)
print(f"  QApplication 创建成功，平台插件: {app.platformName()}")

win = QMainWindow()
win.setWindowTitle("Qt 探针")
view = QListView()
model = QStandardItemModel()
for i in range(5):
    model.appendRow(QStandardItem(f"项目 {i}"))
view.setModel(model)
win.setCentralWidget(view)
win.resize(400, 300)
win.show()

shown = {"ok": False}
def check():
    shown["ok"] = win.isVisible()
    print(f"  窗口可见: {shown['ok']}  尺寸: {win.width()}x{win.height()}")
    app.quit()

QTimer.singleShot(1200, check)
app.exec()
print("QT-PROBE-DONE" if shown["ok"] else "QT-PROBE-FAILED")

"""Render a Qt UI in a Win11-like style and screenshot it.

The question this answers: can Qt produce something that actually looks modern,
rather than another 1995-era control set? It builds a small file-browser mock-up
(sidebar + toolbar + list) with a hand-written dark palette and captures it.
"""
import ctypes
import ctypes.wintypes as w
import struct
import sys
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                               QHBoxLayout, QTreeWidget, QTreeWidgetItem,
                               QTableWidget, QTableWidgetItem, QLineEdit,
                               QPushButton, QLabel, QHeaderView, QAbstractItemView)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon, QPalette, QColor
from PySide6.QtWidgets import QFileIconProvider

QSS = """
QMainWindow, QWidget#root { background: #202020; }
QTreeWidget {
    background: #202020; color: #E8E8E8; border: none;
    outline: 0; padding: 6px 4px;
}
QTreeWidget::item { height: 30px; border-radius: 4px; padding-left: 4px; }
QTreeWidget::item:hover { background: #2D2D2D; }
QTreeWidget::item:selected { background: #2D2D2D; color: #E8E8E8; }
QTableWidget {
    background: #202020; color: #E8E8E8; border: none;
    gridline-color: transparent; outline: 0;
}
QTableWidget::item { padding: 6px 8px; border: none; }
QTableWidget::item:hover { background: #2D2D2D; }
QTableWidget::item:selected { background: #2D2D2D; color: #FFFFFF; }
QHeaderView::section {
    background: #202020; color: #B0B0B0; border: none;
    border-bottom: 1px solid #3A3A3A; padding: 8px; font-weight: 400;
}
QLineEdit {
    background: #2B2B2B; color: #E8E8E8; border: 1px solid #3A3A3A;
    border-radius: 4px; padding: 6px 10px;
}
QPushButton {
    background: transparent; color: #E8E8E8; border: none;
    border-radius: 4px; padding: 6px 12px;
}
QPushButton:hover { background: #2D2D2D; }
QPushButton:pressed { background: #383838; }
QLabel { color: #E8E8E8; }
"""


class BIH(ctypes.Structure):
    _fields_ = [("s", w.DWORD), ("wd", ctypes.c_long), ("ht", ctypes.c_long),
                ("pl", w.WORD), ("bc", w.WORD), ("cmp", w.DWORD), ("sz", w.DWORD),
                ("xp", ctypes.c_long), ("yp", ctypes.c_long),
                ("cu", w.DWORD), ("ci", w.DWORD)]


def grab(hwnd: int, path: Path) -> None:
    u = ctypes.WinDLL("user32")
    u.PrintWindow.argtypes = [w.HWND, w.HDC, w.UINT]
    u.PrintWindow.restype = w.BOOL
    g = ctypes.WinDLL("gdi32")
    u.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
    u.GetDC.restype = w.HDC
    u.ReleaseDC.argtypes = [w.HWND, w.HDC]
    g.CreateCompatibleDC.argtypes = [w.HDC]
    g.CreateCompatibleDC.restype = w.HDC
    g.CreateCompatibleBitmap.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int]
    g.CreateCompatibleBitmap.restype = w.HBITMAP
    g.SelectObject.argtypes = [w.HDC, w.HANDLE]
    g.SelectObject.restype = w.HANDLE
    g.BitBlt.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                         ctypes.c_int, w.HDC, ctypes.c_int, ctypes.c_int, w.DWORD]
    g.GetDIBits.argtypes = [w.HDC, w.HBITMAP, w.UINT, w.UINT, ctypes.c_void_p,
                            ctypes.c_void_p, w.UINT]
    g.GetDIBits.restype = ctypes.c_int
    g.DeleteObject.argtypes = [w.HANDLE]
    g.DeleteDC.argtypes = [w.HDC]

    r = w.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(r))
    W, H = r.right - r.left, r.bottom - r.top
    hs = u.GetDC(None)
    hm = g.CreateCompatibleDC(hs)
    hb = g.CreateCompatibleBitmap(hs, W, H)
    g.SelectObject(hm, hb)
    # PrintWindow renders the window into our DC even when it is covered by
    # other windows, which BitBlt-from-screen cannot do.
    u.PrintWindow(hwnd, hm, 2)
    bi = BIH()
    bi.s = ctypes.sizeof(BIH)
    bi.wd = W
    bi.ht = -H
    bi.pl = 1
    bi.bc = 32
    buf = ctypes.create_string_buffer(W * H * 4)
    g.GetDIBits(hm, hb, 0, H, buf, ctypes.byref(bi), 0)
    g.DeleteObject(hb)
    g.DeleteDC(hm)
    u.ReleaseDC(None, hs)

    raw = buf.raw
    rows = []
    for y in range(H):
        o = y * W * 4
        row = bytearray(W * 3)
        for x in range(W):
            row[x * 3] = raw[o + x * 4 + 2]
            row[x * 3 + 1] = raw[o + x * 4 + 1]
            row[x * 3 + 2] = raw[o + x * 4]
        rows.append(bytes(row))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    sig = bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])
    path.write_bytes(sig + chunk(b"IHDR", ihdr)
                     + chunk(b"IDAT", zlib.compress(
                         b"".join(b"\x00" + r2 for r2 in rows), 6))
                     + chunk(b"IEND", b""))


def main() -> int:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)

    win = QMainWindow()
    win.setWindowTitle("SOE Explorer — Qt 探针")
    win.resize(1200, 760)

    root = QWidget()
    root.setObjectName("root")
    layout = QVBoxLayout(root)
    layout.setContentsMargins(8, 8, 8, 8)
    layout.setSpacing(8)

    toolbar = QHBoxLayout()
    toolbar.setSpacing(2)
    for label in ("←", "↑", "新建", "剪切", "复制", "粘贴", "重命名", "删除", "刷新"):
        b = QPushButton(label)
        b.setCursor(Qt.PointingHandCursor)
        toolbar.addWidget(b)
    toolbar.addStretch()
    search = QLineEdit()
    search.setPlaceholderText("搜索")
    search.setFixedWidth(240)
    toolbar.addWidget(search)
    layout.addLayout(toolbar)

    body = QHBoxLayout()
    body.setSpacing(8)

    tree = QTreeWidget()
    tree.setHeaderHidden(True)
    tree.setFixedWidth(230)
    provider2 = QFileIconProvider()
    ico_folder = provider2.icon(QFileIconProvider.Folder)
    ico_drive = provider2.icon(QFileIconProvider.Drive)
    quick = QTreeWidgetItem(tree, ["快速访问"])
    quick.setIcon(0, ico_folder)
    for name in ("桌面", "下载", "文档", "图片"):
        it = QTreeWidgetItem(quick, [name])
        it.setIcon(0, ico_folder)
    pc = QTreeWidgetItem(tree, ["此电脑"])
    pc.setIcon(0, ico_drive)
    for name in ("C:", "D:", "E:"):
        it = QTreeWidgetItem(pc, [name])
        it.setIcon(0, ico_drive)
    tree.expandAll()
    body.addWidget(tree)

    table = QTableWidget(8, 4)
    table.setHorizontalHeaderLabels(["名称", "大小", "修改时间", "类型"])
    provider = QFileIconProvider()
    icon_dir = provider.icon(QFileIconProvider.Folder)
    icon_file = provider.icon(QFileIconProvider.File)

    rows = [(".probe", "225.0 MB", "2026-12-06 04:54", "文件夹"),
            (".del", "262.9 KB", "2026-12-06 02:21", "文件夹"),
            ("soe_explorer", "231.5 KB", "2026-12-06 04:26", "文件夹"),
            ("scripts", "93.2 KB", "2026-12-06 03:18", "文件夹"),
            ("README.md", "6.9 KB", "2026-12-06 02:04", "MD"),
            ("LICENSE", "1.0 KB", "2026-12-06 02:26", "文件"),
            ("soe-explorer.py", "534 B", "2026-12-06 03:40", "PY"),
            (".gitignore", "919 B", "2026-12-06 02:24", "文件")]
    for r, row in enumerate(rows):
        for c, val in enumerate(row):
            item = QTableWidgetItem(val)
            if c == 0:
                item.setIcon(icon_dir if row[3] == "文件夹" else icon_file)
            if c == 1:
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            elif c >= 2:
                item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            table.setItem(r, c, item)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(34)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setShowGrid(False)
    table.setAlternatingRowColors(False)
    hh = table.horizontalHeader()
    hh.setSectionResizeMode(0, QHeaderView.Stretch)
    hh.setSectionResizeMode(1, QHeaderView.Fixed)
    hh.setSectionResizeMode(2, QHeaderView.Fixed)
    hh.setSectionResizeMode(3, QHeaderView.Fixed)
    table.setColumnWidth(1, 110)
    table.setColumnWidth(2, 160)
    table.setColumnWidth(3, 100)
    hh.setHighlightSections(False)
    hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    body.addWidget(table, 1)

    layout.addLayout(body, 1)

    status = QLabel("14 项（7 个文件夹，7 个文件）    225.7 MB")
    status.setStyleSheet("color:#B0B0B0; padding:4px;")
    layout.addWidget(status)

    win.setCentralWidget(root)
    win.show()

    out = REPO / ".probe" / "qt-style.png"
    hwnd = int(win.winId())

    def snap():
        grab(hwnd, out)
        print(f"已保存 {out}")
        app.quit()

    QTimer.singleShot(1500, snap)
    app.exec()
    return 0


if __name__ == "__main__":
    sys.exit(main())

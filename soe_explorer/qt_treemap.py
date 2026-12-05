"""Treemap panel for the Qt build.

The layout maths is shared with the Win32 build (`treemap.py`); only the drawing
changes. Using QPainter instead of GDI means antialiasing, smooth text and DPI
scaling come for free.

Interaction: clicking a folder rectangle drills into it, which is the whole point
of the view — you keep clicking until the space hog is found.
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, QRectF, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .treemap import TreemapItem, build as build_treemap

# Readable, reasonably saturated hues; index by item rank so the biggest block
# keeps a stable colour across folders.
DARK_PALETTE = [
    "#3C78C8", "#D8A038", "#58C878", "#D84848", "#38B8B8",
    "#C838A8", "#A87838", "#58A0D8", "#A0C838", "#8888B8",
]
LIGHT_PALETTE = [
    "#4C8DFF", "#E8A33C", "#5CC97B", "#E85C5C", "#48C4C4",
    "#D450B8", "#B88A48", "#6BAEE8", "#B0D848", "#9A9ACB",
]


class TreemapPanel(QWidget):
    """Owner-drawn treemap of one directory's children."""

    item_activated = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(280)
        self._items: list[TreemapItem] = []
        self._path = ""
        self._dark = True
        self._hover: TreemapItem | None = None
        self._header_h = 30
        self.setMouseTracking(True)

    # ---------- data ----------
    def set_data(self, path: str, rows: list[dict], dark: bool) -> None:
        self._path = path
        self._dark = dark
        items: list[TreemapItem] = []
        for r in rows:
            size = int(r.get("size") or 0)
            if size <= 0:
                continue
            items.append(TreemapItem(
                label=r.get("name") or "",
                value=size,
                path=r.get("path") or "",
                is_dir=bool(r.get("is_dir")),
            ))
        self._items = items
        self._relayout()
        self.update()

    def _relayout(self) -> None:
        w = max(1, self.width())
        h = max(1, self.height() - self._header_h)
        build_treemap(self._items, 0.0, float(self._header_h),
                      float(w), float(h))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._relayout()

    # ---------- hit testing ----------
    def _item_at(self, x: float, y: float) -> TreemapItem | None:
        for it in self._items:
            ix, iy, iw, ih = it.rect
            if iw > 0 and ih > 0 and ix <= x < ix + iw and iy <= y < iy + ih:
                return it
        return None

    def mouseMoveEvent(self, event) -> None:
        pos = event.position()
        hit = self._item_at(pos.x(), pos.y())
        if hit is not self._hover:
            self._hover = hit
            self.update()

    def leaveEvent(self, event) -> None:
        self._hover = None
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            pos = event.position()
            hit = self._item_at(pos.x(), pos.y())
            if hit and hit.is_dir and hit.path and os.path.isdir(hit.path):
                self.item_activated.emit(hit.path)

    # ---------- painting ----------
    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)

        bg = QColor("#202020" if self._dark else "#FFFFFF")
        fg = QColor("#E8E8E8" if self._dark else "#1A1A1A")
        p.fillRect(self.rect(), bg)

        # Header: current folder and total size.
        total = sum(it.value for it in self._items)
        p.setPen(fg)
        f = QFont(self.font())
        f.setBold(True)
        f.setPointSizeF(max(9.0, f.pointSizeF()))
        p.setFont(f)
        header = f"{self._path}    共 {_fmt(total)}"
        fm = QFontMetrics(f)
        p.drawText(QRectF(8, 0, self.width() - 16, self._header_h),
                   Qt.AlignVCenter | Qt.AlignLeft,
                   fm.elidedText(header, Qt.ElideMiddle, self.width() - 16))

        palette = DARK_PALETTE if self._dark else LIGHT_PALETTE
        small = QFont(self.font())
        small.setPointSizeF(max(8.0, small.pointSizeF() - 1))
        fm_small = QFontMetrics(small)

        for n, it in enumerate(self._items):
            x, y, w, h = it.rect
            if w <= 0 or h <= 0:
                continue
            rect = QRectF(x + 1, y + 1, max(1.0, w - 2), max(1.0, h - 2))
            color = QColor(palette[it.color_index % len(palette)])
            if it is self._hover:
                color = color.lighter(125)
            p.fillRect(rect, color)

            if w >= 54 and h >= 30:
                p.setPen(QColor("#FFFFFF"))
                p.setFont(small)
                label = f"{it.label}  {_fmt(it.value)}"
                text = fm_small.elidedText(label, Qt.ElideRight, int(w - 10))
                p.drawText(rect.adjusted(5, 2, -4, -2),
                           Qt.AlignTop | Qt.AlignLeft, text)

        if self._hover is not None:
            x, y, w, h = self._hover.rect
            if w > 0 and h > 0:
                p.setPen(QPen(QColor("#FFFFFF"), 2))
                p.drawRect(QRectF(x + 1, y + 1, w - 2, h - 2))

        p.end()


def _fmt(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    v = float(n)
    for unit in ("KB", "MB", "GB", "TB"):
        v /= 1024.0
        if v < 1024:
            return f"{v:,.1f} {unit}"
    return f"{v:,.1f} PB"

"""Treemap view: an owner-drawn child window showing where space went.

Design
------
The view is a plain child window with its own window procedure. It paints with
GDI in `WM_PAINT` directly from an off-screen bitmap (double buffering), because
drawing hundreds of rectangles straight to the window flickers badly.

Data comes from the index: each direct child of the current directory with its
recursive size. Clicking a rectangle navigates into that directory, which is the
whole point of the view - you keep drilling down until you find the offender.

Colours are generated from a fixed palette indexed by rank, so the biggest item
is always the same colour and the picture is comparable between directories.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import os

from . import theme
from .treemap import TreemapItem, build as build_treemap
from .win32 import (
    user32, gdi32, kernel32, WNDPROC, WNDCLASSW, RECT, PAINTSTRUCT,
    WS_CHILD, WS_VISIBLE, WS_TABSTOP, WS_EX_CLIENTEDGE, WM_PAINT,
    WM_ERASEBKGND, WM_SIZE, WM_LBUTTONDOWN, WM_MOUSEMOVE, WM_DESTROY,
    WM_GETDLGCODE, LRESULT,
)

# BGR palette: distinguishable, low-glare hues similar to WinDirStat/WizTree.
PALETTE_LIGHT = [
    0x00C8783C, 0x0058A0D8, 0x00A0C838, 0x00D84848,
    0x0038B8B8, 0x00C838A8, 0x00A87838, 0x0058C878,
    0x00D88838, 0x003878D8, 0x00888888, 0x00B8B838,
]
PALETTE_DARK = [
    0x00A06030, 0x004078A8, 0x00809E2C, 0x00A83838,
    0x002C9090, 0x00A02C86, 0x00865E2C, 0x0046A060,
    0x00A86C2C, 0x002C60A8, 0x00686868, 0x0090902C,
]

DT_LEFT = 0x0000
DT_VCENTER = 0x0004
DT_SINGLELINE = 0x0020
DT_END_ELLIPSIS = 0x8000
DT_NOPREFIX = 0x0800
TRANSPARENT = 1


def format_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    for unit in ("KB", "MB", "GB", "TB"):
        n /= 1024.0
        if n < 1024:
            return f"{n:,.1f} {unit}"
    return f"{n:,.1f} PB"


class TreemapView:
    """Owner-drawn treemap of one directory's children."""

    def __init__(self, parent_hwnd: int, controller, on_navigate=None):
        self.parent = parent_hwnd
        self.controller = controller
        self.on_navigate = on_navigate
        self.hwnd = None
        self._proc = WNDPROC(self._on_message)
        self._class = "SOETreemapView"
        self._items: list[TreemapItem] = []
        self._current_path = ""
        self._hover: TreemapItem | None = None
        self._font = None
        self._title_font = None
        self._dark = bool(theme.state().get("dark"))
        self._palette = PALETTE_DARK if self._dark else PALETTE_LIGHT
        self._memdc = None
        self._membmp = None
        self._memw = 0
        self._memh = 0
        self._registered = False

    # ---------- creation ----------
    def create(self) -> bool:
        hinst = kernel32.GetModuleHandleW(None)
        if not self._registered:
            wc = WNDCLASSW()
            wc.style = 0x0002 | 0x0020        # CS_HREDRAW | CS_DBLCLKS
            wc.lpfnWndProc = self._proc
            wc.hInstance = hinst
            wc.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(32512))
            wc.hbrBackground = gdi32.CreateSolidBrush(
                0x00202020 if self._dark else 0x00FFFFFF)
            wc.lpszClassName = self._class
            atom = user32.RegisterClassW(ctypes.byref(wc))
            if not atom and ctypes.get_last_error() != 1410:
                return False
            self._registered = True

        self.hwnd = user32.CreateWindowExW(
            WS_EX_CLIENTEDGE, self._class, "",
            WS_CHILD | WS_VISIBLE | WS_TABSTOP,
            0, 0, 10, 10, self.parent, None, hinst, None,
        )
        if not self.hwnd:
            return False
        self._create_fonts()
        return True

    def _create_fonts(self) -> None:
        scale = theme.get_dpi_scale()
        self._font = gdi32.CreateFontW(
            -max(12, int(12 * scale)), 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 0, 0, "Segoe UI")
        self._title_font = gdi32.CreateFontW(
            -max(14, int(14 * scale)), 0, 0, 0, 700, 0, 0, 0, 1, 0, 0, 0, 0, "Segoe UI")

    def destroy(self) -> None:
        if self._memdc:
            gdi32.DeleteDC(self._memdc)
            self._memdc = None
        if self._membmp:
            gdi32.DeleteObject(self._membmp)
            self._membmp = None
        for f in (self._font, self._title_font):
            if f:
                gdi32.DeleteObject(f)
        self._font = self._title_font = None
        if self.hwnd:
            user32.DestroyWindow(self.hwnd)
            self.hwnd = None

    # ---------- data ----------
    def set_path(self, path: str, children: list[dict]) -> None:
        """Rebuild the treemap for `path` from indexed children."""
        self._current_path = path
        items: list[TreemapItem] = []
        for c in children:
            size = int(c.get("size") or 0)
            if size <= 0:
                continue
            items.append(TreemapItem(
                label=c.get("name") or "",
                value=size,
                path=c.get("path") or "",
                is_dir=bool(c.get("is_dir")),
            ))
        self._items = items
        self._layout_items()
        if self.hwnd:
            user32.InvalidateRect(self.hwnd, None, True)

    def _layout_items(self) -> None:
        if not self.hwnd:
            return
        r = RECT()
        user32.GetClientRect(self.hwnd, ctypes.byref(r))
        W = max(1, r.right - r.left)
        H = max(1, r.bottom - r.top)
        pad = 4
        # Reserve a header strip for the current path.
        header = max(18, int(22 * theme.get_dpi_scale()))
        build_treemap(self._items, pad, header + pad,
                      max(1, W - pad * 2), max(1, H - header - pad * 2))

    def layout(self) -> None:
        self._layout_items()
        if self.hwnd:
            user32.InvalidateRect(self.hwnd, None, True)

    def hit_test(self, x: int, y: int) -> TreemapItem | None:
        for it in self._items:
            ix, iy, iw, ih = it.rect
            if iw > 0 and ih > 0 and ix <= x < ix + iw and iy <= y < iy + ih:
                return it
        return None

    # ---------- painting ----------
    def _ensure_buffer(self, hdc, W: int, H: int) -> bool:
        if self._memdc and self._memw == W and self._memh == H:
            return True
        if self._memdc:
            gdi32.DeleteDC(self._memdc)
            self._memdc = None
        if self._membmp:
            gdi32.DeleteObject(self._membmp)
            self._membmp = None
        self._memdc = gdi32.CreateCompatibleDC(hdc)
        if not self._memdc:
            return False
        self._membmp = gdi32.CreateCompatibleBitmap(hdc, W, H)
        if not self._membmp:
            return False
        gdi32.SelectObject(self._memdc, self._membmp)
        self._memw, self._memh = W, H
        return True

    def _paint(self, hwnd) -> None:
        ps = PAINTSTRUCT()
        hdc = user32.BeginPaint(ctypes.c_void_p(hwnd), ctypes.byref(ps))
        if not hdc:
            return
        try:
            r = RECT()
            user32.GetClientRect(hwnd, ctypes.byref(r))
            W, H = max(1, r.right), max(1, r.bottom)

            if not self._ensure_buffer(hdc, W, H):
                self._paint_direct(hdc, W, H)
                return

            bg = 0x00202020 if self._dark else 0x00FFFFFF
            fg = 0x00E8E8E8 if self._dark else 0x00202020
            brush = gdi32.CreateSolidBrush(bg)
            fill = RECT(0, 0, W, H)
            user32.FillRect(self._memdc, ctypes.byref(fill), brush)
            gdi32.DeleteObject(brush)

            gdi32.SetBkMode(self._memdc, TRANSPARENT)
            self._draw_header(self._memdc, W, fg)
            self._draw_rects(self._memdc, fg)
            gdi32.BitBlt(hdc, 0, 0, W, H, self._memdc, 0, 0, 0x00CC0020)
        finally:
            user32.EndPaint(hwnd, ctypes.byref(ps))

    def _paint_direct(self, hdc, W: int, H: int) -> None:
        bg = 0x00202020 if self._dark else 0x00FFFFFF
        fg = 0x00E8E8E8 if self._dark else 0x00202020
        brush = gdi32.CreateSolidBrush(bg)
        fill = RECT(0, 0, W, H)
        user32.FillRect(hdc, ctypes.byref(fill), brush)
        gdi32.DeleteObject(brush)
        gdi32.SetBkMode(hdc, TRANSPARENT)
        self._draw_header(hdc, W, fg)
        self._draw_rects(hdc, fg)

    def _draw_header(self, hdc, W: int, fg: int) -> None:
        scale = theme.get_dpi_scale()
        header = max(18, int(22 * scale))
        gdi32.SelectObject(hdc, self._title_font)
        gdi32.SetTextColor(hdc, fg)
        total = sum(it.value for it in self._items)
        title = f"{self._current_path}    共 {format_size(total)}"
        rect = RECT(4, 0, W - 4, header)
        user32.DrawTextW(hdc, title, -1, ctypes.byref(rect),
                         DT_LEFT | DT_VCENTER | DT_SINGLELINE
                         | DT_END_ELLIPSIS | DT_NOPREFIX)

    def _draw_rects(self, hdc, fg: int) -> None:
        gdi32.SelectObject(hdc, self._font)
        scale = theme.get_dpi_scale()
        min_label_w = int(46 * scale)
        min_label_h = int(14 * scale)

        for n, it in enumerate(self._items):
            x, y, ww, hh = (int(round(v)) for v in it.rect)
            if ww <= 0 or hh <= 0:
                continue
            color = self._palette[it.color_index % len(self._palette)]
            brush = gdi32.CreateSolidBrush(color)
            rr = RECT(x, y, x + ww, y + hh)

            # Inset by one pixel so adjacent rectangles stay distinguishable.
            inner = RECT(x + 1, y + 1, x + ww - 1, y + hh - 1)
            user32.FillRect(hdc, ctypes.byref(inner), brush)
            gdi32.DeleteObject(brush)

            if ww >= min_label_w and hh >= min_label_h:
                # White-ish text reads well on all palette colours.
                gdi32.SetTextColor(hdc, 0x00FFFFFF)
                lr = RECT(x + 4, y + 2, x + ww - 2, y + hh - 2)
                label = f"{it.label}\n{format_size(it.value)}"
                user32.DrawTextW(hdc, label, -1, ctypes.byref(lr),
                                 DT_LEFT | DT_NOPREFIX | DT_END_ELLIPSIS)

        # Hover outline last so it is never covered.
        if self._hover is not None:
            hx, hy, hw_, hh_ = (int(round(v)) for v in self._hover.rect)
            if hw_ > 0 and hh_ > 0:
                pen = gdi32.CreatePen(0, max(2, int(2 * scale)), 0x00FFFFFF)
                old = gdi32.SelectObject(hdc, pen)
                oldbrush = gdi32.SelectObject(hdc, gdi32.GetStockObject(5))  # NULL_BRUSH
                gdi32.Rectangle(hdc, hx, hy, hx + hw_, hy + hh_)
                gdi32.SelectObject(hdc, oldbrush)
                gdi32.SelectObject(hdc, old)
                gdi32.DeleteObject(pen)

    # ---------- messages ----------
    def _on_message(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_PAINT:
                self._paint(hwnd)
                return 0
            if msg == WM_ERASEBKGND:
                return 1
            if msg == WM_SIZE:
                self._layout_items()
                return 0
            if msg == WM_MOUSEMOVE:
                x = ctypes.c_short(lparam & 0xFFFF).value
                y = ctypes.c_short((lparam >> 16) & 0xFFFF).value
                hit = self.hit_test(x, y)
                if hit is not self._hover:
                    self._hover = hit
                    user32.InvalidateRect(hwnd, None, True)
                return 0
            if msg == WM_LBUTTONDOWN:
                x = ctypes.c_short(lparam & 0xFFFF).value
                y = ctypes.c_short((lparam >> 16) & 0xFFFF).value
                hit = self.hit_test(x, y)
                if hit and hit.is_dir and hit.path and self.on_navigate:
                    self.on_navigate(hit.path)
                return 0
            if msg == WM_DESTROY:
                return 0
        except Exception as exc:
            import traceback
            print(f"treemap message error (0x{msg:X}): {exc}",
                  file=__import__("sys").stderr)
            traceback.print_exc()
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

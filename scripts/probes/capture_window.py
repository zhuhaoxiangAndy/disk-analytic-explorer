"""Capture the app window to PNG using PrintWindow (DPI-safe).

Run:  python scripts/probes/capture_window.py [out.png] [--dark]

PrintWindow makes the window render itself into a memory DC, so the capture is
unaffected by screen coordinates, DPI scaling or occlusion.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import struct
import sys
import threading
import time
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from soe_explorer import theme
from soe_explorer.win32 import (init_common_controls, user32, post_message,
                               WM_CLOSE, RECT, SW_SHOW)

gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

user32.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(RECT)]
user32.GetDC.argtypes = [w.HWND]
user32.GetDC.restype = w.HDC
user32.ReleaseDC.argtypes = [w.HWND, w.HDC]
user32.PrintWindow.argtypes = [w.HWND, w.HDC, w.UINT]
user32.PrintWindow.restype = w.BOOL

gdi32.CreateCompatibleDC.argtypes = [w.HDC]
gdi32.CreateCompatibleDC.restype = w.HDC
gdi32.CreateCompatibleBitmap.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = w.HBITMAP
gdi32.SelectObject.argtypes = [w.HDC, w.HANDLE]
gdi32.SelectObject.restype = w.HANDLE
gdi32.DeleteObject.argtypes = [w.HANDLE]
gdi32.DeleteDC.argtypes = [w.HDC]
gdi32.GetDIBits.argtypes = [w.HDC, w.HBITMAP, w.UINT, w.UINT,
                            ctypes.c_void_p, ctypes.c_void_p, w.UINT]
gdi32.GetDIBits.restype = ctypes.c_int

PW_RENDERFULLCONTENT = 2
DIB_RGB_COLORS = 0


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", w.DWORD), ("biWidth", ctypes.c_long),
        ("biHeight", ctypes.c_long), ("biPlanes", w.WORD),
        ("biBitCount", w.WORD), ("biCompression", w.DWORD),
        ("biSizeImage", w.DWORD), ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", w.DWORD),
        ("biClrImportant", w.DWORD),
    ]


def write_png(path: Path, width: int, height: int, bgra: bytes) -> None:
    rows = []
    for y in range(height):
        off = y * width * 4
        row = bytearray(width * 3)
        for x in range(width):
            b = bgra[off + x * 4]
            g = bgra[off + x * 4 + 1]
            r = bgra[off + x * 4 + 2]
            row[x * 3] = r
            row[x * 3 + 1] = g
            row[x * 3 + 2] = b
        rows.append(bytes(row))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + r for r in rows)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
           + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
    path.write_bytes(png)


def capture(hwnd: int, out: Path) -> bool:
    rect = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    width = rect.right - rect.left
    height = rect.bottom - rect.top
    if width <= 0 or height <= 0:
        print("窗口尺寸无效", file=sys.stderr)
        return False

    hdc_screen = user32.GetDC(None)
    hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
    hbmp = gdi32.CreateCompatibleBitmap(hdc_screen, width, height)
    gdi32.SelectObject(hdc_mem, hbmp)

    ok = user32.PrintWindow(hwnd, hdc_mem, PW_RENDERFULLCONTENT)
    if not ok:
        print("PrintWindow 返回 0", file=sys.stderr)

    bi = BITMAPINFOHEADER()
    bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bi.biWidth = width
    bi.biHeight = -height
    bi.biPlanes = 1
    bi.biBitCount = 32
    bi.biCompression = 0
    buf = ctypes.create_string_buffer(width * height * 4)
    got = gdi32.GetDIBits(hdc_mem, hbmp, 0, height, buf,
                          ctypes.byref(bi), DIB_RGB_COLORS)

    gdi32.DeleteObject(hbmp)
    gdi32.DeleteDC(hdc_mem)
    user32.ReleaseDC(None, hdc_screen)

    if not got:
        print("GetDIBits 失败", file=sys.stderr)
        return False

    write_png(out, width, height, buf.raw)
    print(f"已保存 {out} ({width}x{height}, {out.stat().st_size} 字节)")
    return True


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dark = "--dark" in sys.argv
    out = Path(args[0]) if args else (REPO / ".probe" / "window.png")
    out.parent.mkdir(parents=True, exist_ok=True)

    report = theme.apply_all(dark=dark)
    print("主题报告:", report)

    if not init_common_controls():
        print("警告: InitCommonControlsEx 失败", file=sys.stderr)

    from soe_explorer.app import Controller
    from soe_explorer.ui import ExplorerWindow

    ctl = Controller(db_path=str(REPO / ".probe" / "gui.db"))
    ctl.init_db()
    win = ExplorerWindow(controller=ctl, start_path=str(REPO))
    ctl.window = win
    if not win.create():
        print("创建窗口失败", file=sys.stderr)
        return 1
    user32.ShowWindow(win.hwnd, SW_SHOW)
    user32.UpdateWindow(win.hwnd)

    def worker() -> None:
        time.sleep(2.0)
        capture(win.hwnd, out)
        post_message(win.hwnd, WM_CLOSE, 0, 0)

    threading.Thread(target=worker, daemon=True).start()
    win.run()
    ctl.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

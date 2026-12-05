"""Screenshot helper: launch the GUI, wait, capture the window region.

Uses only GDI (BitBlt + GetDIBits) through ctypes, then writes a BMP and
converts it to PNG with numpy-free pure-Python zlib. No third-party screenshot
library is needed, which matters because new .pyd files are blocked here.
"""
import ctypes
import ctypes.wintypes as w
import struct
import sys
from pathlib import Path
import threading
import time
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from soe_explorer.win32 import init_common_controls, user32, post_message, WM_CLOSE, RECT

gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

user32.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(RECT)]
user32.GetDC.argtypes = [w.HWND]
user32.GetDC.restype = w.HDC
user32.ReleaseDC.argtypes = [w.HWND, w.HDC]

gdi32.CreateCompatibleDC.argtypes = [w.HDC]
gdi32.CreateCompatibleDC.restype = w.HDC
gdi32.CreateCompatibleBitmap.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = w.HBITMAP
gdi32.SelectObject.argtypes = [w.HDC, w.HANDLE]
gdi32.SelectObject.restype = w.HANDLE
gdi32.BitBlt.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                         ctypes.c_int, w.HDC, ctypes.c_int, ctypes.c_int, w.DWORD]
gdi32.DeleteObject.argtypes = [w.HANDLE]
gdi32.DeleteDC.argtypes = [w.HDC]
gdi32.GetDIBits.argtypes = [w.HDC, w.HBITMAP, w.UINT, w.UINT, ctypes.c_void_p,
                            ctypes.c_void_p, w.UINT]
gdi32.GetDIBits.restype = ctypes.c_int
user32.PrintWindow.argtypes = [w.HWND, w.HDC, w.UINT]
user32.PrintWindow.restype = w.BOOL
PW_RENDERFULLCONTENT = 2

SRCCOPY = 0x00CC0020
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


def capture(hwnd, out_png):
    rect = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    width = rect.right - rect.left
    height = rect.bottom - rect.top
    if width <= 0 or height <= 0:
        print("invalid window rect")
        return False

    hdc_screen = user32.GetDC(None)
    hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
    hbmp = gdi32.CreateCompatibleBitmap(hdc_screen, width, height)
    gdi32.SelectObject(hdc_mem, hbmp)
    ok = user32.PrintWindow(hwnd, hdc_mem, PW_RENDERFULLCONTENT)
    if not ok:
        print("PrintWindow returned 0, falling back to BitBlt")
        ok = gdi32.BitBlt(hdc_mem, 0, 0, width, height, hdc_screen,
                          rect.left, rect.top, SRCCOPY)
        if not ok:
            print("BitBlt failed")
            return False

    bi = BITMAPINFOHEADER()
    bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bi.biWidth = width
    bi.biHeight = -height           # top-down
    bi.biPlanes = 1
    bi.biBitCount = 32
    bi.biCompression = 0
    bufsize = width * height * 4
    buf = ctypes.create_string_buffer(bufsize)
    got = gdi32.GetDIBits(hdc_mem, hbmp, 0, height, buf, ctypes.byref(bi), DIB_RGB_COLORS)
    if not got:
        print("GetDIBits failed err=", ctypes.get_last_error())
    print(f"GetDIBits rows={got} size={width}x{height}")

    gdi32.DeleteObject(hbmp)
    gdi32.DeleteDC(hdc_mem)
    user32.ReleaseDC(None, hdc_screen)

    raw = buf.raw
    # BGRA -> RGB rows
    rows = []
    for y in range(height):
        off = y * width * 4
        row = bytearray(width * 3)
        for x in range(width):
            b, g, r = raw[off + x*4], raw[off + x*4 + 1], raw[off + x*4 + 2]
            row[x*3] = r
            row[x*3+1] = g
            row[x*3+2] = b
        rows.append(bytes(row))

    # PNG encode
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw_scan = b"".join(b"\x00" + r for r in rows)
    idat = zlib.compress(raw_scan, 6)
    png = sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
    with open(out_png, "wb") as f:
        f.write(png)
    print(f"wrote {out_png} ({len(png)} bytes)")
    return True


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else r"D:\Downloads\SOE888\explorer\.probe\window.png"
    from soe_explorer.app import Controller
    from soe_explorer.ui import ExplorerWindow

    assert init_common_controls()
    ctl = Controller(db_path=r"D:\Downloads\SOE888\explorer\.probe\gui.db")
    ctl.init_db()
    win = ExplorerWindow(controller=ctl, start_path=r"D:\Downloads\SOE888\explorer")
    ctl.window = win
    assert win.create()
    user32.ShowWindow(win.hwnd, 5)
    user32.UpdateWindow(win.hwnd)

    def worker():
        time.sleep(2.0)
        capture(win.hwnd, out)
        post_message(win.hwnd, WM_CLOSE, 0, 0)

    threading.Thread(target=worker, daemon=True).start()
    win.run()
    ctl.close()


if __name__ == "__main__":
    main()

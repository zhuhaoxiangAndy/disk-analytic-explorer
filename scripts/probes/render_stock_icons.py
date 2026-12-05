"""Render candidate stock icons into a PNG contact sheet.

Choosing toolbar icons from IDs alone is guesswork, because SHSTOCKICONID
numbers are undocumented in practice and several IDs share one glyph. This
draws each candidate at 32 px with its ID underneath so the right ones can be
picked by looking.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import struct
import sys
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

sh = ctypes.WinDLL("shell32")
u = ctypes.WinDLL("user32")
g = ctypes.WinDLL("gdi32")

SHGSI_ICON = 0x100
SHGSI_LARGEICON = 0x0


class ICONINFO_SHELL(ctypes.Structure):
    _fields_ = [
        ("cbSize", w.DWORD), ("hIcon", w.HICON), ("iSysImageIndex", ctypes.c_int),
        ("iIcon", ctypes.c_int), ("szPath", w.WCHAR * 260),
    ]


class BIH(ctypes.Structure):
    _fields_ = [
        ("s", w.DWORD), ("wd", ctypes.c_long), ("ht", ctypes.c_long),
        ("pl", w.WORD), ("bc", w.WORD), ("cmp", w.DWORD), ("sz", w.DWORD),
        ("xp", ctypes.c_long), ("yp", ctypes.c_long),
        ("cu", w.DWORD), ("ci", w.DWORD),
    ]


sh.SHGetStockIconInfo.argtypes = [ctypes.c_int, w.UINT, ctypes.POINTER(ICONINFO_SHELL)]
sh.SHGetStockIconInfo.restype = ctypes.c_long
u.DestroyIcon.argtypes = [w.HICON]
u.DrawIconEx.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int, w.HICON,
                         ctypes.c_int, ctypes.c_int, w.UINT, w.HANDLE, w.UINT]
u.GetDC.restype = w.HDC
u.ReleaseDC.argtypes = [w.HWND, w.HDC]
g.CreateCompatibleDC.argtypes = [w.HDC]
g.CreateCompatibleDC.restype = w.HDC
g.CreateCompatibleBitmap.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int]
g.CreateCompatibleBitmap.restype = w.HBITMAP
g.SelectObject.argtypes = [w.HDC, w.HANDLE]
g.SelectObject.restype = w.HANDLE
g.GetDIBits.argtypes = [w.HDC, w.HBITMAP, w.UINT, w.UINT, ctypes.c_void_p,
                        ctypes.c_void_p, w.UINT]
g.GetDIBits.restype = ctypes.c_int
g.DeleteObject.argtypes = [w.HANDLE]
g.DeleteDC.argtypes = [w.HDC]
g.CreateSolidBrush.argtypes = [w.DWORD]
g.CreateSolidBrush.restype = w.HBRUSH
u.FillRect.argtypes = [w.HDC, ctypes.POINTER(w.RECT), w.HBRUSH]
u.FillRect.restype = ctypes.c_int

CELL = 48
COLS = 12

CANDIDATES = list(range(0, 40)) + [77, 84, 99, 100, 132, 133, 134, 135,
                                   136, 137, 138, 139, 140]


def main() -> int:
    ids = []
    for sid in CANDIDATES:
        info = ICONINFO_SHELL()
        info.cbSize = ctypes.sizeof(ICONINFO_SHELL)
        hr = sh.SHGetStockIconInfo(sid, SHGSI_ICON | SHGSI_LARGEICON, ctypes.byref(info))
        if hr == 0 and info.hIcon:
            ids.append((sid, info.hIcon))
    print(f"可用图标 {len(ids)} 个")

    rows = (len(ids) + COLS - 1) // COLS
    W, H = COLS * CELL, rows * CELL

    hs = u.GetDC(None)
    hm = g.CreateCompatibleDC(hs)
    hb = g.CreateCompatibleBitmap(hs, W, H)
    g.SelectObject(hm, hb)
    brush = g.CreateSolidBrush(0x00FFFFFF)
    fill = w.RECT(0, 0, W, H)
    u.FillRect(hm, ctypes.byref(fill), brush)
    g.DeleteObject(brush)

    for n, (sid, hicon) in enumerate(ids):
        cx = (n % COLS) * CELL + 8
        cy = (n // COLS) * CELL + 4
        u.DrawIconEx(hm, cx, cy, hicon, 32, 32, 0, None, 3)
        # Label with the SIID so each cell can be identified.
        g.TextOutW.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int,
                               w.LPCWSTR, ctypes.c_int]
        g.TextOutW(hm, cx, cy + 34, str(sid), len(str(sid)))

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
    for _sid, hicon in ids:
        u.DestroyIcon(hicon)

    raw = buf.raw
    rowsdata = []
    for y in range(H):
        o = y * W * 4
        row = bytearray(W * 3)
        for x in range(W):
            row[x * 3] = raw[o + x * 4 + 2]
            row[x * 3 + 1] = raw[o + x * 4 + 1]
            row[x * 3 + 2] = raw[o + x * 4]
        rowsdata.append(bytes(row))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
           + chunk(b"IDAT", zlib.compress(b"".join(b"\x00" + r for r in rowsdata), 6))
           + chunk(b"IEND", b""))
    out = REPO / ".probe" / "stock-icons.png"
    out.write_bytes(png)
    print(f"已保存 {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

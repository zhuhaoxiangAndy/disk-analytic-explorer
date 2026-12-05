"""Render the exact icons the app puts in its ImageList.

The list shows a black box for .txt files while folders look right. This draws
the ImageList contents at a large scale so the actual glyph is visible, which
tells us whether the wrong icon is being added or the right one renders badly.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import struct
import sys
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from soe_explorer import theme

theme.apply_all(dark=False)

from soe_explorer.icons import IconCache, comctl32

u = ctypes.WinDLL("user32")
g = ctypes.WinDLL("gdi32")

IML_8 = None


class BIH(ctypes.Structure):
    _fields_ = [
        ("s", w.DWORD), ("wd", ctypes.c_long), ("ht", ctypes.c_long),
        ("pl", w.WORD), ("bc", w.WORD), ("cmp", w.DWORD), ("sz", w.DWORD),
        ("xp", ctypes.c_long), ("yp", ctypes.c_long),
        ("cu", w.DWORD), ("ci", w.DWORD),
    ]


comctl32.ImageList_GetIcon.argtypes = [w.HANDLE, ctypes.c_int, w.UINT]
comctl32.ImageList_GetIcon.restype = w.HICON
u.DrawIconEx.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int, w.HICON,
                         ctypes.c_int, ctypes.c_int, w.UINT, w.HANDLE, w.UINT]
u.DestroyIcon.argtypes = [w.HICON]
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
g.TextOutW.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int, w.LPCWSTR, ctypes.c_int]

CELL = 80
COLS = 4


def main() -> int:
    ic = IconCache(small=True, size=32)
    kinds = [("adir", True), ("aaa.txt", False), (".gitignore", False),
             ("x.py", False), ("b.zip", False), ("c.docx", False)]
    entries = []
    for name, is_dir in kinds:
        idx = ic.for_kind(name, is_dir)
        entries.append((name, idx))

    print("ImageList 内容:")
    for name, idx in entries:
        print(f"  {name:14s} -> 索引 {idx}")
    print(f"  总数 {ic.count()}")

    rows = (len(entries) + COLS - 1) // COLS
    W, H = COLS * CELL, rows * (CELL + 16)

    hs = u.GetDC(None)
    hm = g.CreateCompatibleDC(hs)
    hb = g.CreateCompatibleBitmap(hs, W, H)
    g.SelectObject(hm, hb)
    brush = g.CreateSolidBrush(0x00FFFFFF)
    fill = w.RECT(0, 0, W, H)
    u.FillRect(hm, ctypes.byref(fill), brush)
    g.DeleteObject(brush)

    for n, (name, idx) in enumerate(entries):
        cx = (n % COLS) * CELL + 8
        cy = (n // COLS) * (CELL + 16) + 4
        hicon = comctl32.ImageList_GetIcon(ic.himl, idx, 0)
        if hicon:
            # Draw at 3x so a 32 px icon becomes 96 px and the glyph is obvious.
            u.DrawIconEx(hm, cx, cy, hicon, 64, 64, 0, None, 3)
            u.DestroyIcon(hicon)
        label = f"{idx} {name}"[:12]
        g.TextOutW(hm, cx, cy + 66, label, len(label))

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
    sig = bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])
    png = (sig + chunk(b"IHDR", ihdr)
           + chunk(b"IDAT", zlib.compress(b"".join(b"\x00" + r for r in rowsdata), 6))
           + chunk(b"IEND", b""))
    out = REPO / ".probe" / "imagelist-icons.png"
    out.write_bytes(png)
    print(f"已保存 {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

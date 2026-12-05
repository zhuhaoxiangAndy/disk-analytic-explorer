"""Find the real Windows 11 toolbar icons inside system DLLs.

SHGetStockIconInfo only exposes ~181 legacy IDs and lacks cut/copy/paste/delete
glyphs in the modern style. Explorer itself loads icons from imageres.dll and
shell32.dll by index. This probe extracts candidate indices from those DLLs and
renders them so the right ones can be identified visually.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import struct
import sys
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

shell32 = ctypes.WinDLL("shell32")
u = ctypes.WinDLL("user32")
g = ctypes.WinDLL("gdi32")


class BIH(ctypes.Structure):
    _fields_ = [
        ("s", w.DWORD), ("wd", ctypes.c_long), ("ht", ctypes.c_long),
        ("pl", w.WORD), ("bc", w.WORD), ("cmp", w.DWORD), ("sz", w.DWORD),
        ("xp", ctypes.c_long), ("yp", ctypes.c_long),
        ("cu", w.DWORD), ("ci", w.DWORD),
    ]


shell32.ExtractIconExW.argtypes = [w.LPCWSTR, ctypes.c_int,
                                   ctypes.POINTER(w.HICON), ctypes.POINTER(w.HICON),
                                   w.UINT]
shell32.ExtractIconExW.restype = w.UINT
u.DestroyIcon.argtypes = [w.HICON]
u.GetDC.restype = w.HDC
u.ReleaseDC.argtypes = [w.HWND, w.HDC]
u.DrawIconEx.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int, w.HICON,
                         ctypes.c_int, ctypes.c_int, w.UINT, w.HANDLE, w.UINT]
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

DLLS = [
    (r"C:\Windows\System32\imageres.dll", 360),
    (r"C:\Windows\System32\shell32.dll", 340),
]
CELL = 46
COLS = 16


def extract(dll: str, idx: int) -> int:
    large = w.HICON()
    small = w.HICON()
    n = shell32.ExtractIconExW(dll, idx, ctypes.byref(large), ctypes.byref(small), 1)
    if n and small.value:
        if large.value:
            u.DestroyIcon(large)
        return int(small.value)
    if large.value:
        return int(large.value)
    return 0


def main() -> int:
    cells: list[tuple[str, int, int]] = []   # (dll short, index, hicon)
    for dll, count in DLLS:
        short = Path(dll).stem
        got = 0
        for idx in range(count):
            h = extract(dll, idx)
            if h:
                cells.append((short, idx, h))
                got += 1
        print(f"  {short}: 取到 {got} 个图标")

    if not cells:
        print("没有取到任何图标")
        return 1

    W = COLS * CELL
    H = ((len(cells) + COLS - 1) // COLS) * CELL + 20
    hs = u.GetDC(None)
    hm = g.CreateCompatibleDC(hs)
    hb = g.CreateCompatibleBitmap(hs, W, H)
    g.SelectObject(hm, hb)
    brush = g.CreateSolidBrush(0x00FFFFFF)
    fill = w.RECT(0, 0, W, H)
    u.FillRect(hm, ctypes.byref(fill), brush)
    g.DeleteObject(brush)

    for n, (short, idx, hicon) in enumerate(cells):
        cx = (n % COLS) * CELL + 6
        cy = (n // COLS) * CELL + 3
        u.DrawIconEx(hm, cx, cy, hicon, 32, 32, 0, None, 3)
        label = f"{idx}"
        g.TextOutW(hm, cx, cy + 33, label, len(label))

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
    for _s, _i, h in cells:
        u.DestroyIcon(h)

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
    out = REPO / ".probe" / "dll-icons.png"
    out.write_bytes(png)
    print(f"共 {len(cells)} 个，已保存 {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

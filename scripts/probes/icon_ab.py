"""A/B experiment: does a ListView actually draw icons?

Two identical ListViews in one window: A has an ImageList with real shell
icons, B has none. Both are captured with PrintWindow. If A shows icons and B
does not, the icon pipeline works and any missing icons elsewhere are a
layout/config problem rather than a broken icon list.

Run: python scripts/probes/icon_ab.py
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import struct
import sys
import time
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from soe_explorer import theme

theme.apply_all(dark=False)

from soe_explorer.win32 import (init_common_controls, kernel32, send_message,
                                LVITEMW, LVIF_TEXT, LVIF_IMAGE, WS_CHILD,
                                WS_VISIBLE, WS_BORDER, LVS_REPORT, RECT)

u = ctypes.WinDLL("user32", use_last_error=True)
g = ctypes.WinDLL("gdi32", use_last_error=True)
cc = ctypes.WinDLL("comctl32", use_last_error=True)
sh = ctypes.WinDLL("shell32", use_last_error=True)

u.CreateWindowExW.restype = w.HWND
u.CreateWindowExW.argtypes = [
    w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    w.HWND, w.HMENU, w.HINSTANCE, ctypes.c_void_p,
]
u.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(RECT)]
u.PrintWindow.argtypes = [w.HWND, w.HDC, w.UINT]
u.PrintWindow.restype = w.BOOL
u.GetDC.restype = w.HDC
u.ReleaseDC.argtypes = [w.HWND, w.HDC]
u.DestroyIcon.argtypes = [w.HICON]
u.RegisterClassW.argtypes = [ctypes.c_void_p]

g.CreateCompatibleDC.restype = w.HDC
g.CreateCompatibleBitmap.restype = w.HBITMAP
g.SelectObject.argtypes = [w.HDC, w.HANDLE]
g.SelectObject.restype = w.HANDLE
g.GetDIBits.argtypes = [w.HDC, w.HBITMAP, w.UINT, w.UINT,
                        ctypes.c_void_p, ctypes.c_void_p, w.UINT]
g.GetDIBits.restype = ctypes.c_int
g.DeleteObject.argtypes = [w.HANDLE]
g.DeleteDC.argtypes = [w.HDC]
g.CreateFontW.restype = w.HFONT

cc.ImageList_Create.argtypes = [ctypes.c_int, ctypes.c_int, w.UINT,
                                ctypes.c_int, ctypes.c_int]
cc.ImageList_Create.restype = w.HANDLE
cc.ImageList_AddIcon.argtypes = [w.HANDLE, w.HICON]
cc.ImageList_AddIcon.restype = ctypes.c_int

sh.SHGetFileInfoW.argtypes = [w.LPCWSTR, w.DWORD, ctypes.c_void_p, w.UINT, w.UINT]
sh.SHGetFileInfoW.restype = ctypes.c_size_t

LVM_SETIMAGELIST = 0x1003
LVM_INSERTCOLUMNW = 0x1061
LVM_INSERTITEMW = 0x104D
LVCF_FMT, LVCF_WIDTH, LVCF_TEXT, LVCF_SUBITEM = 0x1, 0x2, 0x4, 0x8


class SHFILEINFOW(ctypes.Structure):
    _fields_ = [
        ("hIcon", w.HICON), ("iIcon", ctypes.c_int),
        ("dwAttributes", w.DWORD),
        ("szDisplayName", w.WCHAR * 260), ("szTypeName", w.WCHAR * 80),
    ]


class LVCOLUMNW(ctypes.Structure):
    _fields_ = [
        ("mask", w.UINT), ("fmt", ctypes.c_int), ("cx", ctypes.c_int),
        ("pszText", w.LPWSTR), ("cchTextMax", ctypes.c_int),
        ("iSubItem", ctypes.c_int), ("iImage", ctypes.c_int),
        ("iOrder", ctypes.c_int), ("cxMin", ctypes.c_int),
        ("cxDefault", ctypes.c_int), ("cxIdeal", ctypes.c_int),
    ]


class BIH(ctypes.Structure):
    _fields_ = [
        ("s", w.DWORD), ("wd", ctypes.c_long), ("ht", ctypes.c_long),
        ("pl", w.WORD), ("bc", w.WORD), ("cmp", w.DWORD), ("sz", w.DWORD),
        ("xp", ctypes.c_long), ("yp", ctypes.c_long),
        ("cu", w.DWORD), ("ci", w.DWORD),
    ]


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", w.UINT), ("lpfnWndProc", ctypes.c_void_p),
        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
        ("hInstance", w.HINSTANCE), ("hIcon", w.HICON),
        ("hCursor", w.HANDLE), ("hbrBackground", w.HBRUSH),
        ("lpszMenuName", w.LPCWSTR), ("lpszClassName", w.LPCWSTR),
    ]


def grab(hwnd: int, path: Path) -> bool:
    r = RECT()
    u.GetWindowRect(hwnd, ctypes.byref(r))
    W, H = r.right - r.left, r.bottom - r.top
    hs = u.GetDC(None)
    hm = g.CreateCompatibleDC(hs)
    hb = g.CreateCompatibleBitmap(hs, W, H)
    g.SelectObject(hm, hb)
    u.PrintWindow(hwnd, hm, 2)
    bi = BIH()
    bi.s = ctypes.sizeof(BIH)
    bi.wd = W
    bi.ht = -H
    bi.pl = 1
    bi.bc = 32
    buf = ctypes.create_string_buffer(W * H * 4)
    got = g.GetDIBits(hm, hb, 0, H, buf, ctypes.byref(bi), 0)
    g.DeleteObject(hb)
    g.DeleteDC(hm)
    u.ReleaseDC(None, hs)
    if not got:
        return False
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
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
           + chunk(b"IDAT", zlib.compress(b"".join(b"\x00" + r for r in rows), 6))
           + chunk(b"IEND", b""))
    path.write_bytes(png)
    return True


def make_imagelist(size: int) -> int:
    il = cc.ImageList_Create(size, size, 0x20, 8, 64)   # ILC_COLOR32
    for name, attrs in (("folder", 0x10), ("x.txt", 0x80), ("x.py", 0x80)):
        fi = SHFILEINFOW()
        sh.SHGetFileInfoW(name, attrs, ctypes.byref(fi), ctypes.sizeof(fi),
                          0x100 | 0x10 | 0x1)
        if fi.hIcon:
            cc.ImageList_AddIcon(il, fi.hIcon)
            u.DestroyIcon(fi.hIcon)
    return il


def build(parent: int, y: int, with_icons: bool, hinst) -> int:
    lv = u.CreateWindowExW(
        0x200, "SysListView32", "", WS_CHILD | WS_VISIBLE | WS_BORDER | LVS_REPORT,
        10, y, 720, 180, parent, None, hinst, None)
    f = g.CreateFontW(-24, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 0, 0, "Segoe UI")
    send_message(lv, 0x30, f, 1)        # WM_SETFONT

    if with_icons:
        il = make_imagelist(24)
        send_message(lv, LVM_SETIMAGELIST, 0, il)

    col = LVCOLUMNW()
    col.mask = LVCF_FMT | LVCF_WIDTH | LVCF_TEXT | LVCF_SUBITEM
    col.cx = 300
    col.iSubItem = 0
    title = ctypes.c_wchar_p("名称")
    col.pszText = ctypes.cast(title, w.LPWSTR)
    send_message(lv, LVM_INSERTCOLUMNW, 0, ctypes.byref(col))

    items = [("folder", 1), ("x.txt", 2), ("x.py", 3)] if with_icons \
        else [("folder", 0), ("x.txt", 0)]
    for i, (nm, img) in enumerate(items):
        nr = ctypes.c_wchar_p(nm)
        it = LVITEMW()
        it.mask = LVIF_TEXT | (LVIF_IMAGE if with_icons else 0)
        it.iItem = i
        it.iSubItem = 0
        it.pszText = ctypes.cast(nr, w.LPWSTR)
        it.iImage = img
        send_message(lv, LVM_INSERTITEMW, 0, ctypes.byref(it))
    return lv


def main() -> int:
    assert init_common_controls(), "InitCommonControlsEx failed"
    hinst = kernel32.GetModuleHandleW(None)

    wc = WNDCLASSW()
    wc.hInstance = hinst
    wc.hbrBackground = g.CreateSolidBrush(0x00F0F0F0)
    wc.lpszClassName = "IconABProbe"
    u.RegisterClassW(ctypes.byref(wc))

    main_wnd = u.CreateWindowExW(
        0, "IconABProbe", "图标 A/B 对比（上：挂 ImageList，下：不挂）",
        0x00CF0000 | WS_VISIBLE, 200, 120, 760, 420,
        None, None, hinst, None)
    if not main_wnd:
        print("窗口创建失败")
        return 1

    build(main_wnd, 10, True, hinst)
    build(main_wnd, 210, False, hinst)
    u.ShowWindow(main_wnd, 5)
    u.UpdateWindow(main_wnd)
    time.sleep(1.5)

    out = REPO / ".probe" / "ab-icons.png"
    ok = grab(main_wnd, out)
    print(f"抓取{'成功' if ok else '失败'}: {out}")
    u.DestroyWindow(main_wnd)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

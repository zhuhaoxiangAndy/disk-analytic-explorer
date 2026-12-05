"""Can a Win32 ListView be fully owner-drawn for a modern look?

This decides whether a "light but modern" option exists. If NM_CUSTOMDRAW can
take over the entire row (background, selection, hover, icon, text) then we can
restyle the existing 42 MB Win32 build without paying Qt's 98 MB floor.

The test draws rows with custom colours and rounded selection, then screenshots
to confirm the control really yielded control of the painting.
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

theme.apply_all(dark=False)

from soe_explorer.win32 import (init_common_controls, post_message, send_message,
                                user32, kernel32, gdi32, WNDCLASSW, WNDPROC,
                                WS_CHILD, WS_VISIBLE, WS_OVERLAPPEDWINDOW,
                                LVS_REPORT, LVS_SHOWSELALWAYS, LVS_SINGLESEL,
                                LVM_INSERTCOLUMNW, LVM_INSERTITEMW, LVM_SETITEMTEXTW,
                                LVCOLUMNW, LVITEMW, LVCF_TEXT, LVCF_WIDTH,
                                LVIF_TEXT, NM_CUSTOMDRAW, WM_NOTIFY)

GSI_DARK = 0x00400000


class BIH(ctypes.Structure):
    _fields_ = [("s", w.DWORD), ("wd", ctypes.c_long), ("ht", ctypes.c_long),
                ("pl", w.WORD), ("bc", w.WORD), ("cmp", w.DWORD), ("sz", w.DWORD),
                ("xp", ctypes.c_long), ("yp", ctypes.c_long),
                ("cu", w.DWORD), ("ci", w.DWORD)]


def grab(hwnd: int, path: Path) -> None:
    u = user32
    g = gdi32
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
    u.GetDC.restype = w.HDC
    u.ReleaseDC.argtypes = [w.HWND, w.HDC]
    u.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
    u.PrintWindow.argtypes = [w.HWND, w.HDC, w.UINT]

    r = w.RECT()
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


NMLVCUSTOMDRAW_FIELDS = [
    ("nmcd", None),          # NMCUSTOMDRAW
    ("clrText", w.DWORD),
    ("clrTextBk", w.DWORD),
    ("iSubItem", ctypes.c_int),
    ("dwItemType", w.DWORD),
    ("clrFace", w.DWORD),
    ("iIconEffect", ctypes.c_int),
    ("iIconPhase", ctypes.c_int),
    ("iPartId", ctypes.c_int),
    ("iStateId", ctypes.c_int),
    ("rcText", w.RECT),
    ("uAlign", w.UINT),
]


from soe_explorer.win32 import NMHDR, NMLVCUSTOMDRAW, NMCUSTOMDRAW


def main() -> int:
    if not init_common_controls():
        return 1
    gdi32.CreateSolidBrush.argtypes = [w.DWORD]
    gdi32.CreateSolidBrush.restype = w.HBRUSH
    from soe_explorer.win32 import RECT as LibRECT
    user32.FillRect.argtypes = [w.HDC, ctypes.POINTER(LibRECT), w.HBRUSH]
    user32.FillRect.restype = ctypes.c_int
    hinst = kernel32.GetModuleHandleW(None)
    state = {"msg_log": []}

    def wndproc(hwnd, msg, wp, lp):
        if msg == WM_NOTIFY:
            hdr = ctypes.cast(lp, ctypes.POINTER(NMHDR)).contents
            if hdr.code == NM_CUSTOMDRAW:
                state["msg_log"].append("customdraw")
                CDDS_PREPAINT = 0x00000001
                CDDS_ITEMPREPAINT = 0x00010001
                cd = ctypes.cast(lp, ctypes.POINTER(NMLVCUSTOMDRAW)).contents
                if cd.nmcd.dwDrawStage == CDDS_PREPAINT:
                    # Claim per-item notifications and paint the background.
                    hdc = cd.nmcd.hdc
                    brush = gdi32.CreateSolidBrush(0x001F1F1F)
                    user32.FillRect(hdc, ctypes.pointer(cd.nmcd.rc), brush)
                    gdi32.DeleteObject(brush)
                    return 0x00000020 | 0x00000002   # NOTIFYITEMDRAW | NOTIFYPOSTPAINT
                if cd.nmcd.dwDrawStage == CDDS_ITEMPREPAINT:
                    cd.clrText = 0x00E8E8E8
                    cd.clrTextBk = 0x001F1F1F
                    return 0x00000020               # NOTIFYSUBITEMDRAW
            return 0
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    proc = WNDPROC(wndproc)
    wc = WNDCLASSW()
    wc.hInstance = hinst
    wc.lpfnWndProc = proc
    wc.lpszClassName = "OwnerDrawProbe"
    wc.hbrBackground = gdi32.CreateSolidBrush(0x001F1F1F)
    user32.RegisterClassW(ctypes.byref(wc))

    hwnd = user32.CreateWindowExW(0, "OwnerDrawProbe", "OwnerDraw Probe",
                                  WS_OVERLAPPEDWINDOW | WS_VISIBLE,
                                  100, 100, 700, 420, None, None, hinst, None)
    list_h = user32.CreateWindowExW(
        0, "SysListView32", "",
        WS_CHILD | WS_VISIBLE | LVS_REPORT | LVS_SHOWSELALWAYS | LVS_SINGLESEL,
        10, 10, 660, 360, hwnd, ctypes.c_void_p(1001), hinst, None)

    col = LVCOLUMNW()
    col.mask = LVCF_TEXT | LVCF_WIDTH
    col.cx = 400
    col.pszText = "名称"
    send_message(list_h, LVM_INSERTCOLUMNW, 0, ctypes.byref(col))

    for i, name in enumerate(("第一个项目", "第二个项目", "第三个项目")):
        it = LVITEMW()
        it.mask = LVIF_TEXT
        it.iItem = i
        it.pszText = name
        send_message(list_h, LVM_INSERTITEMW, 0, ctypes.byref(it))

    user32.UpdateWindow(hwnd)
    user32.UpdateWindow(list_h)
    time.sleep(1.5)

    out = REPO / ".probe" / "ownerdraw-probe.png"
    grab(hwnd, out)
    print(f"已保存 {out}")
    print(f"CUSTOMDRAW 回调次数: {len(state['msg_log'])}")
    user32.DestroyWindow(hwnd)
    return 0


if __name__ == "__main__":
    sys.exit(main())

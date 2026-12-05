"""Capture the treemap view with the window forced on top.

Uses screen BitBlt because PrintWindow does not draw owner-drawn child content
reliably, and it definitely does not draw ListView icons.

Run: python scripts/probes/capture_treemap.py [out.png] [path]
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

u = ctypes.WinDLL("user32", use_last_error=True)
g = ctypes.WinDLL("gdi32", use_last_error=True)

HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_SHOWWINDOW = 0x0040
SRCCOPY = 0x00CC0020


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class BIH(ctypes.Structure):
    _fields_ = [
        ("s", w.DWORD), ("wd", ctypes.c_long), ("ht", ctypes.c_long),
        ("pl", w.WORD), ("bc", w.WORD), ("cmp", w.DWORD), ("sz", w.DWORD),
        ("xp", ctypes.c_long), ("yp", ctypes.c_long),
        ("cu", w.DWORD), ("ci", w.DWORD),
    ]


u.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(RECT)]
u.GetDC.restype = w.HDC
u.ReleaseDC.argtypes = [w.HWND, w.HDC]
u.SetWindowPos.argtypes = [w.HWND, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                           ctypes.c_int, ctypes.c_int, w.UINT]
u.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
u.BringWindowToTop.argtypes = [w.HWND]
u.SetForegroundWindow.argtypes = [w.HWND]
u.UpdateWindow.argtypes = [w.HWND]

g.CreateCompatibleDC.argtypes = [w.HDC]
g.CreateCompatibleDC.restype = w.HDC
g.CreateCompatibleBitmap.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int]
g.CreateCompatibleBitmap.restype = w.HBITMAP
g.SelectObject.argtypes = [w.HDC, w.HANDLE]
g.SelectObject.restype = w.HANDLE
g.BitBlt.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                     w.HDC, ctypes.c_int, ctypes.c_int, w.DWORD]
g.GetDIBits.argtypes = [w.HDC, w.HBITMAP, w.UINT, w.UINT,
                        ctypes.c_void_p, ctypes.c_void_p, w.UINT]
g.GetDIBits.restype = ctypes.c_int
g.DeleteObject.argtypes = [w.HANDLE]
g.DeleteDC.argtypes = [w.HDC]


def grab(hwnd: int, path: Path) -> bool:
    r = RECT()
    u.GetWindowRect(hwnd, ctypes.byref(r))
    W, H = r.right - r.left, r.bottom - r.top
    if W <= 0 or H <= 0:
        return False
    hs = u.GetDC(None)
    hm = g.CreateCompatibleDC(hs)
    hb = g.CreateCompatibleBitmap(hs, W, H)
    g.SelectObject(hm, hb)
    ok = g.BitBlt(hm, 0, 0, W, H, hs, r.left, r.top, SRCCOPY)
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
    if not ok or not got:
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
    print(f"已保存 {path} ({W}x{H})")
    return True


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out = Path(args[0]) if args else (REPO / ".probe" / "treemap.png")
    target = args[1] if len(args) > 1 else str(REPO)
    out.parent.mkdir(parents=True, exist_ok=True)

    theme.apply_all(dark="--dark" in sys.argv)

    from soe_explorer.win32 import init_common_controls, post_message
    init_common_controls()

    from soe_explorer.app import Controller
    from soe_explorer.ui import ExplorerWindow

    ctl = Controller(db_path=str(REPO / ".probe" / "gui.db"))
    ctl.init_db()
    win = ExplorerWindow(controller=ctl, start_path=target)
    ctl.window = win
    if not win.create():
        return 1

    u.ShowWindow(win.hwnd, 5)
    u.SetWindowPos(win.hwnd, ctypes.c_void_p(HWND_TOPMOST), 0, 0, 0, 0,
                   SWP_NOSIZE | SWP_NOMOVE | SWP_SHOWWINDOW)
    user32 = u
    u.BringWindowToTop(win.hwnd)
    u.SetForegroundWindow(win.hwnd)
    u.UpdateWindow(win.hwnd)

    def worker() -> None:
        time.sleep(1.5)
        win.toggle_view()
        # Give the child window a real chance to paint: RedrawWindow +
        # UpdateWindow forces a synchronous paint before the screen grab.
        try:
            RDW_INVALIDATE = 0x0001
            RDW_ALLCHILDREN = 0x0080
            RDW_UPDATENOW = 0x0100
            user32.RedrawWindow(win.hwnd, None, None,
                                RDW_INVALIDATE | RDW_ALLCHILDREN | RDW_UPDATENOW)
            user32.UpdateWindow(win.hwnd)
        except Exception as exc:
            print("强制重绘失败:", exc)
        time.sleep(2.0)
        grab(win.hwnd, out)
        post_message(win.hwnd, 0x0010, 0, 0)

    threading.Thread(target=worker, daemon=True).start()
    win.run()
    ctl.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

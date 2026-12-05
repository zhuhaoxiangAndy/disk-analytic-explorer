"""Capture the app window from the real screen with the window forced on top.

Why not PrintWindow: a ListView's WM_PRINT implementation does not draw item
icons, so PrintWindow captures show an icon-less list even when the icons are
present on screen. To judge what the user actually sees, the window is made
topmost and captured with BitBlt from the screen DC.

Run: python scripts/probes/screen_capture.py [out.png] [--dark]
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
u.SetWindowPos.argtypes = [w.HWND, w.HWND, ctypes.c_int, ctypes.c_int,
                           ctypes.c_int, ctypes.c_int, w.UINT]
u.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
u.SetForegroundWindow.argtypes = [w.HWND]
u.BringWindowToTop.argtypes = [w.HWND]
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

SRCCOPY = 0x00CC0020


def grab(hwnd: int, path: Path) -> bool:
    r = RECT()
    u.GetWindowRect(hwnd, ctypes.byref(r))
    W, H = r.right - r.left, r.bottom - r.top
    if W <= 0 or H <= 0:
        print("窗口尺寸无效", file=sys.stderr)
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
        print("BitBlt/GetDIBits 失败", file=sys.stderr)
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
    print(f"已保存 {path} ({W}x{H}, {len(png)} 字节)")
    return True


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dark = "--dark" in sys.argv
    out = Path(args[0]) if args else (REPO / ".probe" / "screen.png")
    out.parent.mkdir(parents=True, exist_ok=True)

    report = theme.apply_all(dark=dark)
    print("主题:", report)

    from soe_explorer.win32 import init_common_controls, post_message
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

    # Force the window to the front so the screen capture is unobstructed.
    u.ShowWindow(win.hwnd, 5)
    u.SetWindowPos(win.hwnd, ctypes.c_void_p(HWND_TOPMOST), 0, 0, 0, 0,
                   SWP_NOSIZE | SWP_NOMOVE | SWP_SHOWWINDOW)
    u.BringWindowToTop(win.hwnd)
    u.SetForegroundWindow(win.hwnd)
    u.UpdateWindow(win.hwnd)

    def worker() -> None:
        # Optional view-mode cycling before capture, e.g. --view 3
        for a in sys.argv[1:]:
            if a.startswith("--view="):
                try:
                    times = int(a.split("=", 1)[1])
                    for _ in range(times):
                        win.cycle_view_mode()
                        time.sleep(0.4)
                except Exception as exc:
                    print("切换视图失败:", exc)
        time.sleep(2.0)
        grab(win.hwnd, out)
        post_message(win.hwnd, 0x0010, 0, 0)     # WM_CLOSE

    threading.Thread(target=worker, daemon=True).start()
    win.run()
    ctl.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

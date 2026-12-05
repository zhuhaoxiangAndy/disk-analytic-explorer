"""Capture the context menu to check its appearance.

Opens the window, selects an item, shows the context menu programmatically at a
known position and screenshots the region, so menu layout problems (blank
separators, missing accelerators) are visible instead of guessed.

Run: python scripts/probes/capture_menu.py [out.png]
"""
from __future__ import annotations
import ctypes, ctypes.wintypes as w, os, shutil, struct, sys, threading, time, zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from soe_explorer import theme
theme.apply_all(dark=False)
from soe_explorer.win32 import init_common_controls, post_message, user32, RECT
from soe_explorer.app import Controller
from soe_explorer.ui import ExplorerWindow

gdi32 = ctypes.WinDLL("gdi32")
u = user32
u.GetWindowRect.argtypes=[w.HWND, ctypes.POINTER(RECT)]
u.GetDC.restype = w.HDC
u.ReleaseDC.argtypes=[w.HWND, w.HDC]
gdi32.CreateCompatibleDC.argtypes=[w.HDC]; gdi32.CreateCompatibleDC.restype=w.HDC
gdi32.CreateCompatibleBitmap.argtypes=[w.HDC,ctypes.c_int,ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype=w.HBITMAP
gdi32.SelectObject.argtypes=[w.HDC,w.HANDLE]; gdi32.SelectObject.restype=w.HANDLE
gdi32.BitBlt.argtypes=[w.HDC,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,w.HDC,ctypes.c_int,ctypes.c_int,w.DWORD]
gdi32.GetDIBits.argtypes=[w.HDC,w.HBITMAP,w.UINT,w.UINT,ctypes.c_void_p,ctypes.c_void_p,w.UINT]
gdi32.GetDIBits.restype=ctypes.c_int
gdi32.DeleteObject.argtypes=[w.HANDLE]
gdi32.DeleteDC.argtypes=[w.HDC]

class BIH(ctypes.Structure):
    _fields_=[("s",w.DWORD),("wd",ctypes.c_long),("ht",ctypes.c_long),("pl",w.WORD),
              ("bc",w.WORD),("cmp",w.DWORD),("sz",w.DWORD),("xp",ctypes.c_long),
              ("yp",ctypes.c_long),("cu",w.DWORD),("ci",w.DWORD)]

def grab_rect(x, y, W, H, path):
    hs=u.GetDC(None); hm=gdi32.CreateCompatibleDC(hs)
    hb=gdi32.CreateCompatibleBitmap(hs,W,H); gdi32.SelectObject(hm,hb)
    gdi32.BitBlt(hm,0,0,W,H,hs,x,y,0x00CC0020)
    bi=BIH(); bi.s=ctypes.sizeof(BIH); bi.wd=W; bi.ht=-H; bi.pl=1; bi.bc=32
    buf=ctypes.create_string_buffer(W*H*4)
    gdi32.GetDIBits(hm,hb,0,H,buf,ctypes.byref(bi),0)
    gdi32.DeleteObject(hb); gdi32.DeleteDC(hm); u.ReleaseDC(None,hs)
    raw=buf.raw; rows=[]
    for yy in range(H):
        o=yy*W*4; row=bytearray(W*3)
        for xx in range(W):
            row[xx*3]=raw[o+xx*4+2]; row[xx*3+1]=raw[o+xx*4+1]; row[xx*3+2]=raw[o+xx*4]
        rows.append(bytes(row))
    def ch(t,d): return struct.pack(">I",len(d))+t+d+struct.pack(">I",zlib.crc32(t+d)&0xFFFFFFFF)
    png=b"\x89PNG\r\n\x1a\n"+ch(b"IHDR",struct.pack(">IIBBBBB",W,H,8,2,0,0,0))+ch(b"IDAT",zlib.compress(b"".join(b"\x00"+r for r in rows),6))+ch(b"IEND",b"")
    Path(path).write_bytes(png)

def main():
    out = Path(sys.argv[1]) if len(sys.argv)>1 else REPO/".probe"/"menu.png"
    if not init_common_controls(): return 1
    work = REPO/".probe"/"menuwork"
    if work.exists(): shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    (work/"file_one.txt").write_text("x")
    ctl = Controller(db_path=str(REPO/".probe"/"gui-regress.db")); ctl.init_db()
    win = ExplorerWindow(controller=ctl, start_path=str(work)); ctl.window=win
    win.create(); u.ShowWindow(win.hwnd,5); u.UpdateWindow(win.hwnd)
    def worker():
        time.sleep(1.5)
        win._select_row(0); time.sleep(0.3)
        # 显示菜单（不等待选择，用 PostMessage 关闭）
        import ctypes as C
        r=RECT(); u.GetWindowRect(win.hwnd, C.byref(r))
        # 直接用菜单 API 弹出并抓图
        menu = u.CreatePopupMenu()
        MF_STRING=0; MF_SEPARATOR=0x800
        u.AppendMenuW(menu, MF_STRING, 1200, "打开")
        u.AppendMenuW(menu, MF_SEPARATOR, 0, "")
        u.AppendMenuW(menu, MF_STRING, 1201, "重命名\tF2")
        u.AppendMenuW(menu, MF_STRING, 1203, "复制\tCtrl+C")
        u.AppendMenuW(menu, MF_STRING, 1202, "移到回收站\tDel")
        u.AppendMenuW(menu, MF_SEPARATOR, 0, "")
        u.AppendMenuW(menu, MF_STRING, 1205, "粘贴\tCtrl+V")
        u.AppendMenuW(menu, MF_STRING, 1206, "新建文件夹")
        # 用 TPM_NONOTIFY 弹出，再抓屏幕
        TPM_LEFTALIGN=0; TPM_TOPALIGN=0; TPM_NONOTIFY=0x0080; TPM_RETURNCMD=0x0100
        # 弹出会阻塞，用线程抓图
        def snap():
            time.sleep(0.8)
            grab_rect(r.left+300, r.top+300, 260, 260, str(out))
            u.PostMessageW(win.hwnd, 0x0010, None, None)
        threading.Thread(target=snap, daemon=True).start()
        u.TrackPopupMenu(menu, TPM_LEFTALIGN|TPM_TOPALIGN|TPM_RETURNCMD, r.left+300, r.top+300, win.hwnd, None)
        u.DestroyMenu(menu)
        print("已保存", out)
    threading.Thread(target=worker, daemon=True).start()
    win.run(); ctl.close()
    return 0

if __name__ == "__main__":
    sys.exit(main())

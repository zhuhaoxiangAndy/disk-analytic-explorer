"""Screenshot the Qt interface (PrintWindow, so occlusion does not matter)."""
import ctypes, ctypes.wintypes as w, struct, sys, zlib
from pathlib import Path
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer
from soe_explorer.app import Controller
from soe_explorer.qt_app import ExplorerWindow

class BIH(ctypes.Structure):
    _fields_=[("s",w.DWORD),("wd",ctypes.c_long),("ht",ctypes.c_long),("pl",w.WORD),
              ("bc",w.WORD),("cmp",w.DWORD),("sz",w.DWORD),("xp",ctypes.c_long),
              ("yp",ctypes.c_long),("cu",w.DWORD),("ci",w.DWORD)]

def grab(hwnd, path):
    u=ctypes.WinDLL("user32"); g=ctypes.WinDLL("gdi32")
    u.GetWindowRect.argtypes=[w.HWND, ctypes.POINTER(w.RECT)]
    u.GetDC.restype=w.HDC; u.ReleaseDC.argtypes=[w.HWND,w.HDC]
    u.PrintWindow.argtypes=[w.HWND,w.HDC,w.UINT]; u.PrintWindow.restype=w.BOOL
    g.CreateCompatibleDC.argtypes=[w.HDC]; g.CreateCompatibleDC.restype=w.HDC
    g.CreateCompatibleBitmap.argtypes=[w.HDC,ctypes.c_int,ctypes.c_int]; g.CreateCompatibleBitmap.restype=w.HBITMAP
    g.SelectObject.argtypes=[w.HDC,w.HANDLE]; g.SelectObject.restype=w.HANDLE
    g.GetDIBits.argtypes=[w.HDC,w.HBITMAP,w.UINT,w.UINT,ctypes.c_void_p,ctypes.c_void_p,w.UINT]
    g.GetDIBits.restype=ctypes.c_int
    g.DeleteObject.argtypes=[w.HANDLE]; g.DeleteDC.argtypes=[w.HDC]
    r=w.RECT(); u.GetWindowRect(hwnd, ctypes.byref(r))
    W,H=r.right-r.left, r.bottom-r.top
    hs=u.GetDC(None); hm=g.CreateCompatibleDC(hs); hb=g.CreateCompatibleBitmap(hs,W,H)
    g.SelectObject(hm,hb); u.PrintWindow(hwnd, hm, 2)
    bi=BIH(); bi.s=ctypes.sizeof(BIH); bi.wd=W; bi.ht=-H; bi.pl=1; bi.bc=32
    buf=ctypes.create_string_buffer(W*H*4)
    g.GetDIBits(hm,hb,0,H,buf,ctypes.byref(bi),0)
    g.DeleteObject(hb); g.DeleteDC(hm); u.ReleaseDC(None,hs)
    raw=buf.raw; rows=[]
    for y in range(H):
        o=y*W*4; row=bytearray(W*3)
        for x in range(W):
            row[x*3]=raw[o+x*4+2]; row[x*3+1]=raw[o+x*4+1]; row[x*3+2]=raw[o+x*4]
        rows.append(bytes(row))
    def ch(t,d): return struct.pack(">I",len(d))+t+d+struct.pack(">I",zlib.crc32(t+d)&0xFFFFFFFF)
    ihdr=struct.pack(">IIBBBBB",W,H,8,2,0,0,0)
    sig=bytes([0x89,0x50,0x4E,0x47,0x0D,0x0A,0x1A,0x0A])
    Path(path).write_bytes(sig+ch(b"IHDR",ihdr)+ch(b"IDAT",zlib.compress(b"".join(b"\x00"+x2 for x2 in rows),6))+ch(b"IEND",b""))

app = QApplication(sys.argv[:1]); app.setStyle("Fusion")
ctl = Controller(db_path=str(REPO/".probe"/"gui-regress.db")); ctl.init_db()
win = ExplorerWindow(ctl, str(REPO)); win.show()
out = REPO/".probe"/"qt-ui.png"
def snap():
    if "--tabs" in sys.argv:
        win.new_tab(str(REPO / ".probe"))
        win.new_tab(str(REPO / "scripts"))
        win.tabbar.setCurrentIndex(0)
        from PySide6.QtCore import QCoreApplication
        QCoreApplication.processEvents()
        QTimer.singleShot(700, lambda: (grab(int(win.winId()), out),
                                        print(f"已保存 {out}"), app.quit()))
        return
    if "--preview" in sys.argv:
        win.toggle_preview()
        for r, ei in getattr(win, "_data_rows", {}).items():
            if win._entries[ei]["name"] == "README.md":
                win.table.selectRow(r)
                break
        from PySide6.QtCore import QCoreApplication
        QCoreApplication.processEvents()
        QTimer.singleShot(700, lambda: (grab(int(win.winId()), out),
                                        print(f"已保存 {out}"), app.quit()))
        return
    if "--checks" in sys.argv:
        win.toggle_checkboxes()
        win.check_all()
        from PySide6.QtCore import QCoreApplication
        QCoreApplication.processEvents()
        QTimer.singleShot(600, lambda: (grab(int(win.winId()), out),
                                        print(f"已保存 {out}"), app.quit()))
        return
    # Optional args: --treemap to show the treemap panel before capturing.
    if "--treemap" in sys.argv:
        win.toggle_treemap()
        from PySide6.QtCore import QCoreApplication
        QCoreApplication.processEvents()
        QTimer.singleShot(600, lambda: (grab(int(win.winId()), out),
                                        print(f"已保存 {out}"), app.quit()))
        return
    grab(int(win.winId()), out)
    print(f"已保存 {out}")
    app.quit()
QTimer.singleShot(1500, snap)
app.exec(); ctl.close()

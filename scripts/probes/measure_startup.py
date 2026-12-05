"""测量双击文件夹到窗口可用的真实耗时。"""
import ctypes, ctypes.wintypes as w, subprocess, sys, time

u = ctypes.WinDLL("user32")
sh = ctypes.WinDLL("shell32")
u.IsWindowVisible.argtypes=[w.HWND]; u.IsWindowVisible.restype=w.BOOL
u.GetWindowTextW.argtypes=[w.HWND,w.LPWSTR,ctypes.c_int]
sh.ShellExecuteW.argtypes=[w.HWND,w.LPCWSTR,w.LPCWSTR,w.LPCWSTR,w.LPCWSTR,ctypes.c_int]
sh.ShellExecuteW.restype=ctypes.c_void_p
P=ctypes.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
_CB=[None]

def app_windows():
    r={}
    def cb(h,_):
        if u.IsWindowVisible(h):
            b=ctypes.create_unicode_buffer(300); u.GetWindowTextW(h,b,300)
            if b.value.strip().endswith('SOE Explorer'): r[int(h)]=b.value
        return True
    _CB[0]=P(cb); u.EnumWindows(_CB[0],0); return r

target = r'D:\Downloads\SOE888\explorer\soe_explorer'
before = set(app_windows())
print(f"启动前窗口: {len(before)}")
t0 = time.perf_counter()
sh.ShellExecuteW(None,'open',target,None,None,1)
appeared=None
for _ in range(200):
    time.sleep(0.05)
    now = set(app_windows())-before
    if now:
        appeared = now; break
el = (time.perf_counter()-t0)*1000
if appeared:
    for h in appeared:
        print(f"  {el:.0f} ms 后窗口出现: {app_windows()[list(appeared)[0]]!r}")
    # 关闭
    for h in appeared:
        u.PostMessageW(h, 0x0010, None, None)
else:
    print("  5 秒内未出现")

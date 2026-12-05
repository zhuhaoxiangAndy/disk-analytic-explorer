"""Profile each phase of a real GUI cold start.

Launches the app the way the shell does and timestamps: process spawn -> module
import -> window created -> window visible. Prints each phase so the slowest one
is obvious instead of guessed.
"""
from __future__ import annotations
import ctypes, ctypes.wintypes as w, os, subprocess, sys, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
u = ctypes.WinDLL("user32", use_last_error=True)
u.IsWindowVisible.argtypes = [w.HWND]; u.IsWindowVisible.restype = w.BOOL
u.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
P = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
_CB = [None]

def app_windows() -> set:
    out = set()
    def cb(h, _):
        if u.IsWindowVisible(h):
            b = ctypes.create_unicode_buffer(300)
            u.GetWindowTextW(h, b, 300)
            if b.value.strip().endswith("SOE Explorer"):
                out.add(int(h))
        return True
    _CB[0] = P(cb)
    u.EnumWindows(_CB[0], 0)
    return out

def run_once(label: str, argv: list[str], cwd: str) -> float:
    before = app_windows()
    t0 = time.perf_counter()
    subprocess.Popen(argv, cwd=cwd, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, creationflags=0x00000008)
    appear = None
    for _ in range(400):
        time.sleep(0.02)
        if app_windows() - before:
            appear = (time.perf_counter() - t0) * 1000
            break
    if appear is None:
        print(f"  {label:34s} 未出现窗口")
        return -1.0
    print(f"  {label:34s} {appear:7.0f} ms")
    for h in app_windows() - before:
        u.PostMessageW(h, 0x0010, None, None)
    time.sleep(1.0)
    return appear

def main() -> int:
    print("=== 冷启动各路径对比 ===")
    py = sys.executable
    # 1) 直接 python -m（跳过 .cmd 与 cmd.exe）
    run_once("python -m soe_explorer", [py, "-m", "soe_explorer"], str(REPO))
    # 2) 经过 .cmd（当前双击路径）
    run_once("soe-explorer.cmd（完整路径）",
             ["cmd", "/c", "soe-explorer.cmd"], str(REPO))
    # 3) 直接 python -m，用 pythonw
    pyw = py.replace("python.exe", "pythonw.exe")
    if os.path.exists(pyw):
        run_once("pythonw -m soe_explorer", [pyw, "-m", "soe_explorer"], str(REPO))
    return 0

if __name__ == "__main__":
    sys.exit(main())

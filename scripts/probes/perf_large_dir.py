"""Measure list population time on a real large directory."""
import sys, time, ctypes
from pathlib import Path
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from soe_explorer import theme
theme.apply_all(dark=False)
from soe_explorer.win32 import init_common_controls, post_message, user32
from soe_explorer.app import Controller
from soe_explorer.ui import ExplorerWindow

init_common_controls()
big = r"D:\Program_Files\miniforge3\Lib\site-packages"
ctl = Controller(db_path=str(REPO / ".probe" / "gui-regress.db"))
ctl.init_db()
win = ExplorerWindow(controller=ctl, start_path=big)
ctl.window = win
win.create()
user32.ShowWindow(win.hwnd, 5)

n = len(win._entries)
t = time.perf_counter()
win.load_directory(big)
el = (time.perf_counter() - t) * 1000
cnt = int(user32.SendMessageW(win.hwnd_list, 0x1004, None, None) or 0)
print(f"  目录: {big}")
print(f"  条目: {n}")
print(f"  完整加载一次（scandir + 索引查询 + 填充列表）: {el:.0f} ms")
print(f"  ListView 实际条目数: {cnt}")
print(f"  每项平均: {el/max(n,1):.2f} ms")
if win._watcher: win._watcher.stop()
user32.PostMessageW(win.hwnd, 0x0010, None, None)

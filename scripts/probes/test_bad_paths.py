"""Handling of paths that do not resolve.

Daily use hits these constantly: a network drive that is offline, a USB stick
that was unplugged, a typo in the address bar. The app must report the problem
and stay usable instead of crashing, hanging, or showing stale rows.

Run: python scripts/probes/test_bad_paths.py
"""
from __future__ import annotations
import ctypes, os, sys, threading, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from soe_explorer import theme
theme.apply_all(dark=False)
from soe_explorer.win32 import init_common_controls, post_message, user32
from soe_explorer.app import Controller
from soe_explorer.ui import ExplorerWindow

LVM_GETITEMCOUNT = 0x1004
results = []
def check(n, c, e=""):
    results.append(bool(c))
    print(f"  {'PASS' if c else 'FAIL'}  {n}" + (f"  {e}" if e else ""))

BAD = [
    r"Z:\nonexistent",                 # 不存在的盘符
    r"\server-that-does-not-exist\share",  # 不存在的 UNC
    r"D:\no_such_folder_xyz",          # 不存在的目录
    "",                                 # 空路径
]


def main() -> int:
    if not init_common_controls():
        return 1
    ctl = Controller(db_path=str(REPO / ".probe" / "gui-regress.db"))
    ctl.init_db()
    start = str(REPO)
    win = ExplorerWindow(controller=ctl, start_path=start)
    ctl.window = win
    if not win.create():
        return 1
    user32.ShowWindow(win.hwnd, 5)
    user32.UpdateWindow(win.hwnd)

    def count() -> int:
        return int(user32.SendMessageW(win.hwnd_list, LVM_GETITEMCOUNT,
                                       None, None) or 0)

    def worker() -> None:
        try:
            time.sleep(1.5)
            base = count()
            print(f"=== 无效路径测试（起始 {base} 项）===")
            check("起始目录有内容", base > 0, f"{base} 项")

            for bad in BAD:
                label = bad or "(空路径)"
                t0 = time.perf_counter()
                win.navigate_to(bad)
                el = time.perf_counter() - t0
                check(f"{label}: 5 秒内返回", el < 5.0, f"{el:.2f}s")
                check(f"{label}: 窗口仍存活", bool(user32.IsWindow(win.hwnd)))
                # Navigating to a bad path must not disturb the current view.
                check(f"{label}: 仍停留在原目录",
                      os.path.normcase(win.current_path) == os.path.normcase(start),
                      win.current_path)
                check(f"{label}: 列表内容未破坏", count() == base, f"{count()} 项")

            check("最终仍可正常导航",
                  (win.navigate_to(str(REPO)), win.current_path == start)[1])
        except Exception:
            import traceback
            traceback.print_exc()
            results.append(False)
        finally:
            if win._watcher:
                win._watcher.stop()
            post_message(win.hwnd, 0x0010, 0, 0)

    threading.Thread(target=worker, daemon=True).start()
    win.run()
    ctl.close()

    passed = sum(results)
    total = len(results)
    print(f"\n=== {passed}/{total} 通过 ===")
    return 0 if passed == total and total else 1


if __name__ == "__main__":
    sys.exit(main())

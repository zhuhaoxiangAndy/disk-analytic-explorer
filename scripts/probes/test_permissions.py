"""Browse directories the user cannot read.

Access-denied folders are common (e.g. System Volume Information)
and a file manager must handle them without crashing or lying about contents.

Two failure modes are checked:
  * stale rows: the previous folder's items must not stay on screen, otherwise
    it looks like the unreadable folder contains them
  * getting stuck: Go Back must still work from an unreadable folder

Run: python scripts/probes/test_permissions.py
"""
from __future__ import annotations
import ctypes, ctypes.wintypes as w, os, sys, threading, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from soe_explorer import theme
theme.apply_all(dark=False)
from soe_explorer.win32 import init_common_controls, post_message, user32, send_message
from soe_explorer.app import Controller
from soe_explorer.ui import ExplorerWindow

LVM_GETITEMCOUNT = 0x1004
DENIED = [r"C:\Windows\System32\config", r"C:\System Volume Information",
          r"C:\PerfLogs"]

results = []
def check(n, c, e=""):
    results.append(bool(c))
    print(f"  {'PASS' if c else 'FAIL'}  {n}" + (f"  {e}" if e else ""))


def unreadable() -> list[str]:
    out = []
    for p in DENIED:
        if not os.path.isdir(p):
            continue
        try:
            os.listdir(p)
        except PermissionError:
            out.append(p)
        except OSError:
            out.append(p)
    return out


def main() -> int:
    if not init_common_controls():
        return 1
    denied = unreadable()
    print(f"=== 无权限目录测试（找到 {len(denied)} 个）===")
    for d in denied:
        print(f"    {d}")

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
            check("起始目录有内容", base > 0, f"{base} 项")

            for d in denied:
                win.navigate_to(d)
                time.sleep(0.4)
                check(f"{os.path.basename(d)}: 不残留上一个目录的条目",
                      count() == 0, f"{count()} 项")
                check(f"{os.path.basename(d)}: 窗口仍存活",
                      bool(user32.IsWindow(win.hwnd)))

                win.go_back()
                time.sleep(0.4)
                check(f"{os.path.basename(d)}: 可以返回",
                      os.path.normcase(win.current_path) == os.path.normcase(start),
                      win.current_path)
                check(f"{os.path.basename(d)}: 返回后内容恢复",
                      count() == base, f"{count()} 项")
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

"""Run the functional checks with dark mode enabled.

Dark mode changes colours through NM_CUSTOMDRAW and WM_CTLCOLOR paths, so it can
break rendering or item text without breaking logic. This repeats the core checks
under --dark to prove the theme does not regress behaviour.

Run: python scripts/probes/test_dark_mode.py
"""
from __future__ import annotations
import ctypes, ctypes.wintypes as w, os, shutil, sys, threading, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from soe_explorer import theme
REPORT = theme.apply_all(dark=True)

from soe_explorer.win32 import (init_common_controls, post_message, user32,
                                send_message, NMLVCOLUMN, LVN_COLUMNCLICK)
from soe_explorer.app import Controller
from soe_explorer.ui import ExplorerWindow, COL_NAME, COL_SIZE

LVM_GETITEMCOUNT = 0x1004
RESULTS = []
def check(n, c, e=""):
    RESULTS.append(bool(c))
    print(f"  {'PASS' if c else 'FAIL'}  {n}" + (f"  {e}" if e else ""))

def main():
    if not init_common_controls(): return 1
    print(f"主题: {REPORT}")
    check("深色模式已启用", REPORT.get("dark") is True)
    check("视觉样式已启用", REPORT.get("visual_styles") is True)

    work = REPO/".probe"/"darkwork"
    if work.exists(): shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    (work/"a.txt").write_text("a", encoding="utf-8")
    (work/"b.txt").write_text("bb", encoding="utf-8")
    (work/"sub").mkdir()

    from soe_explorer.scanner import scan_dir_tree
    from soe_explorer.indexer import start_snapshot, upsert_entries, finish_snapshot
    ctl = Controller(db_path=str(REPO/".probe"/"darkidx.db")); ctl.init_db()
    res = scan_dir_tree(str(work))
    snap = start_snapshot(ctl.conn, str(work), "t")
    upsert_entries(ctl.conn, res, snap); finish_snapshot(ctl.conn, snap, res)

    win = ExplorerWindow(controller=ctl, start_path=str(work)); ctl.window = win
    if not win.create(): return 1
    user32.ShowWindow(win.hwnd, 5); user32.UpdateWindow(win.hwnd)

    def count():
        return int(user32.SendMessageW(win.hwnd_list, LVM_GETITEMCOUNT, None, None) or 0)

    def worker():
        try:
            time.sleep(1.5)
            print("=== 深色模式功能测试 ===")
            check("列表有 3 项", count() == 3, f"{count()} 项")
            check("窗口处于深色", win._dark is True)

            # 排序在深色下仍应工作
            info = NMLVCOLUMN()
            info.hdr.hwndFrom = win.hwnd_list
            info.hdr.code = LVN_COLUMNCLICK
            info.iSubItem = COL_NAME
            send_message(win.hwnd, 0x004E, 0, ctypes.byref(info))
            time.sleep(0.3)
            names = [e["name"] for e in win._entries]
            check("深色下排序可用", names == ["sub", "a.txt", "b.txt"], f"{names}")

            # 视图切换在深色下
            win.cycle_view_mode(); time.sleep(0.3)
            check("深色下可切换视图", win._view_mode != 0x0001, f"mode=0x{win._view_mode:X}")
            win.cycle_view_mode(); win.cycle_view_mode(); win.cycle_view_mode()
            time.sleep(0.3)
            check("回到详细信息视图", win._view_mode == 0x0001, f"mode=0x{win._view_mode:X}")

            # 悬停高亮在深色下不应崩溃
            win._hot_row = -1
            found = False
            for y in (20, 40, 60):
                win._update_hot_row(win.hwnd_list, (y << 16) | 100)
                if win._hot_row >= 0:
                    found = True; break
            check("深色下悬停可用", found, f"hot_row={win._hot_row}")
            check("窗口仍存活", bool(user32.IsWindow(win.hwnd)))
        except Exception:
            import traceback; traceback.print_exc(); RESULTS.append(False)
        finally:
            if win._watcher: win._watcher.stop()
            post_message(win.hwnd, 0x0010, 0, 0)

    threading.Thread(target=worker, daemon=True).start()
    win.run(); ctl.close()
    p, t = sum(RESULTS), len(RESULTS)
    print(f"\n=== {p}/{t} 通过 ===")
    return 0 if p == t and t else 1

if __name__ == "__main__":
    sys.exit(main())

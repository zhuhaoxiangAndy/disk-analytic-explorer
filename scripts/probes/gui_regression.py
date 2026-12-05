"""Full GUI regression: navigation, views, topmost, sizes.

Runs headfully but closes itself. Prints PASS/FAIL per check so the result is
verifiable from output alone rather than from a screenshot.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import os
import sys
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from soe_explorer import theme

theme.apply_all(dark=False)

from soe_explorer.win32 import (init_common_controls, post_message, user32,
                                LVITEMW, LVIF_IMAGE, NM_DBLCLK)
from soe_explorer.app import Controller
from soe_explorer.ui import ExplorerWindow

u = ctypes.WinDLL("user32", use_last_error=True)
u.IsWindowVisible.argtypes = [ctypes.c_void_p]
u.IsWindowVisible.restype = ctypes.c_int
u.GetWindowLongW.argtypes = [w.HWND, ctypes.c_int]
u.GetWindowLongW.restype = ctypes.c_long

LVM_GETITEMCOUNT = 0x1004
LVM_GETITEMW = 0x104B
LVM_SETITEMSTATE = 0x102B
LVIS_SELECTED = 0x0002
LVIS_FOCUSED = 0x0001
GW_EXSTYLE = -20
WS_EX_TOPMOST = 0x0008

results: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, extra: str = "") -> None:
    results.append((name, bool(cond), extra))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  {extra}" if extra else ""))


class SELSTATE(ctypes.Structure):
    _fields_ = [("mask", w.UINT), ("iItem", ctypes.c_int),
                ("iSubItem", ctypes.c_int), ("state", w.UINT),
                ("stateMask", w.UINT)]


class NMHDR2(ctypes.Structure):
    _fields_ = [("hwndFrom", w.HWND), ("idFrom", ctypes.c_size_t),
                ("code", ctypes.c_int)]


def select_row(win, index: int) -> None:
    st = SELSTATE()
    st.stateMask = LVIS_SELECTED | LVIS_FOCUSED
    st.state = LVIS_SELECTED | LVIS_FOCUSED
    u.SendMessageW.argtypes = [w.HWND, w.UINT, ctypes.c_void_p, ctypes.c_void_p]
    u.SendMessageW(win.hwnd_list, LVM_SETITEMSTATE, ctypes.c_void_p(index),
                   ctypes.byref(st))


def run_checks() -> None:
    db_path = REPO / ".probe" / "gui-regress.db"
    ctl = Controller(db_path=str(db_path))
    ctl.init_db()

    # Index the tree first: directory sizes come from the index, so without
    # this the "sizes filled" check would test nothing but an empty database.
    from soe_explorer.scanner import scan_dir_tree
    from soe_explorer.indexer import (upsert_entries, start_snapshot,
                                     finish_snapshot)
    print("=== 建立索引 ===")
    res = scan_dir_tree(str(REPO))
    snap = start_snapshot(ctl.conn, str(REPO), "test")
    upsert_entries(ctl.conn, res, snap)
    finish_snapshot(ctl.conn, snap, res)
    print(f"  已索引 {res.files} 文件 / {res.dirs} 目录")
    win = ExplorerWindow(controller=ctl, start_path=str(REPO))
    ctl.window = win
    if not win.create():
        print("窗口创建失败")
        results.append(("创建窗口", False, ""))
        return
    u.ShowWindow(win.hwnd, 5)
    u.UpdateWindow(win.hwnd)

    def worker() -> None:
        time.sleep(1.2)
        try:
            print("=== 界面回归 ===")
            check("窗口已创建", bool(win.hwnd), f"hwnd={win.hwnd}")
            check("列表有子控件", bool(win.hwnd_list))
            check("树有子控件", bool(win.hwnd_tree))
            check("状态栏有子控件", bool(win.hwnd_status))

            count = u.SendMessageW(win.hwnd_list, LVM_GETITEMCOUNT, None, None)
            check("列表有条目", count and count > 0, f"{count} 项")

            # 目录大小来自索引
            dirs = [e for e in win._entries if e["is_dir"]]
            sized = [e for e in dirs if e.get("size", 0) > 0]
            check("目录大小已从索引填充", len(sized) > 0,
                  f"{len(sized)}/{len(dirs)} 个目录有大小")

            # 双击导航
            if dirs:
                idx = win._entries.index(dirs[0])
                name = dirs[0]["name"]
                select_row(win, idx)
                sel = win.selected_entry()
                check("选中项可读取", sel is not None and sel["name"] == name)
                start = win.current_path
                hdr = NMHDR2()
                hdr.hwndFrom = win.hwnd_list
                hdr.idFrom = 1002
                hdr.code = NM_DBLCLK
                u.SendMessageW(win.hwnd, 0x004E, None, ctypes.byref(hdr))
                want = os.path.join(start, name)
                check("双击进入子目录",
                      os.path.normcase(win.current_path) == os.path.normcase(want),
                      f"-> {win.current_path}")

                # 返回
                win.go_back()
                check("返回上一级",
                      os.path.normcase(win.current_path) == os.path.normcase(start))
                win.go_up()
                check("上一层目录",
                      os.path.normcase(win.current_path) == os.path.normcase(os.path.dirname(start)))

            # 视图切换
            win.navigate_to(str(REPO))
            win.toggle_view()
            check("矩形图已激活", win._show_treemap)
            check("矩形图窗口可见",
                  bool(win.treemap and u.IsWindowVisible(win.treemap.hwnd)))
            check("列表已隐藏", not u.IsWindowVisible(win.hwnd_list))
            check("矩形图有条目", bool(win.treemap and len(win.treemap._items) > 0),
                  f"{len(win.treemap._items) if win.treemap else 0} 项")
            win.toggle_view()
            check("切回列表", not win._show_treemap
                  and bool(u.IsWindowVisible(win.hwnd_list)))

            # 置顶：先确保已知的初始状态，避免依赖前面用例遗留的状态
            if win._topmost:
                win.toggle_topmost()
            before = u.GetWindowLongW(win.hwnd, GW_EXSTYLE)
            if before & WS_EX_TOPMOST:
                # 系统层面的置顶标志仍存在时先清掉
                user32 = u
                u.SetWindowPos(win.hwnd, ctypes.c_void_p(-2), 0, 0, 0, 0,
                               0x0001 | 0x0002)
                before = u.GetWindowLongW(win.hwnd, GW_EXSTYLE)
            win.toggle_topmost()
            after = u.GetWindowLongW(win.hwnd, GW_EXSTYLE)
            check("置顶生效", bool(after & WS_EX_TOPMOST), f"before=0x{before & 0xFFFFFFFF:X} after=0x{after & 0xFFFFFFFF:X}")
            win.toggle_topmost()
            final = u.GetWindowLongW(win.hwnd, GW_EXSTYLE)
            check("取消置顶生效", not (final & WS_EX_TOPMOST))

        except Exception as exc:
            import traceback
            traceback.print_exc()
            results.append((f"异常: {exc}", False, ""))
        finally:
            post_message(win.hwnd, 0x0010, 0, 0)

    threading.Thread(target=worker, daemon=True).start()
    win.run()
    ctl.close()


def main() -> int:
    if not init_common_controls():
        print("InitCommonControlsEx 失败")
        return 1
    run_checks()
    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    print(f"\n=== 结果 {passed}/{total} 通过 ===")
    for name, ok, extra in results:
        if not ok:
            print(f"  未通过: {name} {extra}")
    return 0 if passed == total and total > 0 else 1


if __name__ == "__main__":
    sys.exit(main())

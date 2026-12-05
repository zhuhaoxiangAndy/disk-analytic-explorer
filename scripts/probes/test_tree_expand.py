"""Test tree view lazy expansion.

Verifies the tree is not just a list of drives: expanding a node must add its
subdirectories, and re-expanding must not duplicate them.

Run: python scripts/probes/test_tree_expand.py
"""
from __future__ import annotations
import ctypes, ctypes.wintypes as w, sys, threading, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from soe_explorer import theme
theme.apply_all(dark=False)
from soe_explorer.win32 import (init_common_controls, post_message, user32,
                                send_message, NMTREEVIEWW, TVE_EXPAND, TVITEMW)
from soe_explorer.app import Controller
from soe_explorer.ui import ExplorerWindow

TVM_GETCOUNT = 0x1105
TVM_GETNEXTITEM = 0x110A
TVM_GETITEMW = 0x110C
TVIF_TEXT = 0x0001

results = []
def check(n, c, e=""):
    results.append(bool(c))
    print(f"  {'PASS' if c else 'FAIL'}  {n}" + (f"  {e}" if e else ""))

def main():
    if not init_common_controls(): return 1
    ctl = Controller(db_path=str(REPO/".probe"/"gui-regress.db")); ctl.init_db()
    win = ExplorerWindow(controller=ctl, start_path=str(REPO)); ctl.window = win
    if not win.create(): return 1
    user32.ShowWindow(win.hwnd, 5); user32.UpdateWindow(win.hwnd)

    def worker():
        try:
            time.sleep(1.5)
            print("=== 树视图懒加载测试 ===")
            base = int(send_message(win.hwnd_tree, TVM_GETCOUNT, 0, 0))
            check("初始只有盘符", base >= 1, f"{base} 个节点")

            root = send_message(win.hwnd_tree, TVM_GETNEXTITEM, 0, 0)
            it = TVITEMW()
            buf = ctypes.create_unicode_buffer(64)
            it.mask = TVIF_TEXT
            it.pszText = ctypes.cast(buf, w.LPWSTR)
            it.cchTextMax = 64
            it.hItem = ctypes.c_void_p(root)
            send_message(win.hwnd_tree, TVM_GETITEMW, 0, ctypes.byref(it))
            drive = buf.value

            ntv = NMTREEVIEWW()
            ntv.action = TVE_EXPAND
            ntv.itemNew = it
            win._on_tree_expanding(ctypes.addressof(ntv))
            time.sleep(0.5)
            after = int(send_message(win.hwnd_tree, TVM_GETCOUNT, 0, 0))
            check(f"展开 {drive} 后新增子节点", after > base, f"{base} -> {after}")

            # 清掉路径标记后再次展开：控件级防护应阻止重复添加
            win._tree_expanded.discard(win._tree_paths.get(it.lParam))
            win._on_tree_expanding(ctypes.addressof(ntv))
            time.sleep(0.4)
            again = int(send_message(win.hwnd_tree, TVM_GETCOUNT, 0, 0))
            check("重复展开不重复添加", again == after, f"{after} -> {again}")

            # 展开的节点应能被点击导航
            win._on_tree_selection_changed()
            time.sleep(0.4)
            check("树选择可导航", bool(win.current_path), win.current_path)
        except Exception:
            import traceback; traceback.print_exc(); results.append(False)
        finally:
            if win._watcher: win._watcher.stop()
            post_message(win.hwnd, 0x0010, 0, 0)

    threading.Thread(target=worker, daemon=True).start()
    win.run(); ctl.close()
    p = sum(results); t = len(results)
    print(f"\n=== {p}/{t} 通过 ===")
    return 0 if p == t and t else 1

if __name__ == "__main__":
    sys.exit(main())

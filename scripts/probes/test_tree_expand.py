"""Test tree lazy expansion.

Groups (快速访问 / 此电脑) are containers and must not expand; drive nodes must
add their subdirectories, exactly once.

Uses the window's own `_tree_paths` mapping to locate a drive node, which avoids
re-deriving lParam keys through message plumbing in the test.

Run: python scripts/probes/test_tree_expand.py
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
                                send_message, NMTREEVIEWW, TVE_EXPAND, TVITEMW,
                                TVM_GETITEMW, TVM_GETNEXTITEM, TVGN_ROOT,
                                TVGN_NEXT, TVIF_TEXT, TVIF_PARAM)
from soe_explorer.app import Controller
from soe_explorer.ui import ExplorerWindow

TVM_GETCOUNT = 0x1105

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, extra: str = "") -> None:
    RESULTS.append((name, bool(cond), extra))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  {extra}" if extra else ""))


def main() -> int:
    if not init_common_controls():
        return 1
    ctl = Controller(db_path=str(REPO / ".probe" / "gui-regress.db"))
    ctl.init_db()
    win = ExplorerWindow(controller=ctl, start_path=str(REPO))
    ctl.window = win
    if not win.create():
        return 1
    user32.ShowWindow(win.hwnd, 5)
    user32.UpdateWindow(win.hwnd)

    def tree_count() -> int:
        return int(send_message(win.hwnd_tree, TVM_GETCOUNT, 0, 0))

    def node_text(h) -> str:
        it = TVITEMW()
        buf = ctypes.create_unicode_buffer(128)
        it.mask = TVIF_TEXT
        it.pszText = ctypes.cast(buf, w.LPWSTR)
        it.cchTextMax = 128
        it.hItem = ctypes.c_void_p(h)
        send_message(win.hwnd_tree, TVM_GETITEMW, 0, ctypes.byref(it))
        return buf.value

    def node_key(h) -> int:
        it = TVITEMW()
        it.mask = TVIF_PARAM
        it.hItem = ctypes.c_void_p(h)
        send_message(win.hwnd_tree, TVM_GETITEMW, 0, ctypes.byref(it))
        return int(it.lParam or 0)

    def walk_top() -> list[int]:
        out = []
        h = send_message(win.hwnd_tree, TVM_GETNEXTITEM, TVGN_ROOT, 0)
        guard = 0
        while h and guard < 40:
            out.append(h)
            h = send_message(win.hwnd_tree, TVM_GETNEXTITEM, TVGN_NEXT,
                             ctypes.c_void_p(h))
            guard += 1
        return out

    def worker() -> None:
        try:
            time.sleep(1.5)
            print("=== 树视图懒加载测试 ===")
            base = tree_count()
            check("树已填充", base > 0, f"{base} 个节点")

            # Locate one group node. Drive nodes are children of 此电脑, so the
            # group has to be expanded first to reach them.
            group_node = None
            for h in walk_top():
                if not win._tree_paths.get(node_key(h), "") and                         node_text(h) in ("快速访问", "此电脑"):
                    group_node = h
                    break

            TVM_EXPAND = 0x1102
            TVE_EXPAND_MSG = 0x0002
            if group_node is not None:
                # Expand 此电脑 so its drive children exist.
                send_message(win.hwnd_tree, TVM_EXPAND,
                             ctypes.c_void_p(TVE_EXPAND_MSG),
                             ctypes.c_void_p(group_node))
                time.sleep(0.4)

            # Pick a node whose folder actually has subdirectories; expanding an
            # empty folder correctly adds nothing, so testing on one would be a
            # false failure.
            def has_subdirs(p: str) -> bool:
                try:
                    with os.scandir(p) as it:
                        for e in it:
                            if e.is_dir(follow_symlinks=False):
                                return True
                except OSError:
                    pass
                return False

            dir_node = None
            dir_path = ""
            for h in walk_top():
                path = win._tree_paths.get(node_key(h), "")
                if path and os.path.isdir(path) and has_subdirs(path):
                    dir_node = h
                    dir_path = path
                    break
            # Still nothing at top level: look one level down.
            if dir_node is None:
                for h in walk_top():
                    child = send_message(win.hwnd_tree, TVM_GETNEXTITEM,
                                         ctypes.c_void_p(4), ctypes.c_void_p(h))
                    guard = 0
                    while child and guard < 20:
                        path = win._tree_paths.get(node_key(child), "")
                        if path and os.path.isdir(path) and has_subdirs(path):
                            dir_node = child
                            dir_path = path
                            break
                        child = send_message(win.hwnd_tree, TVM_GETNEXTITEM,
                                             ctypes.c_void_p(1),
                                             ctypes.c_void_p(child))
                        guard += 1
                    if dir_node is not None:
                        break

            check("存在分组节点", group_node is not None,
                  node_text(group_node) if group_node else "")
            check("存在可展开的目录节点", dir_node is not None, dir_path)

            # Expanding a group must be a no-op.
            if group_node is not None:
                before = tree_count()
                ntv = NMTREEVIEWW()
                ntv.action = TVE_EXPAND
                ntv.itemNew.hItem = ctypes.c_void_p(group_node)
                ntv.itemNew.lParam = node_key(group_node)
                win._on_tree_expanding(ctypes.addressof(ntv))
                time.sleep(0.4)
                check("展开分组不新增节点", tree_count() == before,
                      f"{before} -> {tree_count()}")

            # Expanding a directory must add its children.
            if dir_node is not None:
                before = tree_count()
                ntv = NMTREEVIEWW()
                ntv.action = TVE_EXPAND
                ntv.itemNew.hItem = ctypes.c_void_p(dir_node)
                ntv.itemNew.lParam = node_key(dir_node)
                win._on_tree_expanding(ctypes.addressof(ntv))
                time.sleep(0.5)
                after = tree_count()
                check("展开目录新增子节点", after > before, f"{before} -> {after}")

                # Expanding again must not duplicate.
                win._tree_expanded.discard(dir_path)
                win._on_tree_expanding(ctypes.addressof(ntv))
                time.sleep(0.4)
                check("重复展开不重复添加", tree_count() == after,
                      f"{after} -> {tree_count()}")
        except Exception:
            import traceback
            traceback.print_exc()
            RESULTS.append(("异常", False, ""))
        finally:
            if win._watcher:
                win._watcher.stop()
            post_message(win.hwnd, 0x0010, 0, 0)

    threading.Thread(target=worker, daemon=True).start()
    win.run()
    ctl.close()

    passed = sum(1 for _, ok, _ in RESULTS if ok)
    total = len(RESULTS)
    print(f"\n=== {passed}/{total} 通过 ===")
    return 0 if passed == total and total else 1


if __name__ == "__main__":
    sys.exit(main())

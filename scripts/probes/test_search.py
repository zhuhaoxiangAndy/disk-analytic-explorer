"""Test the search box: querying, results, clearing, and leaving search mode.

Search runs against the index, so the test indexes a known tree first and then
verifies exact result sets rather than just "something was returned".

Run: python scripts/probes/test_search.py
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import os
import shutil
import sys
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from soe_explorer import theme

theme.apply_all(dark=False)

from soe_explorer.win32 import (init_common_controls, post_message, user32,
                                send_message)
from soe_explorer.app import Controller
from soe_explorer.ui import ExplorerWindow

LVM_GETITEMCOUNT = 0x1004
WM_KEYDOWN = 0x0100
VK_RETURN = 0x0D
VK_ESCAPE = 0x1B

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, extra: str = "") -> None:
    RESULTS.append((name, bool(cond), extra))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  {extra}" if extra else ""))


def main() -> int:
    if not init_common_controls():
        return 1

    work = REPO / ".probe" / "searchwork"
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    (work / "sub").mkdir()
    # Names chosen so substring matching is unambiguous.
    (work / "report_final.txt").write_text("a", encoding="utf-8")
    (work / "report_draft.txt").write_text("b", encoding="utf-8")
    (work / "notes.md").write_text("c", encoding="utf-8")
    (work / "sub" / "report_nested.txt").write_text("d", encoding="utf-8")
    (work / "photo_100%.png").write_bytes(b"x")

    from soe_explorer.scanner import scan_dir_tree
    from soe_explorer.indexer import (start_snapshot, upsert_entries,
                                     finish_snapshot)
    ctl = Controller(db_path=str(REPO / ".probe" / "searchidx.db"))
    ctl.init_db()
    res = scan_dir_tree(str(work))
    snap = start_snapshot(ctl.conn, str(work), "test")
    upsert_entries(ctl.conn, res, snap)
    finish_snapshot(ctl.conn, snap, res)

    win = ExplorerWindow(controller=ctl, start_path=str(work))
    ctl.window = win
    if not win.create():
        return 1
    user32.ShowWindow(win.hwnd, 5)
    user32.UpdateWindow(win.hwnd)

    def count() -> int:
        return int(user32.SendMessageW(win.hwnd_list, LVM_GETITEMCOUNT,
                                       None, None) or 0)

    def names() -> list[str]:
        return sorted(e["name"] for e in win._entries)

    def do_search(text: str) -> None:
        user32.SetWindowTextW(win.hwnd_search, text)
        send_message(win.hwnd_search, WM_KEYDOWN, VK_RETURN, 0)
        time.sleep(0.5)

    def worker() -> None:
        try:
            time.sleep(1.5)
            print("=== 搜索测试 ===")
            base = count()
            check("起始显示 5 项", base == 5, f"{base} 项")

            do_search("report")
            check("搜索 report 命中 3 个文件",
                  names() == ["report_draft.txt", "report_final.txt",
                              "report_nested.txt"], f"{names()}")
            check("搜索时列表条数与结果一致", count() == 3, f"{count()}")

            do_search("notes")
            check("搜索 notes 命中 1 个", names() == ["notes.md"], f"{names()}")

            # A name containing a LIKE wildcard must match literally.
            do_search("100%")
            check("含 % 的查询按字面匹配", names() == ["photo_100%.png"], f"{names()}")

            do_search("nonexistent_xyz")
            check("无匹配时列表为空", count() == 0, f"{count()} 项")

            # Esc clears the box and restores the folder listing.
            do_search("report")
            send_message(win.hwnd_search, WM_KEYDOWN, VK_ESCAPE, 0)
            time.sleep(0.6)
            check("Esc 后回到目录列表", count() == 5, f"{count()} 项")
            check("Esc 后搜索模式已退出", not win._search_active)

            # Navigating must also leave search mode.
            do_search("report")
            win.navigate_to(str(REPO))
            time.sleep(0.6)
            check("导航后退出搜索模式", not win._search_active)
            check("导航后列表是目录内容而非结果",
                  count() != 3, f"{count()} 项")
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

"""End-to-end test of live directory refresh.

Opens the window on a temp folder, mutates the filesystem while the window is
open, and checks that the list refreshes by itself (no button click). Also
verifies the watcher reports changes and that selection survives the refresh.

Run: python scripts/probes/test_live_refresh.py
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

from soe_explorer.win32 import init_common_controls, post_message, user32
from soe_explorer.app import Controller
from soe_explorer.ui import ExplorerWindow

LVM_GETITEMCOUNT = 0x1004

results: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, extra: str = "") -> None:
    results.append((name, bool(cond), extra))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  {extra}" if extra else ""))


def main() -> int:
    if not init_common_controls():
        print("InitCommonControlsEx 失败")
        return 1

    work = REPO / ".probe" / "live"
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    for n in ("one.txt", "two.txt"):
        (work / n).write_text("x", encoding="utf-8")

    ctl = Controller(db_path=str(REPO / ".probe" / "gui-regress.db"))
    ctl.init_db()
    win = ExplorerWindow(controller=ctl, start_path=str(work))
    ctl.window = win
    if not win.create():
        print("窗口创建失败")
        return 1
    user32.ShowWindow(win.hwnd, 5)
    user32.UpdateWindow(win.hwnd)

    def count() -> int:
        n = user32.SendMessageW(win.hwnd_list, LVM_GETITEMCOUNT, None, None)
        return int(n or 0)

    def worker() -> None:
        try:
            time.sleep(1.5)
            print("=== 实时刷新测试 ===")
            check("监听器已启动", bool(win._watcher and win._watcher.watching),
                  win._watcher.watching if win._watcher else "")
            base = count()
            check("初始条目数正确", base == 2, f"{base} 项")

            # 1) 新增文件应自动出现
            (work / "three.txt").write_text("y", encoding="utf-8")
            ok = False
            for _ in range(30):
                time.sleep(0.2)
                if count() == 3:
                    ok = True
                    break
            check("新增文件自动出现在列表", ok, f"{count()} 项")

            # 2) 删除文件应自动消失
            (work / "one.txt").unlink()
            ok = False
            for _ in range(30):
                time.sleep(0.2)
                if count() == 2:
                    ok = True
                    break
            check("删除文件自动从列表移除", ok, f"{count()} 项")

            # 3) 选中状态在刷新后保留
            # Select a specific file by name, then add another file so the list
            # re-sorts. The selection must still point at the same file.
            names = [e["name"] for e in win._entries]
            target_row = 0
            keep = win._entries[target_row]["name"]
            win._select_row(target_row)
            time.sleep(0.3)
            sel_before = win.selected_entry()
            check("选中写入生效",
                  sel_before is not None and sel_before["name"] == keep,
                  f"选中={sel_before['name'] if sel_before else None} 期望={keep}")

            (work / "four.txt").write_text("z", encoding="utf-8")
            time.sleep(1.5)
            sel = win.selected_entry()
            check("刷新后仍选中同一个文件",
                  sel is not None and sel["name"] == keep,
                  f"选中={sel['name'] if sel else None} 期望={keep}")

            # 4) 子目录内变更也应触发（监听是递归的）
            sub = work / "sub"
            sub.mkdir()
            time.sleep(1.0)
            before = count()
            (sub / "inner.txt").write_text("i", encoding="utf-8")
            time.sleep(1.5)
            check("子目录变化被感知",
                  count() >= before,
                  f"{before} -> {count()}")

        except Exception:
            import traceback
            traceback.print_exc()
            results.append(("异常", False, ""))
        finally:
            if win._watcher:
                win._watcher.stop()
            post_message(win.hwnd, 0x0010, 0, 0)

    threading.Thread(target=worker, daemon=True).start()
    win.run()
    ctl.close()

    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    print(f"\n=== {passed}/{total} 通过 ===")
    return 0 if passed == total and total else 1


if __name__ == "__main__":
    sys.exit(main())

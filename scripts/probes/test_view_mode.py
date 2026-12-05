"""Test ListView view-mode switching.

The mode is a window style, so a pass means the style bits actually changed on
the control (read back with GetWindowLong), not merely that the button handler
ran.

Run: python scripts/probes/test_view_mode.py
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
                                LVS_REPORT, LVS_LIST, LVS_SMALLICON, LVS_ICON)
from soe_explorer.app import Controller
from soe_explorer.ui import ExplorerWindow

LVM_GETITEMCOUNT = 0x1004
GWL_STYLE = -16
LVS_TYPEMASK = 0x0003

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, extra: str = "") -> None:
    RESULTS.append((name, bool(cond), extra))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  {extra}" if extra else ""))


def main() -> int:
    if not init_common_controls():
        return 1

    work = REPO / ".probe" / "viewwork"
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    for i in range(6):
        (work / f"file{i}.txt").write_text("x" * (i + 1), encoding="utf-8")
    (work / "folder").mkdir()

    ctl = Controller(db_path=str(REPO / ".probe" / "gui-regress.db"))
    ctl.init_db()
    win = ExplorerWindow(controller=ctl, start_path=str(work))
    ctl.window = win
    if not win.create():
        return 1
    user32.ShowWindow(win.hwnd, 5)
    user32.UpdateWindow(win.hwnd)

    user32.GetWindowLongPtrW.argtypes = [w.HWND, ctypes.c_int]
    user32.GetWindowLongPtrW.restype = ctypes.c_void_p

    def current_mode() -> int:
        style = int(user32.GetWindowLongPtrW(win.hwnd_list, GWL_STYLE) or 0)
        return style & LVS_TYPEMASK

    def count() -> int:
        return int(user32.SendMessageW(win.hwnd_list, LVM_GETITEMCOUNT,
                                       None, None) or 0)

    def worker() -> None:
        try:
            time.sleep(1.5)
            print("=== 视图模式切换测试 ===")
            check("初始为详细信息", current_mode() == LVS_REPORT,
                  f"mode=0x{current_mode():X}")
            base = count()
            check("有 7 项", base == 7, f"{base} 项")

            # Cycle through every mode and confirm the style actually changes.
            seen = [current_mode()]
            for _ in range(3):
                win.cycle_view_mode()
                time.sleep(0.35)
                seen.append(current_mode())
                # Content must survive a mode switch.
                check(f"切换到 0x{seen[-1]:X} 后条目数不变",
                      count() == base, f"{count()} 项")

            expected = [LVS_REPORT, LVS_LIST, LVS_SMALLICON, LVS_ICON]
            check("四种模式依次切换正确", seen == expected,
                  " -> ".join(f"0x{v:X}" for v in seen))

            # One more cycle returns to report.
            win.cycle_view_mode()
            time.sleep(0.3)
            check("循环回到详细信息", current_mode() == LVS_REPORT,
                  f"mode=0x{current_mode():X}")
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

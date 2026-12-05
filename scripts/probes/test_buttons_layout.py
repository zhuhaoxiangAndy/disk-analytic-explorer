"""Verify every command-bar button is actually laid out and clickable.

This exists because a real bug slipped through: the 「换界面」 button was created
but never added to the layout order, so it stayed at its 10x10 creation size in
the window's top-left corner and could not be clicked. Method-level tests passed
because they called the handler directly.

The check is geometric: every button must have a sensible size, sit inside the
window, and not overlap its neighbours. That catches a missing layout entry
without needing to click 16 buttons one by one.

Run: python scripts/probes/test_buttons_layout.py
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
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

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, extra: str = "") -> None:
    RESULTS.append((name, bool(cond), extra))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  {extra}" if extra else ""))


def rect_of(hwnd) -> tuple[int, int, int, int]:
    r = w.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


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

    def worker() -> None:
        try:
            time.sleep(1.5)
            print("=== 按钮布局检查 ===")
            wx, wy, ww, wh = rect_of(win.hwnd)
            print(f"  窗口: ({wx},{wy}) {ww}x{wh}")

            buttons: list[tuple[int, str, tuple[int, int, int, int]]] = []
            for cid, h in win._cmd_buttons.items():
                if not h:
                    continue
                buf = ctypes.create_unicode_buffer(64)
                user32.GetWindowTextW(h, buf, 64)
                buttons.append((cid, buf.value, rect_of(h)))

            check("按钮数量正常", len(buttons) >= 16, f"{len(buttons)} 个")

            # Every button must be big enough to hit and inside the window.
            too_small = []
            outside = []
            for _cid, label, (bx, by, bw, bh) in buttons:
                if bw < 24 or bh < 20:
                    too_small.append(f"{label}={bw}x{bh}")
                if bx < wx or by < wy or bx + bw > wx + ww + 2:
                    outside.append(f"{label}@({bx},{by})")

            check("所有按钮尺寸正常", not too_small,
                  ", ".join(too_small) if too_small else "OK")
            check("所有按钮在窗口内", not outside,
                  ", ".join(outside) if outside else "OK")

            # Neighbours must not overlap (same row, sorted by x).
            row = sorted(buttons, key=lambda b: b[2][0])
            overlaps = []
            for i in range(1, len(row)):
                _c1, l1, (x1, _y1, w1, _h1) = row[i - 1]
                _c2, l2, (x2, _y2, _w2, _h2) = row[i]
                if x1 + w1 > x2 + 1:
                    overlaps.append(f"{l1}∩{l2}")
            check("按钮之间不重叠", not overlaps,
                  ", ".join(overlaps) if overlaps else "OK")

            # Every button must report itself visible and enabled.
            hidden = [lbl for cid, lbl, _r in buttons
                      if not user32.IsWindowVisible(win._cmd_buttons[cid])]
            check("所有按钮可见", not hidden,
                  ", ".join(hidden) if hidden else "OK")
            disabled = [lbl for cid, lbl, _r in buttons
                        if not user32.IsWindowEnabled(win._cmd_buttons[cid])]
            check("所有按钮可用", not disabled,
                  ", ".join(disabled) if disabled else "OK")

            # Breadcrumb buttons share the same layout path, so verify them too.
            crumb_sizes = []
            for i, h in enumerate(win._crumb_hwnds):
                if i >= len(win._crumb_paths):
                    break
                _cx, _cy, cw, ch2 = rect_of(h)
                if user32.IsWindowVisible(h):
                    crumb_sizes.append((cw, ch2))
            if crumb_sizes:
                bad = [(cw, ch2) for cw, ch2 in crumb_sizes
                       if cw < 20 or ch2 < 18]
                check("面包屑按钮尺寸正常", not bad,
                      f"{len(crumb_sizes)} 段, 异常 {bad}" if bad
                      else f"{len(crumb_sizes)} 段 OK")
            else:
                check("面包屑按钮存在", False, "未找到可见面包屑")

            # The specific buttons that regressed before must be present.
            labels = {lbl for _c, lbl, _r in buttons}
            for must in ("换界面", "视图", "置顶", "矩形图", "←", "↑"):
                check(f"包含「{must}」按钮", must in labels)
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

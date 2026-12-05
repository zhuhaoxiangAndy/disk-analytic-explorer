"""Stress test: hundreds of rapid changes must not break or hang the UI.

Live directory watching is the most fragile part of the UI, so this pushes it:
creates and deletes several hundred files in quick succession while the window is
open, then checks that
  * the process stays responsive (window still there, no crash),
  * the list converges to the correct final count,
  * closing the window still exits promptly (no watcher thread leak).

Run: python scripts/probes/stress_live.py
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

    work = REPO / ".probe" / "stress"
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)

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
        return int(user32.SendMessageW(win.hwnd_list, LVM_GETITEMCOUNT,
                                       None, None) or 0)

    N = 300

    def worker() -> None:
        try:
            time.sleep(1.2)
            print(f"=== 快速变更压力测试（{N} 个文件）===")
            check("初始为空", count() == 0, f"{count()} 项")

            # Rapid creation: one notification per file, far faster than the
            # 700 ms refresh timer.
            t0 = time.perf_counter()
            for i in range(N):
                (work / f"f{i:04d}.tmp").write_text("x", encoding="utf-8")
            create_ms = (time.perf_counter() - t0) * 1000
            print(f"  创建 {N} 个文件耗时 {create_ms:.0f} ms")

            ok = False
            for _ in range(60):
                time.sleep(0.25)
                if count() == N:
                    ok = True
                    break
            check("全部新增最终收敛到列表", ok, f"{count()}/{N}")

            # The window must still be alive and processing messages.
            alive = bool(user32.IsWindow(win.hwnd))
            check("窗口仍然存活", alive)

            # Rapid deletion.
            for i in range(0, N, 2):
                try:
                    (work / f"f{i:04d}.tmp").unlink()
                except OSError:
                    pass
            ok = False
            expect = N - (N + 1) // 2
            for _ in range(60):
                time.sleep(0.25)
                if count() == expect:
                    ok = True
                    break
            check("批量删除后数量正确", ok, f"{count()}/{expect}")

            # Respond to a navigation while the watcher is busy.
            win.navigate_to(str(REPO))
            time.sleep(1.0)
            check("压力下仍可导航",
                  os.path.normcase(win.current_path) == os.path.normcase(str(REPO)),
                  win.current_path)

            # Close promptly; a leaked watcher thread would make this hang.
            t_close = time.perf_counter()
            post_message(win.hwnd, 0x0010, 0, 0)
            time.sleep(0.1)
            check("发送关闭后监听已停止",
                  win._watcher is None or not win._watcher.watching,
                  "watcher 已释放")
            print(f"  关闭前准备耗时 {(time.perf_counter()-t_close)*1000:.0f} ms")

        except Exception:
            import traceback
            traceback.print_exc()
            results.append(("异常", False, ""))
            post_message(win.hwnd, 0x0010, 0, 0)

    threading.Thread(target=worker, daemon=True).start()
    t_start = time.perf_counter()
    win.run()
    run_ms = (time.perf_counter() - t_start) * 1000
    ctl.close()

    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    print(f"\n=== {passed}/{total} 通过，窗口总存活 {run_ms:.0f} ms ===")
    return 0 if passed == total and total else 1


if __name__ == "__main__":
    sys.exit(main())

"""Soak test: does the app stay healthy while running and refreshing?

Daily use means leaving the window open. Two things degrade over time in a
ctypes GUI and neither shows up in short tests:

  * GDI/USER handle leaks (every icon, brush and font grabs one; Windows caps
    the process at 10,000)
  * memory growth from text caches and entry lists

This test keeps the window open, churns the filesystem to force many refreshes,
and samples handle counts and memory before and after.

Run: python scripts/probes/soak_test.py [seconds]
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

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)


class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
    ]


kernel32.GetCurrentProcess.restype = ctypes.c_void_p
user32.GetGuiResources.argtypes = [ctypes.c_void_p, w.DWORD]
user32.GetGuiResources.restype = w.DWORD
psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, w.DWORD]


def sample() -> dict:
    me = ctypes.c_void_p(kernel32.GetCurrentProcess())
    pmc = PROCESS_MEMORY_COUNTERS()
    pmc.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
    psapi.GetProcessMemoryInfo(me, ctypes.byref(pmc), pmc.cb)
    return {
        "gdi": user32.GetGuiResources(me, 0),
        "user": user32.GetGuiResources(me, 1),
        "mem_mb": pmc.WorkingSetSize / 1024 / 1024,
    }


def main() -> int:
    seconds = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    if not init_common_controls():
        print("InitCommonControlsEx 失败")
        return 1

    work = REPO / ".probe" / "soak"
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    for i in range(50):
        (work / f"seed{i:03d}.txt").write_text("x", encoding="utf-8")

    ctl = Controller(db_path=str(REPO / ".probe" / "gui-regress.db"))
    ctl.init_db()
    win = ExplorerWindow(controller=ctl, start_path=str(work))
    ctl.window = win
    if not win.create():
        print("窗口创建失败")
        return 1
    user32.ShowWindow(win.hwnd, 5)
    user32.UpdateWindow(win.hwnd)

    result: dict = {}

    def worker() -> None:
        try:
            time.sleep(1.5)
            start = sample()
            print(f"  起始: GDI={start['gdi']} USER={start['user']} "
                  f"内存={start['mem_mb']:.1f} MB")

            deadline = time.time() + seconds
            cycle = 0
            while time.time() < deadline:
                cycle += 1
                # Churn: create and delete batches so the watcher refreshes
                # repeatedly, which is what exercises icon/brush allocation.
                batch = work / f"batch{cycle % 5}"
                batch.mkdir(exist_ok=True)
                for i in range(20):
                    (batch / f"f{i}.txt").write_text("y", encoding="utf-8")
                time.sleep(0.4)
                for i in range(20):
                    try:
                        (batch / f"f{i}.txt").unlink()
                    except OSError:
                        pass
                time.sleep(0.4)

            time.sleep(1.5)
            end = sample()
            print(f"  结束: GDI={end['gdi']} USER={end['user']} "
                  f"内存={end['mem_mb']:.1f} MB  共 {cycle} 轮变更")

            d_gdi = end["gdi"] - start["gdi"]
            d_user = end["user"] - start["user"]
            d_mem = end["mem_mb"] - start["mem_mb"]
            result["d_gdi"] = d_gdi
            result["d_user"] = d_user
            result["d_mem"] = d_mem
            result["cycles"] = cycle

            print()
            print(f"  GDI 句柄变化: {d_gdi:+d}   (上限 10000，持续增长即泄漏)")
            print(f"  USER 句柄变化: {d_user:+d}")
            print(f"  内存变化: {d_mem:+.1f} MB")
            ok = d_gdi <= 20 and d_user <= 20
            print(f"  {'PASS' if ok else 'FAIL'} 无句柄泄漏")
        except Exception:
            import traceback
            traceback.print_exc()
            result["error"] = True
        finally:
            if win._watcher:
                win._watcher.stop()
            post_message(win.hwnd, 0x0010, 0, 0)

    threading.Thread(target=worker, daemon=True).start()
    win.run()
    ctl.close()

    if result.get("error"):
        return 1
    ok = result.get("d_gdi", 999) <= 20 and result.get("d_user", 999) <= 20
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

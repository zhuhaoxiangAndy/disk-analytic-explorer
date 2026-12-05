"""Edge-case tests for the Qt build.

The Win32 build has permission and long-path suites; the Qt build had none. These
are the cases that actually break a file manager in daily use: unreadable folders,
paths past MAX_PATH, empty folders, files with odd names, and a folder big enough
that a naive implementation stalls.

Every check asserts observable behaviour (what the window shows / what the
filesystem ends up as), not that a function was called.

Run: python scripts/probes/test_qt_edge.py
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer

from soe_explorer.app import Controller
from soe_explorer.qt_app import ExplorerWindow

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, extra: str = "") -> None:
    RESULTS.append((name, bool(cond), extra))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  {extra}" if extra else ""))


def make_long_path(root: Path, target_len: int = 300) -> Path:
    """Build a path longer than MAX_PATH using nested folders."""
    cur = root
    i = 0
    while len(str(cur)) < target_len:
        cur = cur / ("d" + "x" * 40)
        i += 1
        if i > 12:
            break
    try:
        cur.mkdir(parents=True, exist_ok=True)
        (cur / "deep.txt").write_text("deep", encoding="utf-8")
    except OSError:
        pass
    return cur


def main() -> int:
    base = REPO / ".probe" / "qt-edge"
    if base.exists():
        shutil.rmtree(base, ignore_errors=True)
    base.mkdir(parents=True)

    # A normal folder with awkward names.
    normal = base / "normal"
    normal.mkdir()
    (normal / "空格 文件名.txt").write_text("x", encoding="utf-8")
    (normal / "emoji-😀-name.txt").write_text("x", encoding="utf-8")
    long_name = "very" + "y" * 120 + ".txt"
    (normal / long_name).write_text("x", encoding="utf-8")
    (normal / "empty").mkdir()

    # A folder we can attempt to make unreadable.
    locked = base / "locked"
    locked.mkdir()
    (locked / "secret.txt").write_text("s", encoding="utf-8")
    icacls = shutil.which("icacls")
    if icacls:
        subprocess.run([icacls, str(locked), "/deny",
                        f"{os.environ.get('USERNAME', 'Everyone')}:(OI)(CI)(RX)"],
                       capture_output=True, text=True, timeout=30)

    long_root = base / "long"
    long_root.mkdir()
    long_dir = make_long_path(long_root)

    # A folder with enough entries to matter for virtual mode.
    big = base / "big"
    big.mkdir()
    for i in range(3000):
        (big / f"f{i:04d}.txt").write_text("x", encoding="utf-8")

    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    ctl = Controller(db_path=str(REPO / ".probe" / "gui-regress.db"))
    ctl.init_db()
    win = ExplorerWindow(ctl, str(normal))
    win.show()

    def step() -> None:
        try:
            print("=== Qt 边界情况测试 ===")

            # --- 特殊字符文件名 ---
            names = [e["name"] for e in win._entries]
            check("显示带空格的文件名", "空格 文件名.txt" in names,
                  f"{len(names)} 项")
            check("显示 emoji 文件名",
                  any("😀" in n for n in names),
                  next((n for n in names if "😀" in n), ""))
            check("显示超长文件名",
                  any(len(n) > 100 for n in names),
                  f"最长 {max((len(n) for n in names), default=0)}")
            check("空文件夹可显示", "empty" in names)

            # --- 空文件夹不崩溃 ---
            win.navigate_to(str(normal / "empty"))
            app.processEvents()
            check("打开空文件夹条目为 0", len(win._entries) == 0,
                  f"{len(win._entries)}")
            check("空文件夹状态栏正常", "0 项" in win._status_left.text(),
                  win._status_left.text())

            # --- 无权限目录：不崩溃，给出提示，清空列表 ---
            win.navigate_to(str(locked))
            app.processEvents()
            denied = ("无法读取" in win._status_left.text()
                      or "拒绝" in win._status_left.text())
            check("无权限目录不崩溃", win.isVisible())
            check("无权限目录给出提示", denied, win._status_left.text())
            check("无权限时不残留旧条目", len(win._entries) == 0,
                  f"{len(win._entries)}")

            # --- 超长路径可浏览 ---
            check("构造出超长路径", len(str(long_dir)) > 260,
                  f"{len(str(long_dir))} 字符")
            if os.path.isdir(long_dir):
                win.navigate_to(str(long_dir))
                app.processEvents()
                check("超长路径可浏览",
                      os.path.normcase(win.current_path)
                      == os.path.normcase(str(long_dir)),
                      f"{len(win.current_path)} 字符")
                check("超长路径内容可见",
                      any(e["name"] == "deep.txt" for e in win._entries),
                      f"{[e['name'] for e in win._entries][:3]}")
                win.go_up()
                check("可从超长路径返回", win.current_path != str(long_dir))

            # --- 大量文件：列表加载不卡死 ---
            t0 = time.monotonic()
            win.navigate_to(str(big))
            app.processEvents()
            elapsed = time.monotonic() - t0
            check("3000 个文件全部载入", len(win._entries) == 3000,
                  f"{len(win._entries)} 项")
            check("加载 3000 项在 3 秒内", elapsed < 3.0, f"{elapsed:.2f}s")

            # --- 大量文件下排序仍然正确 ---
            t0 = time.monotonic()
            win._apply_sort(3, False)   # 按大小降序
            app.processEvents()
            sort_time = time.monotonic() - t0
            check("3000 项排序在 3 秒内", sort_time < 3.0, f"{sort_time:.2f}s")

            # --- 不存在的路径被拒绝 ---
            before = win.current_path
            win.navigate_to(str(base / "no_such_folder"))
            app.processEvents()
            check("不存在的路径不跳转", win.current_path == before,
                  win.current_path)
        except Exception:
            import traceback
            traceback.print_exc()
            RESULTS.append(("异常", False, ""))
        finally:
            # Always restore permissions so the folder can be cleaned up later.
            if icacls:
                subprocess.run([icacls, str(locked), "/remove:d",
                                os.environ.get("USERNAME", "Everyone")],
                               capture_output=True, text=True, timeout=30)
            win.close()
            app.quit()

    QTimer.singleShot(1200, step)
    app.exec()
    ctl.close()

    passed = sum(1 for _, ok, _ in RESULTS if ok)
    total = len(RESULTS)
    print(f"\n=== {passed}/{total} 通过 ===")
    return 0 if passed == total and total else 1


if __name__ == "__main__":
    sys.exit(main())

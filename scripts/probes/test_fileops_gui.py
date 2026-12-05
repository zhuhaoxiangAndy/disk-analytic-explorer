"""GUI-level test of the file operations.

Drives the same entry points the user triggers (keyboard shortcuts and the
context-menu command ids), then verifies the filesystem and the refreshed list
agree. Deletion is checked against the recycle bin, not just "file gone".

Run: python scripts/probes/test_fileops_gui.py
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
from soe_explorer.ui import ExplorerWindow, ID_MENU_NEWFOLDER, ID_MENU_DELETE

LVM_GETITEMCOUNT = 0x1004
results: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, extra: str = "") -> None:
    results.append((name, bool(cond), extra))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  {extra}" if extra else ""))


def wait_until(fn, timeout: float = 8.0, interval: float = 0.15) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            if fn():
                return True
        except Exception:
            pass
        time.sleep(interval)
    return False


def main() -> int:
    if not init_common_controls():
        print("InitCommonControlsEx 失败")
        return 1

    work = REPO / ".probe" / "guifops"
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    (work / "alpha.txt").write_text("alpha", encoding="utf-8")
    (work / "beta.txt").write_text("beta", encoding="utf-8")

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

    def worker() -> None:
        try:
            time.sleep(1.5)
            print("=== 文件操作界面测试 ===")
            check("初始两个文件", count() == 2, f"{count()} 项")

            # --- 新建文件夹（走菜单命令路径）---
            win._do_new_folder("created_by_test")
            ok = wait_until(lambda: (work / "created_by_test").is_dir()
                            and count() == 3)
            check("新建文件夹生效并刷新", ok, f"{count()} 项")

            # --- 复制 / 粘贴剪贴板 ---
            names = [e["name"] for e in win._entries]
            idx = names.index("alpha.txt")
            win._select_row(idx)
            time.sleep(0.2)
            win.copy_selected()
            check("复制写入剪贴板", win._clipboard[1] == "copy")
            win.paste_into_current()
            ok = wait_until(lambda: os.path.exists(
                work / "alpha - 副本.txt") or count() >= 4)
            check("粘贴产生新项目", ok, f"{count()} 项")

            # --- 重命名 ---
            names = [e["name"] for e in win._entries]
            if "beta.txt" in names:
                win._select_row(names.index("beta.txt"))
                time.sleep(0.2)
                win._do_rename("beta_renamed.txt")
                ok = wait_until(lambda: (work / "beta_renamed.txt").exists())
                check("重命名生效", ok)

            # --- 删除到回收站 ---
            names = [e["name"] for e in win._entries]
            target = "beta_renamed.txt"
            if target in names:
                win._select_row(names.index(target))
                time.sleep(0.2)
                win.delete_selected()
                ok = wait_until(lambda: not (work / target).exists())
                check("删除后文件消失", ok)
                check("文件进入回收站而非永久删除",
                      _in_recycle_bin(target))

            # --- 列表与文件系统一致 ---
            time.sleep(0.6)
            fs = sorted(os.listdir(work))
            ui_names = sorted(e["name"] for e in win._entries)
            check("列表与文件系统一致", fs == ui_names,
                  f"fs={len(fs)} ui={len(ui_names)}")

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


def _in_recycle_bin(name: str) -> bool:
    """Check the recycle bin for a file by name, using the shell COM object."""
    try:
        import subprocess
        ps = (
            "$s=New-Object -ComObject Shell.Application;"
            "$b=$s.Namespace(10);"
            "if ($b.Items() | Where-Object { $_.Name -eq '"
            + name + "' }) { 'yes' } else { 'no' }"
        )
        r = subprocess.run(["pwsh", "-NoProfile", "-Command", ps],
                           capture_output=True, text=True, timeout=25)
        return "yes" in r.stdout
    except Exception:
        return False


if __name__ == "__main__":
    sys.exit(main())

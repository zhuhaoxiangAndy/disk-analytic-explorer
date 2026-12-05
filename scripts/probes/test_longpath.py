"""Long path handling: browsing must work, deletion must refuse safely.

Windows with LongPathsEnabled can browse paths past MAX_PATH, but the shell
delete API is unreliable there and the only alternative deletes permanently.
The app therefore refuses to delete long paths and says why, rather than
risking unrecoverable data loss or freezing the window.

Run: python scripts/probes/test_longpath.py
"""
from __future__ import annotations
import ctypes, os, shutil, sys, threading, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from soe_explorer import theme
theme.apply_all(dark=False)
from soe_explorer.win32 import init_common_controls, post_message, user32, send_message
from soe_explorer.app import Controller
from soe_explorer.ui import ExplorerWindow
from soe_explorer import fileops

LVM_GETITEMCOUNT = 0x1004
results = []
def check(n, c, e=""):
    results.append(bool(c))
    print(f"  {'PASS' if c else 'FAIL'}  {n}" + (f"  {e}" if e else ""))


def deep_dir(root: Path, levels: int = 12) -> Path:
    p = root
    for i in range(levels):
        p = p / (f"lv{i:02d}_" + "x" * 18)
    p.mkdir(parents=True, exist_ok=True)
    return p


def main() -> int:
    if not init_common_controls():
        return 1
    root = REPO / ".probe" / "lp"
    if root.exists():
        shutil.rmtree(root, ignore_errors=True)
    root.mkdir(parents=True)
    deep = deep_dir(root)
    (deep / "deep.txt").write_text("d", encoding="utf-8")
    path_len = len(str(deep))

    print(f"=== 超长路径测试（目录 {path_len} 字符）===")
    check("构造出超过 260 字符的路径", path_len > 260, f"{path_len}")

    ctl = Controller(db_path=str(REPO / ".probe" / "gui-regress.db"))
    ctl.init_db()
    win = ExplorerWindow(controller=ctl, start_path=str(deep))
    ctl.window = win
    if not win.create():
        return 1
    user32.ShowWindow(win.hwnd, 5)
    user32.UpdateWindow(win.hwnd)

    def worker() -> None:
        try:
            time.sleep(1.5)
            n = int(user32.SendMessageW(win.hwnd_list, LVM_GETITEMCOUNT, None, None) or 0)
            check("超长路径可浏览", n == 1, f"{n} 项")

            win.go_up()
            time.sleep(0.3)
            check("可从超长路径返回", len(win.current_path) < path_len)

            # File operations other than delete work at this length.
            f = deep / "op.txt"
            f.write_text("o", encoding="utf-8")
            r = fileops.rename_item(str(f), "renamed.txt")
            check("超长路径可重命名", r.ok, r.message()[:40])
            r2 = fileops.make_folder(str(deep), "newsub")
            check("超长路径可新建文件夹", r2.ok, r2.message()[:40])

            # Deletion must refuse rather than hang or delete permanently.
            t0 = time.perf_counter()
            r3 = fileops.delete_items([str(deep / "renamed.txt")])
            el = time.perf_counter() - t0
            check("超长路径删除被拒绝而不是挂死", not r3.ok and el < 5.0,
                  f"{el:.2f}s  {r3.message()[:36]}")
            check("被拒绝的文件仍然存在",
                  (deep / "renamed.txt").exists())
        except Exception:
            import traceback
            traceback.print_exc()
            results.append(False)
        finally:
            if win._watcher:
                win._watcher.stop()
            post_message(win.hwnd, 0x0010, 0, 0)

    threading.Thread(target=worker, daemon=True).start()
    win.run()
    ctl.close()

    passed = sum(results)
    total = len(results)
    print(f"\n=== {passed}/{total} 通过 ===")
    return 0 if passed == total and total else 1


if __name__ == "__main__":
    sys.exit(main())

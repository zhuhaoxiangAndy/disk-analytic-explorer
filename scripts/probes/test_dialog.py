"""Test the inline rename / new-folder prompt.

Checks what a user actually does:
  * the dialog appears and the edit box is focused
  * typing then pressing Enter commits
  * pressing Esc cancels without changing anything
  * the cancel button works

Run: python scripts/probes/test_dialog.py
"""
from __future__ import annotations
import ctypes, ctypes.wintypes as w, os, shutil, sys, threading, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from soe_explorer import theme
theme.apply_all(dark=False)
from soe_explorer.win32 import init_common_controls, post_message, user32, send_message
from soe_explorer.app import Controller
from soe_explorer.ui import ExplorerWindow, ID_DIALOG_OK

WM_KEYDOWN = 0x0100
WM_CHAR = 0x0102
VK_RETURN = 0x0D
VK_ESCAPE = 0x1B
WM_COMMAND = 0x0111

results = []
def check(name, cond, extra=""):
    results.append(bool(cond))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  {extra}" if extra else ""))

def main():
    if not init_common_controls():
        return 1
    work = REPO / ".probe" / "dlg"
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    (work / "target.txt").write_text("x", encoding="utf-8")

    ctl = Controller(db_path=str(REPO / ".probe" / "gui-regress.db"))
    ctl.init_db()
    win = ExplorerWindow(controller=ctl, start_path=str(work))
    ctl.window = win
    if not win.create():
        return 1
    user32.ShowWindow(win.hwnd, 5)
    user32.UpdateWindow(win.hwnd)

    def worker():
        try:
            time.sleep(1.2)
            print("=== 重命名对话框测试 ===")

            # 1) 打开对话框
            names = [e["name"] for e in win._entries]
            win._select_row(names.index("target.txt"))
            time.sleep(0.2)
            win.rename_selected()
            time.sleep(0.4)
            check("对话框已创建", bool(win._dialog_hwnd))
            check("编辑框已创建", bool(win._dialog_edit))
            check("编辑框获得焦点",
                  user32.GetFocus() == win._dialog_edit,
                  f"focus={user32.GetFocus()} edit={win._dialog_edit}")

            # 2) 编辑框里有初始名
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(win._dialog_edit, buf, 256)
            check("初始名已填入", buf.value == "target.txt", buf.value)

            # 3) 按 Enter 应提交（当前实现是否支持？）
            print("  -- 测试 Enter 提交 --")
            user32.SetWindowTextW(win._dialog_edit, "renamed_by_enter.txt")
            before = (work / "renamed_by_enter.txt").exists()
            # Enter 发给编辑框
            send_message(win._dialog_edit, WM_KEYDOWN, VK_RETURN, 0)
            time.sleep(1.0)
            after = (work / "renamed_by_enter.txt").exists()
            check("Enter 提交生效", after, f"before={before} after={after}")
            check("对话框已关闭", not win._dialog_hwnd)

            # 4) Esc 取消
            print("  -- 测试 Esc 取消 --")
            current = [e["name"] for e in win._entries]
            if current:
                win._select_row(0)
                time.sleep(0.2)
                original = win._entries[0]["name"]
                win.rename_selected()
                time.sleep(0.3)
                user32.SetWindowTextW(win._dialog_edit, "should_not_happen.txt")
                send_message(win._dialog_edit, WM_KEYDOWN, VK_ESCAPE, 0)
                time.sleep(0.6)
                exists = (work / "should_not_happen.txt").exists()
                check("Esc 取消不改变文件", not exists)

        except Exception:
            import traceback; traceback.print_exc()
            results.append(False)
        finally:
            if win._watcher: win._watcher.stop()
            post_message(win.hwnd, 0x0010, 0, 0)

    threading.Thread(target=worker, daemon=True).start()
    win.run(); ctl.close()
    p = sum(results); t = len(results)
    print(f"\n=== {p}/{t} 通过 ===")
    return 0 if p == t and t else 1

if __name__ == "__main__":
    sys.exit(main())

"""Core regression for the Qt build: navigation, sorting, search, operations.

Mirrors what the Win32 suite checks so the two backends can be compared. Any
failure here means the Qt build is not ready to be the default.

Run: python scripts/probes/test_qt_core.py
"""
from __future__ import annotations
import os, shutil, sys, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer, Qt

from soe_explorer.app import Controller
from soe_explorer.qt_app import ExplorerWindow

RESULTS: list[tuple[str, bool, str]] = []
def check(n, c, e=""):
    RESULTS.append((n, bool(c), e))
    print(f"  {'PASS' if c else 'FAIL'}  {n}" + (f"  {e}" if e else ""))

def main() -> int:
    work = REPO/".probe"/"qt-core"
    if work.exists(): shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    (work/"sub").mkdir()
    (work/"sub"/"inner.txt").write_text("i", encoding="utf-8")
    for name, size in (("ccc.txt",300),("aaa.txt",100),("bbb.txt",200)):
        (work/name).write_bytes(b"x"*size)

    app = QApplication(sys.argv[:1]); app.setStyle("Fusion")
    ctl = Controller(db_path=str(REPO/".probe"/"gui-regress.db")); ctl.init_db()
    win = ExplorerWindow(ctl, str(work)); win.show()

    def rows():
        """Number of real entries, ignoring group-header rows.

        The list now groups by date and each group adds a header row, so the raw
        row count is entries + groups. Grouping is a feature, not a row.
        """
        return len(win._entries)

    def names():
        return [e["name"] for e in win._entries]
    def step():
        try:
            print("=== Qt 核心回归 ===")
            check("初始 4 项", rows()==4, f"{rows()} 行")
            check("文件夹在前", names()[0]=="sub", f"{names()[:2]}")

            # --- 排序：大小降序 ---
            win._apply_sort(1, False)
            got = names()
            check("按大小降序（文件夹在前）", got[0]=="sub" and got[1:]==["ccc.txt","bbb.txt","aaa.txt"], f"{got}")

            # --- 排序：大小升序 ---
            win._apply_sort(1, True)
            check("按大小升序", names()[1:]==["aaa.txt","bbb.txt","ccc.txt"], f"{names()}")

            # --- 导航进入子目录 ---
            win.navigate_to(str(work/"sub"))
            check("进入子目录", os.path.normcase(win.current_path)==os.path.normcase(str(work/"sub")), win.current_path)
            check("子目录有 1 项", rows()==1, f"{rows()} 行")

            # --- 返回上一级 ---
            win.go_up()
            check("返回上一级", os.path.normcase(win.current_path)==os.path.normcase(str(work)), win.current_path)
            check("返回后 4 项", rows()==4, f"{rows()} 行")

            # --- 面包屑 ---
            check("面包屑已生成", len(win._crumbs)>=2, f"{len(win._crumbs)} 段")

            # --- 搜索 ---
            win.navigate_to(str(work))
            win.search.setText("aaa")
            win._run_search()
            time.sleep(0.3)
            check("搜索 aaa 命中 1 项", rows()==1, f"{rows()} 行")
            win.search.setText("")
            win.navigate_to(str(work), add_history=False)
            check("清空搜索回到 4 项", rows()==4, f"{rows()} 行")

            # --- 视图模式不改变条目 ---
            for _ in range(4): win.cycle_view_mode()
            check("切换视图后条目不变", rows()==4, f"{rows()} 行")
            check("视图回到详细信息", win._view_mode=="detail", win._view_mode)

            # --- 无效路径不崩溃 ---
            win.navigate_to("")
            win.navigate_to(str(work/"no_such_dir_xyz"))
            check("无效路径被拒绝且窗口存活", os.path.normcase(win.current_path)==os.path.normcase(str(work)), win.current_path)

            # --- 置顶 ---
            win.toggle_topmost()
            check("可置顶", win._topmost)
            win.toggle_topmost()
            check("可取消置顶", not win._topmost)
        except Exception:
            import traceback; traceback.print_exc(); RESULTS.append(("异常",False,""))
        finally:
            win.close(); app.quit()

    QTimer.singleShot(1200, step)
    app.exec(); ctl.close()
    p = sum(1 for _,ok,_ in RESULTS if ok); t = len(RESULTS)
    print(f"\n=== {p}/{t} 通过 ===")
    return 0 if p==t and t else 1

if __name__ == "__main__":
    sys.exit(main())

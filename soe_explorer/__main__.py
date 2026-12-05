"""Entry point: `python -m soe_explorer [path]`.

Why a module entry rather than a compiled exe: Smart App Control on this
machine blocks newly built .exe/.dll/.pyd files, but runs signed hosts
(python.exe) and plain scripts. Launching via `python -m soe_explorer` (usually
through run.cmd) is therefore the supported path.
"""

from __future__ import annotations

import argparse
import os
import sys
import traceback

from . import settings, theme
from .win32 import init_common_controls
from .app import Controller, default_db_path
from .ui import ExplorerWindow


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="soe_explorer", add_help=True)
    p.add_argument("path", nargs="?", default=None,
                   help="起始目录（默认用户主目录）")
    p.add_argument("--db", default=None, help="索引数据库路径")
    p.add_argument("--scan", action="store_true",
                   help="启动时扫描当前目录并建立索引")
    p.add_argument("--workers", type=int, default=None,
                   help="并行扫描进程数（默认 min(8, CPU 核数)）")
    p.add_argument("--headless-scan", default=None, metavar="ROOT",
                   help="不开窗口，只扫描指定目录并建立索引")
    p.add_argument("--dedupe", default=None, metavar="ROOT",
                   help="不开窗口，只查找指定目录下的重复文件")
    p.add_argument("--list-db", action="store_true",
                   help="打印数据库中的快照列表后退出")
    p.add_argument("--dark", action="store_true",
                   help="使用深色界面（实验性）")
    p.add_argument("--install-assoc", action="store_true",
                   help="接管文件夹双击打开（只写当前用户注册表，可撤销）")
    p.add_argument("--uninstall-assoc", action="store_true",
                   help="恢复系统默认文件夹打开方式")
    p.add_argument("--assoc-status", action="store_true",
                   help="查看当前文件夹关联状态")
    p.add_argument("--ui", choices=settings.VALID_BACKENDS, default=None,
                   help="本次使用的界面后端（win32 / qt），不写入设置")
    p.add_argument("--set-ui", choices=settings.VALID_BACKENDS, default=None,
                   metavar="BACKEND",
                   help="把界面后端写入设置并退出（win32 / qt）")
    p.add_argument("--reset-ui", action="store_true",
                   help="把界面后端恢复为默认的 win32（回滚用）")
    return p.parse_args(argv)


def run_headless_scan(root: str, db: str | None, workers: int | None) -> int:
    from .scanner import scan_parallel
    from .indexer import start_snapshot, upsert_entries, finish_snapshot

    ctl = Controller(db_path=db)
    ctl.init_db()
    try:
        print(f"扫描 {root} …")
        res = scan_parallel(root, workers=workers)
        print(f"  文件 {res.files:,}  目录 {res.dirs:,}  "
              f"大小 {res.total_bytes/1e9:.2f} GB  "
              f"{res.elapsed:.2f}s  {res.rate:,.0f} 文件/秒")
        if res.errors:
            print(f"  读取失败 {res.errors} 处，跳过重解析点 {res.reparse_skipped} 处")
        snap = start_snapshot(ctl.conn, root, "manual")
        n = upsert_entries(ctl.conn, res, scan_id=snap)
        finish_snapshot(ctl.conn, snap, res)
        print(f"  索引写入 {n:,} 行，快照 #{snap}")
        print(f"  数据库 {ctl.db_path}")
        return 0
    finally:
        ctl.close()


def run_headless_dedupe(root: str, db: str | None) -> int:
    from .dedupe import find_duplicates, persist_duplicates

    ctl = Controller(db_path=db)
    ctl.init_db()
    try:
        print(f"查找重复文件: {root}")
        groups = find_duplicates(ctl.conn, roots=[root])
        stored = persist_duplicates(ctl.conn, groups)
        wasted = sum(g.wasted for g in groups)
        print(f"  重复组 {len(groups):,}（已存 {stored:,}），可回收 {wasted:,} 字节 "
              f"({wasted/1e6:.1f} MB)")
        for g in groups[:20]:
            print(f"  [{g.size:>12,} B × {len(g.paths)}] 可省 {g.wasted:,} B")
            for p in g.paths[:5]:
                print(f"      {p}")
            if len(g.paths) > 5:
                print(f"      … 其余 {len(g.paths)-5} 个")
        return 0
    finally:
        ctl.close()


def run_list_db(db: str | None) -> int:
    ctl = Controller(db_path=db)
    ctl.init_db()
    try:
        rows = ctl.snapshots()
        print(f"数据库: {ctl.db_path}")
        print(f"{'ID':>5} {'触发':<10} {'状态':<8} {'文件':>10} {'目录':>8} {'大小':>14}  时间")
        for r in rows:
            import time as _t
            when = _t.strftime("%Y-%m-%d %H:%M:%S", _t.localtime(r["started_at"]))
            print(f"{r['id']:>5} {r['trigger']:<10} {r['status']:<8} "
                  f"{r['file_count']:>10,} {r['dir_count']:>8,} "
                  f"{r['total_bytes']:>14,}  {when}")
        return 0
    finally:
        ctl.close()


def run_assoc_status() -> int:
    from . import assoc
    st = assoc.status()
    print("启动器:", st["launcher"])
    print("已接管:", "是" if st["installed"] else "否")
    for cls, cmd in st["commands"].items():
        print(f"  {cls:10s} -> {cmd or '(系统默认)'}")
    return 0


def run_install_assoc() -> int:
    from . import assoc
    res = assoc.install()
    print("已注册为文件夹打开方式" if res.ok else "注册失败")
    for m in res.messages:
        print("  ", m)
    if res.backup_path:
        print("  备份:", res.backup_path)
    if res.ok:
        print()
        print("提示：双击文件夹将打开 SOE Explorer。")
        print("      要恢复系统默认，运行: soe-explorer.cmd --uninstall-assoc")
    return 0 if res.ok else 1


def run_uninstall_assoc() -> int:
    from . import assoc
    res = assoc.uninstall()
    for m in res.messages:
        print("  ", m)
    for k in res.changed_keys:
        print("  ", k)
    return 0 if res.ok else 1


def run_gui(args: argparse.Namespace) -> int:
    """Launch the requested UI backend.

    The backend is chosen by --ui, else the saved setting, else win32. Any
    failure in the Qt backend falls back to Win32 so the user is never left
    without a working window.
    """
    backend = args.ui or settings.get_backend()
    if backend == "qt":
        try:
            from .qt_app import run as run_qt
            return run_qt(args)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            print(f"Qt 界面启动失败（{type(exc).__name__}: {exc}），"
                  f"已回退到 Win32 界面", file=sys.stderr)
            # Fall through to the Win32 path rather than leaving the user stuck.
    return run_gui_win32(args)


def run_gui_win32(args: argparse.Namespace) -> int:
    # Order matters: DPI awareness and the visual-style activation context must
    # be established before the first window or common control is created.
    report = theme.apply_all(dark=getattr(args, "dark", False))
    if not report.get("visual_styles"):
        print("警告: 视觉样式未启用，界面将显示为经典样式", file=sys.stderr)

    if not init_common_controls():
        print("警告: 通用控件初始化失败，界面可能显示异常", file=sys.stderr)

    ctl = Controller(db_path=args.db)
    ctl.init_db()

    start = args.path or os.path.expanduser("~")
    win = ExplorerWindow(controller=ctl, start_path=start)
    ctl.window = win

    if not win.create():
        print("创建窗口失败", file=sys.stderr)
        ctl.close()
        return 1

    if args.scan:
        win._run_scan()

    try:
        return win.run()
    finally:
        ctl.close()


def main(argv: list[str] | None = None) -> int:
    args = parse_args(list(sys.argv[1:] if argv is None else argv))

    if args.headless_scan:
        return run_headless_scan(args.headless_scan, args.db, args.workers)
    if args.dedupe:
        return run_headless_dedupe(args.dedupe, args.db)
    if args.list_db:
        return run_list_db(args.db)
    if args.set_ui:
        ok = settings.set_backend(args.set_ui)
        print(f"界面后端已设为 {args.set_ui}" if ok else "设置失败")
        return 0 if ok else 1
    if args.reset_ui:
        ok = settings.set_backend(settings.DEFAULT_BACKEND)
        print(f"界面后端已恢复为 {settings.DEFAULT_BACKEND}（回滚完成）"
              if ok else "恢复失败")
        return 0 if ok else 1
    if args.assoc_status:
        return run_assoc_status()
    if args.install_assoc:
        return run_install_assoc()
    if args.uninstall_assoc:
        return run_uninstall_assoc()

    try:
        return run_gui(args)
    except Exception:
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())

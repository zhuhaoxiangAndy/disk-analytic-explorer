"""Test column sorting, hover highlight, and capture the result.

Sorting is driven through the real LVN_COLUMNCLICK notification the control
sends, and hover through the same hit-test path WM_MOUSEMOVE uses, so a pass
means the wiring works rather than just the helpers existing.

Run: python scripts/probes/test_sort_hover.py
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import os
import shutil
import struct
import sys
import threading
import time
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from soe_explorer import theme

theme.apply_all(dark=False)

from soe_explorer.win32 import (init_common_controls, post_message, user32,
                                send_message, NMLVCOLUMN, LVN_COLUMNCLICK)
from soe_explorer.app import Controller
from soe_explorer.ui import (ExplorerWindow, COL_NAME, COL_SIZE,
                             COL_MODIFIED, COL_KIND)

LVM_GETITEMCOUNT = 0x1004
RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, extra: str = "") -> None:
    RESULTS.append((name, bool(cond), extra))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  {extra}" if extra else ""))


def grab_window(hwnd: int, path: Path) -> None:
    """Screen-capture a window. PrintWindow does not draw ListView content."""
    g = ctypes.WinDLL("gdi32")

    class BIH(ctypes.Structure):
        _fields_ = [("s", w.DWORD), ("wd", ctypes.c_long), ("ht", ctypes.c_long),
                    ("pl", w.WORD), ("bc", w.WORD), ("cmp", w.DWORD),
                    ("sz", w.DWORD), ("xp", ctypes.c_long), ("yp", ctypes.c_long),
                    ("cu", w.DWORD), ("ci", w.DWORD)]

    g.CreateCompatibleDC.argtypes = [w.HDC]
    g.CreateCompatibleDC.restype = w.HDC
    g.CreateCompatibleBitmap.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int]
    g.CreateCompatibleBitmap.restype = w.HBITMAP
    g.SelectObject.argtypes = [w.HDC, w.HANDLE]
    g.SelectObject.restype = w.HANDLE
    g.BitBlt.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                         ctypes.c_int, w.HDC, ctypes.c_int, ctypes.c_int, w.DWORD]
    g.GetDIBits.argtypes = [w.HDC, w.HBITMAP, w.UINT, w.UINT, ctypes.c_void_p,
                            ctypes.c_void_p, w.UINT]
    g.GetDIBits.restype = ctypes.c_int
    g.DeleteObject.argtypes = [w.HANDLE]
    g.DeleteDC.argtypes = [w.HDC]
    user32.GetDC.restype = w.HDC
    user32.ReleaseDC.argtypes = [w.HWND, w.HDC]
    user32.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]

    r = w.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    W, H = r.right - r.left, r.bottom - r.top
    hs = user32.GetDC(None)
    hm = g.CreateCompatibleDC(hs)
    hb = g.CreateCompatibleBitmap(hs, W, H)
    g.SelectObject(hm, hb)
    g.BitBlt(hm, 0, 0, W, H, hs, r.left, r.top, 0x00CC0020)
    bi = BIH()
    bi.s = ctypes.sizeof(BIH)
    bi.wd = W
    bi.ht = -H
    bi.pl = 1
    bi.bc = 32
    buf = ctypes.create_string_buffer(W * H * 4)
    g.GetDIBits(hm, hb, 0, H, buf, ctypes.byref(bi), 0)
    g.DeleteObject(hb)
    g.DeleteDC(hm)
    user32.ReleaseDC(None, hs)

    raw = buf.raw
    rows = []
    for y in range(H):
        o = y * W * 4
        row = bytearray(W * 3)
        for x in range(W):
            row[x * 3] = raw[o + x * 4 + 2]
            row[x * 3 + 1] = raw[o + x * 4 + 1]
            row[x * 3 + 2] = raw[o + x * 4]
        rows.append(bytes(row))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    signature = bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])
    png = (signature + chunk(b"IHDR", ihdr)
           + chunk(b"IDAT", zlib.compress(b"".join(b"\x00" + r2 for r2 in rows), 6))
           + chunk(b"IEND", b""))
    path.write_bytes(png)


def main() -> int:
    if not init_common_controls():
        return 1

    work = REPO / ".probe" / "sortwork"
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    for name, size in (("ccc.txt", 300), ("aaa.txt", 100), ("bbb.txt", 200)):
        (work / name).write_bytes(b"x" * size)
    # Give the folders distinct sizes so a size sort is meaningful.
    (work / "zdir").mkdir()
    (work / "adir").mkdir()
    (work / "zdir" / "big.txt").write_bytes(b"x" * 5000)
    (work / "adir" / "small.txt").write_bytes(b"x" * 100)

    # Index first: folder sizes come from the index, not from scandir.
    from soe_explorer.scanner import scan_dir_tree
    from soe_explorer.indexer import (start_snapshot, upsert_entries,
                                     finish_snapshot)
    ctl = Controller(db_path=str(REPO / ".probe" / "sortidx.db"))
    ctl.init_db()
    res = scan_dir_tree(str(work))
    snap = start_snapshot(ctl.conn, str(work), "test")
    upsert_entries(ctl.conn, res, snap)
    finish_snapshot(ctl.conn, snap, res)

    win = ExplorerWindow(controller=ctl, start_path=str(work))
    ctl.window = win
    if not win.create():
        return 1
    user32.ShowWindow(win.hwnd, 5)
    user32.UpdateWindow(win.hwnd)

    def names() -> list[str]:
        return [e["name"] for e in win._entries]

    def click_column(col: int) -> None:
        info = NMLVCOLUMN()
        info.hdr.hwndFrom = win.hwnd_list
        info.hdr.idFrom = 1002
        info.hdr.code = LVN_COLUMNCLICK
        info.iSubItem = col
        send_message(win.hwnd, 0x004E, 0, ctypes.byref(info))
        time.sleep(0.25)

    def worker() -> None:
        try:
            time.sleep(1.5)
            print("=== 排序与悬停测试 ===")
            check("初始 5 项", len(names()) == 5, f"{names()}")

            click_column(COL_NAME)
            check("点名称列升序",
                  names() == ["adir", "zdir", "aaa.txt", "bbb.txt", "ccc.txt"],
                  f"{names()}")

            click_column(COL_NAME)
            check("再点名称列变降序",
                  names() == ["zdir", "adir", "ccc.txt", "bbb.txt", "aaa.txt"],
                  f"{names()}")

            click_column(COL_SIZE)
            by_size = [e for e in win._entries]
            folders = [e for e in by_size if e["is_dir"]]
            files = [e for e in by_size if not e["is_dir"]]
            check("大小排序：文件夹按大小降序",
                  len(folders) == 2 and folders[0]["size"] >= folders[1]["size"],
                  f"{(folders[0]['name'], folders[0]['size'])} "
                  f"{(folders[1]['name'], folders[1]['size'])}")
            check("大小排序：文件按大小降序",
                  [e["name"] for e in files] == ["ccc.txt", "bbb.txt", "aaa.txt"],
                  f"{[e['name'] for e in files]}")
            check("文件夹仍排在文件之前",
                  all(e["is_dir"] for e in by_size[:2]), f"{names()[:2]}")

            click_column(COL_SIZE)
            files2 = [e for e in win._entries if not e["is_dir"]]
            check("再点大小列变升序",
                  [e["name"] for e in files2] == ["aaa.txt", "bbb.txt", "ccc.txt"],
                  f"{[e['name'] for e in files2]}")

            click_column(COL_KIND)
            check("点类型列可用", len(names()) == 5, f"{names()}")

            # Hover: same hit-test path WM_MOUSEMOVE uses.
            win._hot_row = -1
            found = False
            for row_y in (20, 45, 70, 95, 120):
                win._update_hot_row(win.hwnd_list, (row_y << 16) | 120)
                if win._hot_row >= 0:
                    found = True
                    break
            check("鼠标移动可识别悬停行", found, f"hot_row={win._hot_row}")

            win._update_hot_row(win.hwnd_list, (2000 << 16) | 50)
            check("移出列表后取消高亮", win._hot_row == -1, f"hot_row={win._hot_row}")

            # Restore a hover row and capture, so the highlight is visible.
            for row_y in (45, 70, 95):
                win._update_hot_row(win.hwnd_list, (row_y << 16) | 120)
                if win._hot_row >= 0:
                    break
            time.sleep(0.5)
            out = REPO / ".probe" / "hover-sorted.png"
            grab_window(win.hwnd, out)
            check("已保存截图", out.exists(), str(out))

            count = int(user32.SendMessageW(win.hwnd_list, LVM_GETITEMCOUNT,
                                            None, None) or 0)
            check("排序后 ListView 条数不变", count == 5, f"{count}")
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

"""File operations: copy, move, rename, new folder, and recycle.

Why SHFileOperationW instead of IFileOperation
----------------------------------------------
IFileOperation is the modern API, but it is a COM interface with ~20 vtable
slots. Driving it through raw ctypes means hand-decoding the vtable order, and
getting one index wrong does not raise an error: it jumps into the wrong
function and kills the process (observed: "access violation reading 0x40").
comtypes cannot help here because shell32's type library does not expose
IFileOperation on this machine.

SHFileOperationW is a plain exported function with a documented struct. It
provides the same user-visible behaviour that matters here:

  * a progress dialog with cancel
  * conflict prompts
  * recycle bin support via FOF_ALLOWUNDO
  * undo recorded by the shell

Deletion policy
---------------
`delete()` always sends items to the recycle bin (FOF_ALLOWUNDO). There is
deliberately no permanent-delete path: the machine's policy forbids
irreversible deletion, and a recycle-bin-only delete is the safer default for a
file manager anyway.

Threading
---------
`run_async` performs the work on a worker thread so a large copy never freezes
the window. SHFileOperationW shows its own modal progress dialog, which is why
it is safe to call off the UI thread.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import os
import threading
from dataclasses import dataclass, field
from typing import Callable, Sequence

shell32 = ctypes.WinDLL("shell32", use_last_error=True)

# Operations
FO_COPY = 0x0002
FO_DELETE = 0x0003
FO_MOVE = 0x0001
FO_RENAME = 0x0004

# Flags
FOF_MULTIDESTFILES = 0x0001
FOF_CONFIRMMOUSE = 0x0002
FOF_SILENT = 0x0004
FOF_RENAMEONCOLLISION = 0x0008
FOF_NOCONFIRMATION = 0x0010
FOF_WANTMAPPINGHANDLE = 0x0020
FOF_ALLOWUNDO = 0x0040
FOF_FILESONLY = 0x0080
FOF_SIMPLEPROGRESS = 0x0100
FOF_NOCONFIRMMKDIR = 0x0200
FOF_NOERRORUI = 0x0400
FOF_NOCOPYSECURITYATTRIBS = 0x0800
FOF_NORECURSION = 0x1000
FOF_NO_CONNECTED_ELEMENTS = 0x2000
FOF_WANTNUKEWARNING = 0x4000
FOF_NORECURSEREPARSE = 0x8000

# Progress dialog: show it, but allow cancellation.
#
# FOF_RENAMEONCOLLISION matters for the common "paste into the same folder"
# case: without it the shell raises a conflict dialog, which in a file manager
# reads as "nothing happened" (or a cancellation). With it, the copy lands as
# "name - 副本.ext" exactly like Explorer does.
PROGRESS_FLAGS = (FOF_ALLOWUNDO | FOF_NOCONFIRMMKDIR | FOF_WANTNUKEWARNING
                  | FOF_RENAMEONCOLLISION)


class SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ("hwnd", w.HWND),
        ("wFunc", w.UINT),
        ("pFrom", w.LPCWSTR),
        ("pTo", w.LPCWSTR),
        ("fFlags", w.WORD),
        ("fAnyOperationsAborted", w.BOOL),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", w.LPCWSTR),
    ]


shell32.SHFileOperationW.argtypes = [ctypes.POINTER(SHFILEOPSTRUCTW)]
shell32.SHFileOperationW.restype = ctypes.c_int


def _double_null(paths: Sequence[str]) -> str:
    """Build the double-NUL-terminated list SHFileOperationW expects."""
    return "\0".join(paths) + "\0\0"


@dataclass
class OperationResult:
    ok: bool
    action: str
    detail: str = ""
    paths: list[str] = field(default_factory=list)
    aborted: bool = False

    def message(self) -> str:
        if self.aborted:
            return f"{self.action}已取消"
        if self.ok:
            return f"{self.action}完成" + (f"：{self.detail}" if self.detail else "")
        return f"{self.action}失败" + (f"：{self.detail}" if self.detail else "")


def _run(func: int, from_paths: Sequence[str], to_paths: Sequence[str] | None,
         action: str, owner_hwnd: int | None = None,
         flags: int = PROGRESS_FLAGS) -> OperationResult:
    """Execute one shell operation and translate the result."""
    if not from_paths:
        return OperationResult(False, action, "没有选中任何项目")

    op = SHFILEOPSTRUCTW()
    op.hwnd = w.HWND(owner_hwnd) if owner_hwnd else None
    op.wFunc = func
    op.pFrom = _double_null(from_paths)
    op.pTo = _double_null(to_paths) if to_paths else None
    op.fFlags = flags
    op.fAnyOperationsAborted = False
    op.hNameMappings = None
    op.lpszProgressTitle = action

    try:
        rc = shell32.SHFileOperationW(ctypes.byref(op))
    except Exception as exc:
        return OperationResult(False, action, str(exc), list(from_paths))

    aborted = bool(op.fAnyOperationsAborted)
    if rc != 0:
        # Documented error codes worth naming, rather than a bare number.
        reasons = {
            0x71: "目标路径过长",
            0x72: "需要更高权限",
            0x74: "目标文件夹不存在",
            0x78: "拒绝访问",
            0x7C: "路径无效",
            0x7E: "源文件不存在",
            0x81: "目标已存在",
            0x82: "无法创建目标",
            0x83: "用户取消",
            0x84: "源路径无效",
            0x85: "目标为源路径的子目录",
            0x10000: "磁盘已满",
        }
        reason = reasons.get(rc, f"错误码 0x{rc & 0xFFFF:04X}")
        return OperationResult(False, action, reason, list(from_paths), aborted)

    if aborted:
        return OperationResult(True, action, "部分或全部被取消",
                               list(from_paths), True)

    detail = f"{len(from_paths)} 项"
    if to_paths:
        detail += f" -> {to_paths[0]}"
    return OperationResult(True, action, detail, list(from_paths))


# ---- public API ----

def copy_items(paths: Sequence[str], dst_dir: str,
               owner_hwnd: int | None = None) -> OperationResult:
    return _run(FO_COPY, paths, [dst_dir], "复制", owner_hwnd)


def move_items(paths: Sequence[str], dst_dir: str,
               owner_hwnd: int | None = None) -> OperationResult:
    return _run(FO_MOVE, paths, [dst_dir], "移动", owner_hwnd)


# SHFileOperationW misbehaves on very long paths: depending on the directory
# structure it can block indefinitely waiting on a hidden prompt, which freezes
# the whole app. Adding the \ extended-length prefix does not help (returns
# 124 DE_INVALIDFILES).
#
# send2trash was evaluated as an alternative and rejected: for long paths it
# deletes permanently without adding anything to the recycle bin, silently
# violating the "delete must be recoverable" rule.
#
# Measured here: 325 characters still works, but a deep tree at 320 hung. Since
# a hang freezes the UI, the limit is set with margin at 300 rather than at the
# best observed value.
MAX_SAFE_DELETE_PATH = 300


def _too_long_for_delete(paths: Sequence[str]) -> list[str]:
    return [p for p in paths if len(p) > MAX_SAFE_DELETE_PATH]


def delete_items(paths: Sequence[str], owner_hwnd: int | None = None) -> OperationResult:
    """Send items to the recycle bin.

    FOF_ALLOWUNDO is always set, so this never deletes permanently. Paths longer
    than MAX_SAFE_DELETE_PATH are refused outright: the shell API either hangs or
    fails there, and the only working alternative deletes permanently, which is
    not acceptable for something the user expects to be undoable.
    """
    blocked = _too_long_for_delete(paths)
    if blocked:
        first = blocked[0]
        return OperationResult(
            False, "移至回收站",
            f"{len(blocked)} 项的路径超过 {MAX_SAFE_DELETE_PATH} 字符，"
            f"系统接口在这个长度无法安全放入回收站，已中止以免永久删除。"
            f"示例：…{first[-60:]}",
            list(paths))
    return _run(FO_DELETE, paths, None, "移至回收站", owner_hwnd)


def rename_item(path: str, new_name: str,
                owner_hwnd: int | None = None) -> OperationResult:
    """Rename one item, keeping it in the same directory.

    SHFileOperationW's FO_RENAME needs the full destination path, so the new
    name is joined to the parent directory after validating it.
    """
    parent = os.path.dirname(path)
    target = os.path.join(parent, new_name)
    if os.path.normcase(target) == os.path.normcase(path):
        return OperationResult(True, "重命名", "名称未改变", [path])
    if os.path.exists(target):
        return OperationResult(False, "重命名", "同名项目已存在", [path])
    return _run(FO_RENAME, [path], [target], "重命名", owner_hwnd)


def make_folder(parent: str, name: str,
                owner_hwnd: int | None = None) -> OperationResult:
    """Create a directory, refusing to overwrite an existing one."""
    target = os.path.join(parent, name)
    if os.path.exists(target):
        return OperationResult(False, "新建文件夹", "同名项目已存在", [target])
    try:
        os.makedirs(target)
        return OperationResult(True, "新建文件夹", name, [target])
    except OSError as exc:
        return OperationResult(False, "新建文件夹", str(exc), [target])


def run_async(fn: Callable[..., OperationResult], *args,
              on_done: Callable[[OperationResult], None] | None = None,
              **kwargs) -> threading.Thread:
    """Run an operation off the UI thread and report the outcome."""
    def worker() -> None:
        result = fn(*args, **kwargs)
        if on_done is not None:
            try:
                on_done(result)
            except Exception:
                pass

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    return t

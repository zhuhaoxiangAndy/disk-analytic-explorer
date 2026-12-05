"""Live directory watching via ReadDirectoryChangesW.

Why this and not the USN journal
-------------------------------
The USN journal is the right tool for catching up after the app was closed, but
reading it needs administrator rights on C: and D: on this machine. Directory
notifications need no elevation, fire within milliseconds, and are enough for
"update the view I am looking at right now".

What it reports
---------------
Coalesced change notifications for one directory subtree. We only care that
*something* changed, then recompute the affected rows, so the specific action
(file added vs renamed) does not need to be interpreted precisely.

Threading
---------
Watching blocks on a synchronous call, so it runs on a daemon thread. It never
touches Win32 controls: it hands results back through a plain Python queue that
the UI thread drains on a timer, because controls may only be touched from the
thread that created them.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import os
import threading
import time
from dataclasses import dataclass, field

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

FILE_LIST_DIRECTORY = 0x0001
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
FILE_SHARE_DELETE = 0x00000004
OPEN_EXISTING = 3
FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
FILE_FLAG_OVERLAPPED = 0x40000000

# Notify filters
FILE_NOTIFY_CHANGE_FILE_NAME = 0x00000001
FILE_NOTIFY_CHANGE_DIR_NAME = 0x00000002
FILE_NOTIFY_CHANGE_ATTRIBUTES = 0x00000004
FILE_NOTIFY_CHANGE_SIZE = 0x00000008
FILE_NOTIFY_CHANGE_LAST_WRITE = 0x00000010
FILE_NOTIFY_CHANGE_CREATION = 0x00000040

WATCH_FILTER = (FILE_NOTIFY_CHANGE_FILE_NAME | FILE_NOTIFY_CHANGE_DIR_NAME
                | FILE_NOTIFY_CHANGE_SIZE | FILE_NOTIFY_CHANGE_LAST_WRITE
                | FILE_NOTIFY_CHANGE_CREATION)

# Actions in FILE_NOTIFY_INFORMATION
ACTION_ADDED = 1
ACTION_REMOVED = 2
ACTION_MODIFIED = 3
ACTION_RENAMED_OLD_NAME = 4
ACTION_RENAMED_NEW_NAME = 5

INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

kernel32.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p,
                                 w.DWORD, w.DWORD, w.HANDLE]
kernel32.CreateFileW.restype = w.HANDLE
kernel32.ReadDirectoryChangesW.argtypes = [
    w.HANDLE, ctypes.c_void_p, w.DWORD, w.BOOL, w.DWORD,
    ctypes.POINTER(w.DWORD), ctypes.c_void_p, ctypes.c_void_p,
]
kernel32.ReadDirectoryChangesW.restype = w.BOOL
kernel32.CloseHandle.argtypes = [w.HANDLE]

# Cancelling the pending ReadDirectoryChangesW is what actually unblocks the
# watcher thread. Closing the handle alone can leave the synchronous call
# waiting forever, which hangs shutdown.
if hasattr(kernel32, "CancelIoEx"):
    kernel32.CancelIoEx.argtypes = [w.HANDLE, ctypes.c_void_p]
    kernel32.CancelIoEx.restype = w.BOOL


@dataclass
class Change:
    action: int = 0
    name: str = ""

    @property
    def label(self) -> str:
        return {
            ACTION_ADDED: "新增",
            ACTION_REMOVED: "删除",
            ACTION_MODIFIED: "修改",
            ACTION_RENAMED_OLD_NAME: "改名(旧)",
            ACTION_RENAMED_NEW_NAME: "改名(新)",
        }.get(self.action, "变化")


class DirectoryWatcher:
    """Watch one directory subtree and report changes through a queue."""

    def __init__(self, buffer_size: int = 32 * 1024):
        self.buffer_size = buffer_size
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._handle = None
        self._path = ""
        self._lock = threading.Lock()
        self.changes: list[Change] = []
        self.last_change_at: float = 0.0
        self.error: str = ""

    # ---------- lifecycle ----------
    def start(self, path: str) -> bool:
        """Begin watching `path` (replacing any previous watch)."""
        self.stop()
        if not os.path.isdir(path):
            self.error = f"不是目录: {path}"
            return False

        handle = kernel32.CreateFileW(
            path, FILE_LIST_DIRECTORY,
            FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
            None, OPEN_EXISTING,
            FILE_FLAG_BACKUP_SEMANTICS,     # required for directories
            None,
        )
        if handle in (INVALID_HANDLE_VALUE, None, 0):
            self.error = f"无法打开目录进行监听 (err={ctypes.get_last_error()})"
            return False

        self._handle = handle
        self._path = path
        self._stop.clear()
        self.error = ""
        with self._lock:
            self.changes.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        """Stop watching and make sure the worker thread really exits.

        ReadDirectoryChangesW blocks until something changes, so the thread only
        wakes when the pending I/O is cancelled. Closing the handle without
        cancelling first can leave the call pending, and then join() waits
        forever, hanging application shutdown.
        """
        self._stop.set()
        h = self._handle
        if h is not None:
            try:
                kernel32.CancelIoEx(h, None)
            except Exception:
                pass
        t = self._thread
        if t is not None and t.is_alive():
            t.join(timeout=3.0)
            if t.is_alive():
                # Last resort: the handle close below will fail the call.
                self.error = "监听线程未能及时退出"
        self._thread = None
        self._handle = None
        if h is not None:
            try:
                kernel32.CloseHandle(h)
            except Exception:
                pass

    # ---------- worker ----------
    def _run(self) -> None:
        buf = ctypes.create_string_buffer(self.buffer_size)
        returned = w.DWORD(0)
        while not self._stop.is_set():
            ok = kernel32.ReadDirectoryChangesW(
                self._handle, buf, self.buffer_size, True,     # watch subtree
                WATCH_FILTER, ctypes.byref(returned), None, None,
            )
            if not ok or self._stop.is_set():
                if not self._stop.is_set():
                    self.error = f"监听中断 (err={ctypes.get_last_error()})"
                break
            if returned.value == 0:
                continue
            for ch in self._parse(buf.raw[:returned.value]):
                with self._lock:
                    self.changes.append(ch)
                self.last_change_at = time.time()

    def _parse(self, raw: bytes) -> list[Change]:
        """Decode the FILE_NOTIFY_INFORMATION chain in the buffer."""
        out: list[Change] = []
        offset = 0
        while offset + 12 <= len(raw):
            next_off = int.from_bytes(raw[offset:offset + 4], "little")
            action = int.from_bytes(raw[offset + 4:offset + 8], "little")
            name_len = int.from_bytes(raw[offset + 8:offset + 12], "little")
            name = raw[offset + 12:offset + 12 + name_len].decode(
                "utf-16-le", errors="replace")
            out.append(Change(action=action, name=name))
            if next_off == 0:
                break
            offset += next_off
        return out

    # ---------- consumer side ----------
    def drain(self) -> list[Change]:
        """Take and clear the pending changes (call from the UI thread)."""
        with self._lock:
            got, self.changes = self.changes, []
        return got

    @property
    def watching(self) -> str:
        return self._path if self._thread is not None and self._thread.is_alive() else ""

    def summary(self) -> str:
        if self.error:
            return f"监听失败：{self.error}"
        if not self.watching:
            return "未监听"
        return f"实时监听中：{self._path}"

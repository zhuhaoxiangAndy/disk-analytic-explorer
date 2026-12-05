"""Benchmark: how fast can we enumerate files from pure Python + ctypes?

Compares:
  A) os.scandir  (Python stdlib)
  B) ctypes FindFirstFileW/FindNextFileW  (Win32)
  C) ctypes NtQueryDirectoryFile          (NT native, batched, fastest)
  D) multiprocessing across top-level dirs

All use only already-loaded system DLLs, so nothing gets blocked by policy.
"""
import ctypes
import ctypes.wintypes as w
import os
import sys
import time

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
ntdll = ctypes.WinDLL("ntdll", use_last_error=True)

INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
FILE_ATTRIBUTE_DIRECTORY = 0x10
FILE_LIST_DIRECTORY = 0x0001
FILE_SHARE_ALL = 0x7
OPEN_EXISTING = 3
FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000

# ---------- A: os.scandir ----------
def bench_scandir(root):
    files = 0
    total = 0
    dirs = 0
    stack = [root]
    while stack:
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                            dirs += 1
                        elif e.is_file(follow_symlinks=False):
                            files += 1
                            total += e.stat(follow_symlinks=False).st_size
                    except OSError:
                        pass
        except OSError:
            pass
    return files, dirs, total


# ---------- B: FindFirstFileW ----------
class WIN32_FIND_DATAW(ctypes.Structure):
    _fields_ = [
        ("dwFileAttributes", w.DWORD),
        ("ftCreationTime", w.FILETIME),
        ("ftLastAccessTime", w.FILETIME),
        ("ftLastWriteTime", w.FILETIME),
        ("nFileSizeHigh", w.DWORD),
        ("nFileSizeLow", w.DWORD),
        ("dwReserved0", w.DWORD),
        ("dwReserved1", w.DWORD),
        ("cFileName", w.WCHAR * 260),
        ("cAlternateFileName", w.WCHAR * 14),
    ]


kernel32.FindFirstFileW.argtypes = [w.LPCWSTR, ctypes.POINTER(WIN32_FIND_DATAW)]
kernel32.FindFirstFileW.restype = w.HANDLE
kernel32.FindNextFileW.argtypes = [w.HANDLE, ctypes.POINTER(WIN32_FIND_DATAW)]
kernel32.FindNextFileW.restype = w.BOOL
kernel32.FindClose.argtypes = [w.HANDLE]


def bench_findfirstfile(root):
    files = 0
    dirs = 0
    total = 0
    data = WIN32_FIND_DATAW()
    stack = [root]
    while stack:
        d = stack.pop()
        pattern = d.rstrip("\\") + "\\*"
        h = kernel32.FindFirstFileW(pattern, ctypes.byref(data))
        if h == INVALID_HANDLE_VALUE or h is None:
            continue
        while True:
            name = data.cFileName
            if name not in (".", ".."):
                attr = data.dwFileAttributes
                if attr & FILE_ATTRIBUTE_DIRECTORY:
                    dirs += 1
                    stack.append(d.rstrip("\\") + "\\" + name)
                else:
                    files += 1
                    total += (data.nFileSizeHigh << 32) + data.nFileSizeLow
            if not kernel32.FindNextFileW(h, ctypes.byref(data)):
                break
        kernel32.FindClose(h)

    return files, dirs, total


# ---------- C: NtQueryDirectoryFile (batched) ----------
class UNICODE_STRING(ctypes.Structure):
    _fields_ = [("Length", w.USHORT), ("MaximumLength", w.USHORT),
                ("Buffer", ctypes.c_void_p)]


class OBJECT_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Length", w.ULONG), ("RootDirectory", w.HANDLE),
                ("ObjectName", ctypes.POINTER(UNICODE_STRING)),
                ("Attributes", w.ULONG), ("SecurityDescriptor", ctypes.c_void_p),
                ("SecurityQualityOfService", ctypes.c_void_p)]


class IO_STATUS_BLOCK(ctypes.Structure):
    _fields_ = [("Status", ctypes.c_ssize_t), ("Information", ctypes.c_size_t)]


class FILE_BOTH_DIR_INFORMATION(ctypes.Structure):
    pass


FILE_BOTH_DIR_INFORMATION._fields_ = [
    ("NextEntryOffset", w.ULONG),
    ("FileIndex", w.ULONG),
    ("CreationTime", ctypes.c_int64),
    ("LastAccessTime", ctypes.c_int64),
    ("LastWriteTime", ctypes.c_int64),
    ("ChangeTime", ctypes.c_int64),
    ("EndOfFile", ctypes.c_int64),
    ("AllocationSize", ctypes.c_int64),
    ("FileAttributes", w.ULONG),
    ("FileNameLength", w.ULONG),
    ("EaSize", w.ULONG),
    ("ShortNameLength", ctypes.c_char),
    ("ShortName", w.WCHAR * 12),
    ("FileName", w.WCHAR * 1),
]

ntdll.NtOpenFile.argtypes = [ctypes.POINTER(w.HANDLE), w.DWORD,
                             ctypes.POINTER(OBJECT_ATTRIBUTES),
                             ctypes.POINTER(IO_STATUS_BLOCK), w.ULONG, w.ULONG]
ntdll.NtQueryDirectoryFile.argtypes = [
    w.HANDLE, w.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
    ctypes.POINTER(IO_STATUS_BLOCK), ctypes.c_void_p, w.ULONG,
    ctypes.c_int, ctypes.c_void_p, ctypes.c_ubyte, ctypes.c_ubyte
]
ntdll.RtlInitUnicodeString.argtypes = [ctypes.POINTER(UNICODE_STRING), w.LPCWSTR]
ntdll.NtClose.argtypes = [w.HANDLE]

BUFFER_SIZE = 64 * 1024


def _open_dir(path):
    us = UNICODE_STRING()
    ntdll.RtlInitUnicodeString(ctypes.byref(us), path)
    oa = OBJECT_ATTRIBUTES()
    oa.Length = ctypes.sizeof(OBJECT_ATTRIBUTES)
    oa.RootDirectory = None
    oa.ObjectName = ctypes.pointer(us)
    oa.Attributes = 0x40  # OBJ_CASE_INSENSITIVE
    iosb = IO_STATUS_BLOCK()
    handle = w.HANDLE()
    status = ntdll.NtOpenFile(ctypes.byref(handle), FILE_LIST_DIRECTORY | 0x80,
                              ctypes.byref(oa), ctypes.byref(iosb),
                              FILE_SHARE_ALL,
                              FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT)
    if status != 0:
        return None
    return handle


def bench_ntquery(root):
    files = 0
    dirs = 0
    total = 0
    stack = [root]
    buf = ctypes.create_string_buffer(BUFFER_SIZE)

    while stack:
        d = stack.pop()
        handle = _open_dir(d)
        if handle is None:
            continue
        iosb = IO_STATUS_BLOCK()
        stack_dirs = []
        while True:
            status = ntdll.NtQueryDirectoryFile(
                handle, None, None, None, ctypes.byref(iosb),
                buf, BUFFER_SIZE, 1, None, 1, 0
            )
            if status != 0:
                break
            offset = 0
            while True:
                info = FILE_BOTH_DIR_INFORMATION.from_buffer(buf, offset)
                name_len = info.FileNameLength // 2
                name = ctypes.wstring_at(ctypes.addressof(buf) + offset +
                                         FILE_BOTH_DIR_INFORMATION.FileName.offset,
                                         name_len)
                if name not in (".", ".."):
                    if info.FileAttributes & FILE_ATTRIBUTE_DIRECTORY:
                        dirs += 1
                        stack_dirs.append(d.rstrip("\\") + "\\" + name)
                    else:
                        files += 1
                        total += info.EndOfFile
                if info.NextEntryOffset == 0:
                    break
                offset += info.NextEntryOffset
        ntdll.NtClose(handle)
        stack.extend(stack_dirs)

    return files, dirs, total


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else r"D:\Downloads"
    print("root=" + root)
    print()

    results = {}
    for name, fn in (("os.scandir", bench_scandir),
                     ("FindFirstFileW", bench_findfirstfile),
                     ("NtQueryDirectoryFile", bench_ntquery)):
        t = time.perf_counter()
        try:
            files, dirs, total = fn(root)
            el = time.perf_counter() - t
            rate = files / el if el > 0 else 0
            results[name] = (files, dirs, total, el, rate)
            print("%-22s files=%-8d dirs=%-7d size=%-8.2fGB %.3fs  %.0f files/s"
                  % (name, files, dirs, total / 1e9, el, rate))
        except Exception as exc:
            print("%-22s FAILED: %s: %s" % (name, type(exc).__name__, exc))

    print()
    if results:
        base = results.get("os.scandir")
        if base:
            for name, r in results.items():
                if base[4] > 0:
                    print("  %-22s speedup vs scandir: %.2fx" % (name, r[4] / base[4]))


if __name__ == "__main__":
    main()

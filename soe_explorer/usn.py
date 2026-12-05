"""Real-time change detection using the NTFS USN change journal.

Why the journal and not directory notifications
----------------------------------------------
ReadDirectoryChangesW (`FindFirstChangeNotification`) is a doorbell: it only
fires while the process is running, its buffer overflows silently, and it
cannot tell you what happened while the program was closed.

The USN journal is a kernel-side ledger. It records every change with a
monotonically increasing USN, so after a restart we can ask "what happened
since USN X?" and catch up in seconds without rescanning.

Permissions: opening the volume handle needs administrator rights on C: and D:
on this machine; E: is readable unelevated. We degrade gracefully: if the
volume cannot be opened, callers fall back to a full directory rescan of the
affected subtree only.

This module only uses ctypes against already-loaded system DLLs (kernel32),
so it is not blocked by Smart App Control.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import os
import struct
import time
from dataclasses import dataclass, field

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

GENERIC_READ = 0x80000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
FILE_SHARE_ALL = FILE_SHARE_READ | FILE_SHARE_WRITE
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

FSCTL_QUERY_USN_JOURNAL = 0x000900F4
FSCTL_READ_USN_JOURNAL = 0x000900BB

# USN record versions
USN_RECORD_V2 = 2
USN_REASON_MASK = 0xFFFFFFFF

# Reasons that mean "this entry changed in a way we care about"
REASON_FILE_CREATE = 0x00000100
REASON_FILE_DELETE = 0x00000200
REASON_DATA_OVERWRITE = 0x00000001
REASON_DATA_EXTEND = 0x00000002
REASON_DATA_TRUNCATION = 0x00000004
REASON_RENAME_OLD_NAME = 0x00001000
REASON_RENAME_NEW_NAME = 0x00002000
REASON_FILE_CREATE_HARD_LINK = 0x00008000
REASON_FILE_DELETE_HARD_LINK = 0x00010000
# Set when the handle that made the change was closed. This is what lets us
# react to "file finished being written" rather than every intermediate write.
REASON_CLOSE = 0x80000000

# Reasons that change a file's size or existence, i.e. what directory totals
# depend on.
SIZE_AFFECTING = (
    REASON_DATA_OVERWRITE | REASON_DATA_EXTEND | REASON_DATA_TRUNCATION
    | REASON_FILE_CREATE | REASON_FILE_DELETE
    | REASON_FILE_CREATE_HARD_LINK | REASON_FILE_DELETE_HARD_LINK
)


class READ_USN_JOURNAL_DATA_V0(ctypes.Structure):
    """Input structure for FSCTL_READ_USN_JOURNAL.

    Field order and natural alignment matter: a packed struct yields
    ERROR_INVALID_PARAMETER (87) from the ioctl. Verified working with
    sizeof == 48 on x64.
    """

    _fields_ = [
        ("StartUsn", ctypes.c_longlong),
        ("ReasonMask", w.DWORD),
        ("ReturnOnlyOnClose", w.DWORD),
        ("Timeout", ctypes.c_ulonglong),
        ("BytesToWaitFor", ctypes.c_ulonglong),
        ("UsnJournalID", ctypes.c_ulonglong),
        ("MinMajorVersion", w.WORD),
        ("MaxMajorVersion", w.WORD),
    ]

kernel32.CreateFileW.argtypes = [
    w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE,
]
kernel32.CreateFileW.restype = w.HANDLE
kernel32.DeviceIoControl.argtypes = [
    w.HANDLE, w.DWORD, ctypes.c_void_p, w.DWORD,
    ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD), ctypes.c_void_p,
]
kernel32.DeviceIoControl.restype = w.BOOL
kernel32.CloseHandle.argtypes = [w.HANDLE]
kernel32.GetVolumeInformationW.argtypes = [
    w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.POINTER(w.DWORD),
    ctypes.POINTER(w.DWORD), ctypes.POINTER(w.DWORD), w.LPCWSTR, w.DWORD,
]


class USN_JOURNAL_DATA_V0(ctypes.Structure):
    _fields_ = [
        ("UsnJournalID", ctypes.c_ulonglong),
        ("FirstUsn", ctypes.c_longlong),
        ("NextUsn", ctypes.c_longlong),
        ("LowestValidUsn", ctypes.c_longlong),
        ("MaxUsn", ctypes.c_longlong),
        ("MaximumSize", ctypes.c_ulonglong),
        ("AllocationDelta", ctypes.c_ulonglong),
    ]


class USN_RECORD_V2_HEADER(ctypes.Structure):
    _fields_ = [
        ("RecordLength", w.DWORD),
        ("MajorVersion", w.WORD),
        ("MinorVersion", w.WORD),
        ("FileReferenceNumber", ctypes.c_ulonglong),
        ("ParentFileReferenceNumber", ctypes.c_ulonglong),
        ("Usn", ctypes.c_longlong),
        ("TimeStamp", ctypes.c_longlong),
        ("Reason", w.DWORD),
        ("SourceInfo", w.DWORD),
        ("SecurityId", w.DWORD),
        ("FileAttributes", w.DWORD),
        ("FileNameLength", w.WORD),
        ("FileNameOffset", w.WORD),
    ]


@dataclass
class JournalState:
    volume: str
    journal_id: int
    first_usn: int
    next_usn: int


@dataclass
class UsnChange:
    usn: int
    reason: int
    file_name: str
    file_ref: int
    parent_ref: int
    attributes: int
    timestamp: int

    @property
    def is_dir(self) -> bool:
        return bool(self.attributes & 0x10)

    @property
    def deleted(self) -> bool:
        return bool(self.reason & REASON_FILE_DELETE)

    @property
    def created(self) -> bool:
        return bool(self.reason & REASON_FILE_CREATE)

    @property
    def renamed(self) -> bool:
        return bool(self.reason & (REASON_RENAME_OLD_NAME | REASON_RENAME_NEW_NAME))

    @property
    def rename_from(self) -> bool:
        """True for the OLD_NAME half of a rename, i.e. the name now gone."""
        return bool(self.reason & REASON_RENAME_OLD_NAME)

    @property
    def rename_to(self) -> bool:
        """True for the NEW_NAME half of a rename, i.e. the name now present."""
        return bool(self.reason & REASON_RENAME_NEW_NAME)


def open_volume(volume: str) -> int | None:
    """Open a volume handle. `volume` like 'D:' or 'D:\\'.

    Returns INVALID_HANDLE_VALUE on failure (typically access denied without
    administrator rights).
    """
    letter = volume.rstrip("\\")
    if not letter.endswith(":"):
        letter += ":"
    dev = "\\\\.\\" + letter
    h = kernel32.CreateFileW(
        dev, GENERIC_READ, FILE_SHARE_ALL, None, OPEN_EXISTING, 0, None
    )
    if h == INVALID_HANDLE_VALUE or h is None:
        return None
    return h


def query_journal(handle: int) -> JournalState | None:
    data = USN_JOURNAL_DATA_V0()
    returned = w.DWORD(0)
    ok = kernel32.DeviceIoControl(
        handle, FSCTL_QUERY_USN_JOURNAL, None, 0,
        ctypes.byref(data), ctypes.sizeof(data),
        ctypes.byref(returned), None,
    )
    if not ok:
        return None
    return JournalState(
        volume="?",
        journal_id=data.UsnJournalID,
        first_usn=data.FirstUsn,
        next_usn=data.NextUsn,
    )


def read_journal(
    handle: int,
    journal_id: int,
    start_usn: int,
    max_records: int = 10000,
) -> tuple[list[UsnChange], int]:
    """Read USN records starting at `start_usn`.

    Returns (changes, next_usn). Call repeatedly until next_usn stops moving.
    """
    changes: list[UsnChange] = []

    data = READ_USN_JOURNAL_DATA_V0()
    data.StartUsn = start_usn
    data.ReasonMask = USN_REASON_MASK
    data.ReturnOnlyOnClose = 0
    data.Timeout = 0
    data.BytesToWaitFor = 0
    data.UsnJournalID = journal_id
    data.MinMajorVersion = 2
    data.MaxMajorVersion = 2

    out_size = 1024 * 256
    out_buf = ctypes.create_string_buffer(out_size)
    returned = w.DWORD(0)

    ok = kernel32.DeviceIoControl(
        handle, FSCTL_READ_USN_JOURNAL,
        ctypes.byref(data), ctypes.sizeof(data),
        out_buf, out_size,
        ctypes.byref(returned), None,
    )
    if not ok:
        return [], start_usn

    raw = out_buf.raw[: returned.value]
    if len(raw) < 8:
        return [], start_usn

    next_usn = struct.unpack_from("<q", raw, 0)[0]
    offset = 8
    count = 0
    while offset + ctypes.sizeof(USN_RECORD_V2_HEADER) <= len(raw) and count < max_records:
        hdr = USN_RECORD_V2_HEADER.from_buffer_copy(raw, offset)
        if hdr.RecordLength == 0:
            break
        name_bytes = raw[offset + hdr.FileNameOffset:
                         offset + hdr.FileNameOffset + hdr.FileNameLength]
        try:
            name = name_bytes.decode("utf-16-le", errors="replace")
        except Exception:
            name = ""
        changes.append(UsnChange(
            usn=hdr.Usn,
            reason=hdr.Reason,
            file_name=name,
            file_ref=hdr.FileReferenceNumber,
            parent_ref=hdr.ParentFileReferenceNumber,
            attributes=hdr.FileAttributes,
            timestamp=hdr.TimeStamp,
        ))
        offset += hdr.RecordLength
        count += 1

    return changes, next_usn


def drain_journal(volume: str, start_usn: int, journal_id: int,
                  handle: int | None = None,
                  max_rounds: int = 200) -> tuple[list[UsnChange], int, str]:
    """Read all new records since `start_usn`. Returns (changes, next_usn, note)."""
    own = handle is None
    h = handle if handle is not None else open_volume(volume)
    if h is None:
        return [], start_usn, "volume_open_failed"
    try:
        all_changes: list[UsnChange] = []
        cur = start_usn
        for _ in range(max_rounds):
            batch, cur_new = read_journal(h, journal_id, cur)
            if cur_new == cur:
                break
            all_changes.extend(batch)
            cur = cur_new
            if len(batch) == 0:
                break
        return all_changes, cur, "ok"
    finally:
        if own:
            kernel32.CloseHandle(h)


def volume_capabilities(volume: str) -> dict:
    """Report whether the journal is readable for a volume, without raising."""
    h = open_volume(volume)
    if h is None:
        return {"volume": volume, "can_open": False, "reason": "access_denied_or_missing"}
    try:
        js = query_journal(h)
        if js is None:
            return {"volume": volume, "can_open": True, "has_journal": False}
        return {
            "volume": volume,
            "can_open": True,
            "has_journal": True,
            "journal_id": js.journal_id,
            "first_usn": js.first_usn,
            "next_usn": js.next_usn,
        }
    finally:
        kernel32.CloseHandle(h)


def list_fixed_volumes() -> list[str]:
    """List volume letters of fixed/removable drives."""
    vols: list[str] = []
    mask = kernel32.GetLogicalDrives()
    for i in range(26):
        if mask & (1 << i):
            letter = chr(ord("A") + i)
            root = letter + ":\\"
            try:
                if os.path.exists(root):
                    vols.append(letter + ":")
            except OSError:
                pass
    return vols


# ---------------------------------------------------------------------------
# Resolving file reference numbers to paths
# ---------------------------------------------------------------------------
# A USN record carries a FileReferenceNumber and a ParentFileReferenceNumber,
# not paths. To update the index we must turn those numbers into paths.
#
# OpenFileById + GetFinalPathNameByHandleW is used because it needs no extra
# state and stays correct across renames. It requires FILE_READ_ATTRIBUTES and
# works on NTFS; deleted entries simply fail to open, which the caller treats
# as "remove from index".

FILE_READ_ATTRIBUTES = 0x0080
FILE_SHARE_DELETE = 0x00000004
VOLUME_NAME_DOS = 0x0

kernel32.OpenFileById.argtypes = [
    w.HANDLE, ctypes.c_void_p, w.DWORD, w.DWORD, w.DWORD,
]
kernel32.OpenFileById.restype = w.HANDLE
kernel32.GetFinalPathNameByHandleW.argtypes = [
    w.HANDLE, w.LPWSTR, w.DWORD, w.DWORD,
]
kernel32.GetFinalPathNameByHandleW.restype = w.DWORD


class FILE_ID_DESCRIPTOR(ctypes.Structure):
    """FILE_ID_DESCRIPTOR with Type == FileIdType (0).

    The trailing member is a union whose largest member is FILE_ID_128, which
    is why dwSize must be 24 rather than 16. Passing 16 makes OpenFileById
    fail with ERROR_INVALID_PARAMETER (87).
    """

    _fields_ = [
        ("dwSize", w.DWORD),
        ("Type", ctypes.c_int),
        ("FileId", ctypes.c_int64),
    ]


FILE_ID_DESCRIPTOR_SIZE = 24
FILE_ID_TYPE_FILE_ID = 0


def path_from_file_id(volume_handle: int, file_ref: int) -> str | None:
    """Resolve an NTFS file reference number to a DOS path.

    Returns None when the file no longer exists or access is denied, which is
    the normal outcome for deleted entries. Callers that need paths for deleted
    entries must use `path_from_parent` instead, since a deleted file can no
    longer be opened by its own ID.
    """
    desc = FILE_ID_DESCRIPTOR()
    desc.dwSize = FILE_ID_DESCRIPTOR_SIZE
    desc.Type = FILE_ID_TYPE_FILE_ID
    desc.FileId = file_ref

    h = kernel32.OpenFileById(
        volume_handle, ctypes.byref(desc), FILE_READ_ATTRIBUTES,
        FILE_SHARE_ALL | FILE_SHARE_DELETE, OPEN_EXISTING,
    )
    if h in (INVALID_HANDLE_VALUE, None, 0):
        return None
    try:
        return _final_path(h)
    finally:
        kernel32.CloseHandle(h)


def _final_path(handle: int) -> str | None:
    size = 1024
    buf = ctypes.create_unicode_buffer(size)
    n = kernel32.GetFinalPathNameByHandleW(handle, buf, size, VOLUME_NAME_DOS)
    if n == 0:
        return None
    if n >= size:
        buf = ctypes.create_unicode_buffer(n + 1)
        n = kernel32.GetFinalPathNameByHandleW(handle, buf, n + 1, VOLUME_NAME_DOS)
        if n == 0:
            return None
    path = buf.value
    # Strip the \\?\ prefix (and \\?\UNC\ for network paths).
    unc_prefix = chr(92) * 2 + "?" + chr(92) + "UNC" + chr(92)
    plain_prefix = chr(92) * 2 + "?" + chr(92)
    if path.startswith(unc_prefix):
        path = chr(92) * 2 + path[len(unc_prefix):]
    elif path.startswith(plain_prefix):
        path = path[len(plain_prefix):]
    return path


def path_from_parent(
    volume_handle: int,
    parent_ref: int,
    file_name: str,
) -> str | None:
    """Build a path from the parent directory's FRN plus the entry name.

    This is the only way to name a *deleted* entry: its own FRN can no longer be
    opened, but the parent directory usually still exists.
    """
    if not file_name:
        return None
    parent = path_from_file_id(volume_handle, parent_ref)
    if parent is None:
        return None
    return os.path.join(parent, file_name)



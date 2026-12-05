import sys
from pathlib import Path
import sys, os, ctypes, struct, time
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from soe_explorer import usn as U

# READ_USN_JOURNAL_DATA_V0:
#   USN StartUsn;                 // 8  signed
#   DWORD ReasonMask;             // 4
#   DWORD ReturnOnlyOnClose;      // 4
#   DWORDLONG Timeout;            // 8 (unsigned)
#   DWORDLONG BytesToWaitFor;     // 8
#   USN UsnJournalID;             // 8
#   WORD MinMajorVersion;         // 2
#   WORD MaxMajorVersion;         // 2
# total 44, pack "<q II QQ q HH" -> with alignment? ctypes needs natural alignment
class READ_USN_JOURNAL_DATA_V0(ctypes.Structure):
    _fields_ = [
        ("StartUsn", ctypes.c_longlong),
        ("ReasonMask", ctypes.c_ulong),
        ("ReturnOnlyOnClose", ctypes.c_ulong),
        ("Timeout", ctypes.c_ulonglong),
        ("BytesToWaitFor", ctypes.c_ulonglong),
        ("UsnJournalID", ctypes.c_ulonglong),
        ("MinMajorVersion", ctypes.c_ushort),
        ("MaxMajorVersion", ctypes.c_ushort),
    ]

def main():
    print("sizeof struct =", ctypes.sizeof(READ_USN_JOURNAL_DATA_V0))
    h = U.open_volume("E:")
    js = U.query_journal(h)
    start = js.next_usn
    p = r"E:\_soe_probe3.txt"
    with open(p,"w") as f: f.write("y"*100)
    os.remove(p)
    time.sleep(1.5)

    data = READ_USN_JOURNAL_DATA_V0()
    data.StartUsn = start
    data.ReasonMask = 0xFFFFFFFF
    data.ReturnOnlyOnClose = 0
    data.Timeout = 0
    data.BytesToWaitFor = 0
    data.UsnJournalID = js.journal_id
    data.MinMajorVersion = 2
    data.MaxMajorVersion = 2

    out_size = 1024*256
    out_buf = ctypes.create_string_buffer(out_size)
    returned = ctypes.wintypes.DWORD(0)
    ok = U.kernel32.DeviceIoControl(h, U.FSCTL_READ_USN_JOURNAL,
        ctypes.byref(data), ctypes.sizeof(data),
        out_buf, out_size, ctypes.byref(returned), None)
    err = ctypes.get_last_error()
    print(f"ok={ok} err={err} returned={returned.value}")
    raw = out_buf.raw[:returned.value]
    if len(raw) >= 8:
        nxt = struct.unpack_from("<q", raw, 0)[0]
        print(f"next_usn={nxt}")
        off = 8; cnt=0
        while off + 60 <= len(raw) and cnt < 20:
            rec_len = struct.unpack_from("<I", raw, off)[0]
            if rec_len == 0: break
            usn_val = struct.unpack_from("<q", raw, off+24)[0]
            reason = struct.unpack_from("<I", raw, off+40)[0]
            attrs = struct.unpack_from("<I", raw, off+52)[0]
            name_len, name_off = struct.unpack_from("<HH", raw, off+56)
            name = raw[off+name_off:off+name_off+name_len].decode("utf-16-le","replace")
            print(f"   usn={usn_val} reason=0x{reason:08X} attrs=0x{attrs:X} name={name}")
            off += rec_len; cnt+=1
        if cnt==0: print("  no records")

if __name__ == "__main__":
    main()

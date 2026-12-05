"""Scan DSH session logs (zstd multi-frame) for SAC/WDAC/policy keywords."""
import io
import json
import os
import re
import sys
from pathlib import Path

import zstandard

# Default to the standard DSH location; override with DSH_SESSIONS_DIR.
SESS = Path(os.environ.get("DSH_SESSIONS_DIR", Path.home() / ".dsh" / "sessions"))
KEYWORDS = [
    "SmartAppControl", "Smart App Control", "智能应用控制",
    "VerifiedAndReputable", "Device Guard", "CodeIntegrity",
    "代码完整性", "应用程序控制策略", "blocked by your organization",
    "WDAC", "AppLocker", "signtool", "自签名", "签名证书",
    "build-dir-tree.exe", "被策略", "策略直接拦截",
]
PAT = re.compile("|".join(re.escape(k) for k in KEYWORDS), re.IGNORECASE)

def decompress(path: Path) -> str | None:
    """Try several strategies for multi-frame zstd."""
    raw = path.read_bytes()
    # strategy 1: stream_reader (handles concatenated frames)
    try:
        dctx = zstandard.ZstdDecompressor()
        with dctx.stream_reader(io.BytesIO(raw)) as r:
            data = r.read()
        if data:
            return data.decode("utf-8", errors="replace")
    except Exception:
        pass
    # strategy 2: frame-by-frame
    try:
        out = []
        dctx = zstandard.ZstdDecompressor()
        buf = raw
        while buf:
            dobj = dctx.decompressobj()
            chunk = dobj.decompress(buf)
            out.append(chunk)
            buf = dobj.unused_data
            if not buf:
                break
        data = b"".join(out)
        if data:
            return data.decode("utf-8", errors="replace")
    except Exception:
        pass
    return None

def main() -> int:
    files = sorted(SESS.rglob("session.jsonl.zstd"))
    print(f"TOTAL_FILES={len(files)}", flush=True)
    hits_total = 0
    failed = []
    results = []

    for i, f in enumerate(files, 1):
        try:
            text = decompress(f)
        except Exception as e:
            failed.append((str(f), f"decompress_err: {e}"))
            continue
        if text is None:
            failed.append((str(f), "all strategies failed"))
            continue
        lines = text.splitlines()
        local = []
        for ln_no, line in enumerate(lines, 1):
            if PAT.search(line):
                local.append((ln_no, line[:600]))
                if len(local) >= 12:
                    break
        if local:
            hits_total += len(local)
            results.append((f, len(lines), local))
        if i % 20 == 0:
            print(f"progress {i}/{len(files)} hits={hits_total}", flush=True)

    print(f"\n===== SUMMARY =====")
    print(f"files_scanned={len(files)} failed={len(failed)} hit_files={len(results)} hit_lines={hits_total}")

    out = Path(__file__).resolve().parent.parent / "recon" / "sac-session-hits.txt"
    with out.open("w", encoding="utf-8") as w:
        w.write(f"files_scanned={len(files)} failed={len(failed)} hit_files={len(results)} hit_lines={hits_total}\n\n")
        for f, nlines, local in results:
            w.write(f"\n########## {f}\n  lines={nlines}\n")
            for ln_no, line in local:
                w.write(f"  [{ln_no}] {line}\n")
        if failed:
            w.write("\n\n===== FAILED FILES =====\n")
            for p, why in failed:
                w.write(f"{p} :: {why}\n")
    print(f"WROTE {out}")

    # console: show a condensed view
    for f, nlines, local in results:
        print(f"\n--- {f.parent.parent.name}/{f.parent.name} (lines={nlines}) ---")
        for ln_no, line in local[:4]:
            print(f"  [{ln_no}] {line[:220]}")
    return 0

if __name__ == "__main__":
    sys.exit(main())

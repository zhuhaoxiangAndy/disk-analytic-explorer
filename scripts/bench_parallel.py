"""Does parallelism actually help? Compare serial vs process-pool vs thread-pool.

Disk enumeration is I/O + syscall bound. On NTFS with warm cache it is mostly
CPU-bound in the kernel, so threads may help; across different physical disks
processes definitely help.
"""
import ctypes
import ctypes.wintypes as w
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

FILE_ATTRIBUTE_DIRECTORY = 0x10


def walk_subtree(root):
    """Enumerate one subtree, return (files, dirs, bytes, per_dir_sizes)."""
    files = 0
    dirs = 0
    total = 0
    sizes = {}
    stack = [root]
    while stack:
        d = stack.pop()
        local = 0
        try:
            with os.scandir(d) as it:
                for e in it:
                    try:
                        st = e.stat(follow_symlinks=False)
                        if e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                            dirs += 1
                        elif e.is_file(follow_symlinks=False):
                            files += 1
                            local += st.st_size
                    except OSError:
                        pass
        except OSError:
            pass
        total += local
        sizes[d] = local
    return files, dirs, total, sizes


def serial(root):
    return walk_subtree(root)


def parallel_procs(root, workers):
    """Split by top-level subdirectories, one process per shard."""
    tops = []
    try:
        with os.scandir(root) as it:
            for e in it:
                if e.is_dir(follow_symlinks=False):
                    tops.append(e.path)
    except OSError:
        pass
    if not tops:
        return walk_subtree(root)

    # also count files directly in root
    files = dirs = total = 0
    sizes = {}
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for f, d, t, s in ex.map(walk_subtree, tops, chunksize=1):
            files += f
            dirs += d
            total += t
            sizes.update(s)
    rf, rd, rt, rs = _root_files_only(root)
    return files + rf, dirs + rd, total + rt, {**sizes, **rs}


def _root_files_only(root):
    files = dirs = total = 0
    sizes = {}
    local = 0
    try:
        with os.scandir(root) as it:
            for e in it:
                try:
                    if e.is_file(follow_symlinks=False):
                        files += 1
                        local += e.stat(follow_symlinks=False).st_size
                    elif e.is_dir(follow_symlinks=False):
                        dirs += 1
                except OSError:
                    pass
    except OSError:
        pass
    sizes[root] = local
    return files, dirs, local, sizes


def parallel_threads(root, workers):
    tops = []
    try:
        with os.scandir(root) as it:
            for e in it:
                if e.is_dir(follow_symlinks=False):
                    tops.append(e.path)
    except OSError:
        pass
    if not tops:
        return walk_subtree(root)
    files = dirs = total = 0
    sizes = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for f, d, t, s in ex.map(walk_subtree, tops):
            files += f
            dirs += d
            total += t
            sizes.update(s)
    rf, rd, rt, rs = _root_files_only(root)
    return files + rf, dirs + rd, total + rt, {**sizes, **rs}


def run(label, fn, *args):
    t = time.perf_counter()
    files, dirs, total, _ = fn(*args)
    el = time.perf_counter() - t
    rate = files / el if el > 0 else 0
    print("%-26s files=%-8d %.3fs  %.0f files/s" % (label, files, el, rate))
    return el, rate


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else r"D:\Downloads"
    ncpu = os.cpu_count() or 4
    print("root=%s  cpus=%d" % (root, ncpu))
    print()

    # warm the cache so numbers reflect CPU cost, not first-touch disk cost
    walk_subtree(root)
    print("(cache warmed)\n")

    base_el, base_rate = run("serial", serial, root)
    for n in (2, 4, 8):
        try:
            el, rate = run("threads x%d" % n, parallel_threads, root, n)
            print("    speedup %.2fx" % (base_rate / rate if rate else 0))
        except Exception as exc:
            print("threads x%d FAILED: %s" % (n, exc))
    for n in (2, 4, 8):
        try:
            el, rate = run("processes x%d" % n, parallel_procs, root, n)
            print("    speedup %.2fx" % (base_rate / rate if rate else 0))
        except Exception as exc:
            print("processes x%d FAILED: %s" % (n, exc))


if __name__ == "__main__":
    main()

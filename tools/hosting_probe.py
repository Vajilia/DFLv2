#!/usr/bin/env python3
"""Spoiler-free host probe for the manually supervised one-hour hosting test.

Standalone (standard library only). It uses invented files only: no league
data, no network, no credentials. It must run as an ordinary user, creates one
private new folder (mode 0700) and removes only that folder, and creates one
result file outside it with exclusive creation (it refuses an existing file or
a symlink). It changes no system setting and does not touch other files.

  python3 -I hosting_probe.py --dir ~/probe_work --out ~/probe_result.json
  python3 -I hosting_probe.py --dir /tmp/p --out /tmp/r.json --scale 0.002 --cpu-seconds 1   (tiny trial)

Scale 1.0 models the measured package: a public tree of 59,290 small files and
a store of 268,598 files. Scale is bounded to (0, 1]; CPU time to 1..120 s.

What the numbers are NOT: the reader stall is a synthetic reader touching one
small file every 20 ms while a copy runs, not a viewer-pause measurement; reads
after writes may come partly from the page cache; CPU steal is the guest's own
/proc/stat counter.
"""
import argparse, json, math, os, platform, shutil, stat, subprocess, sys, threading, time

MARKER = ".hosting_probe_marker"
MEM_TOUCH_MB = 600  # league-process worst case is about 0.5 GB
MAX_CPU_SECONDS = 120


def refuse(msg):
    sys.exit("refused: " + msg)


def meminfo():
    out = {}
    with open("/proc/meminfo") as f:
        for line in f:
            k, v = line.split(":")
            out[k] = int(v.split()[0]) * 1024
    return out


def cpu_ticks():
    with open("/proc/stat") as f:
        v = [int(x) for x in f.readline().split()[1:]]
    v += [0] * (8 - len(v))
    return {"total": sum(v[:8]), "steal": v[7]}


def pct(vals, p):
    s = sorted(vals)
    return s[min(len(s) - 1, int(len(s) * p))] if s else None


def facts(work):
    st, mi = os.statvfs(work), meminfo()
    return {"python": platform.python_version(), "kernel": platform.release(), "cpus": os.cpu_count(),
            "ram_total_mb": mi["MemTotal"] // 2**20, "ram_available_mb": mi["MemAvailable"] // 2**20,
            "swap_total_mb": mi.get("SwapTotal", 0) // 2**20,
            "disk_free_mb": st.f_bavail * st.f_frsize // 2**20, "inodes_free": st.f_favail}


def plan(scale, bs):
    """Planned file counts and allocated bytes (whole blocks per file)."""
    pub_n, sto_n = max(1, int(59290 * scale)), max(1, int(268598 * scale))
    pub_per, sto_per = max(1, int(134e6 * scale) // pub_n), max(1, int(1.9e9 * scale) // sto_n)
    alloc = lambda n, per: n * math.ceil(per / bs) * bs + 256 * bs
    seq_mb = max(8, int(256 * min(1, scale * 4)))
    pub_a, sto_a = alloc(pub_n, pub_per), alloc(sto_n, sto_per)
    return {"pub": (pub_n, pub_per), "sto": (sto_n, sto_per), "seq_mb": seq_mb,
            "files": 2 * pub_n + sto_n + 8, "allocated_bytes": 2 * pub_a + sto_a + seq_mb * 2**20}


def fsync_latency(work, n):
    lat, path = [], os.path.join(work, "fs.tmp")
    for _ in range(n):
        t = time.perf_counter()
        with open(path, "wb") as f:
            f.write(b"x" * 4096)
            f.flush()
            os.fsync(f.fileno())
        lat.append((time.perf_counter() - t) * 1000)
    os.unlink(path)
    return {"n": n, "p50_ms": round(pct(lat, .5), 2), "p95_ms": round(pct(lat, .95), 2), "max_ms": round(max(lat), 2)}


def seq_io(work, mb):
    path, chunk = os.path.join(work, "seq.tmp"), os.urandom(1 << 20)
    t = time.perf_counter()
    with open(path, "wb") as f:
        for _ in range(mb):
            f.write(chunk)
        f.flush()
        os.fsync(f.fileno())
        advised = True
        try:  # best effort, this file only
            os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        except (OSError, AttributeError):
            advised = False
    w = time.perf_counter() - t
    t = time.perf_counter()
    with open(path, "rb") as f:
        while f.read(1 << 20):
            pass
    r = time.perf_counter() - t
    os.unlink(path)
    return {"mb": mb, "write_mb_s": round(mb / w, 1), "read_mb_s_may_be_cached": round(mb / r, 1),
            "file_cache_advice_applied": advised, "global_cache_changed": False}


def make_tree(root, files, per):
    blob = os.urandom(per)
    t = time.perf_counter()
    for i in range(files):
        d = os.path.join(root, "%03d" % (i % 256))
        if i < 256:
            os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "f%07d" % i), "wb") as f:
            f.write(blob)
    alloc = 0
    for base, _, names in os.walk(root):
        for n in names:
            alloc += os.lstat(os.path.join(base, n)).st_blocks * 512
    return {"seconds": round(time.perf_counter() - t, 2), "files": files, "allocated_mb": round(alloc / 2**20, 1)}


def copy_with_synthetic_reader(src, dst):
    probe = os.path.join(os.path.dirname(src), "reader.tmp")
    with open(probe, "wb") as f:
        f.write(b"ok")
    gaps, stop = [], threading.Event()

    def reader():
        last = time.perf_counter()
        while not stop.is_set():
            with open(probe, "rb") as f:
                f.read()
            now = time.perf_counter()
            gaps.append((now - last) * 1000)
            last = now
            time.sleep(0.02)
    th = threading.Thread(target=reader)
    th.start()
    t = time.perf_counter()
    try:
        subprocess.run(["cp", "-a", "--", src, dst], check=True)
    finally:
        el = time.perf_counter() - t
        stop.set()
        th.join()
        os.unlink(probe)
    return {"copy_s": round(el, 2), "synthetic_reader_max_gap_ms": round(max(gaps), 1),
            "synthetic_reader_p99_gap_ms": round(pct(gaps, .99), 1)}


def cpu_and_steal(seconds):
    a, t0, c0 = cpu_ticks(), time.perf_counter(), time.process_time()
    end, x = t0 + seconds, 0
    while time.perf_counter() < end:
        for i in range(20000):
            x += i * i % 7
    b, wall, cpu = cpu_ticks(), time.perf_counter() - t0, time.process_time() - c0
    d = max(1, b["total"] - a["total"])
    return {"wall_s": round(wall, 1), "cpu_s": round(cpu, 1), "cpu_share_pct": round(100 * cpu / wall, 1),
            "steal_pct_of_all_cpu_ticks": round(100 * (b["steal"] - a["steal"]) / d, 2)}


def memory_touch(mb):
    before = meminfo()["MemAvailable"]
    if before < 3 * mb * 2**20:
        return {"skipped": True, "reason": "available memory under three times the request",
                "requested_mb": mb, "available_mb": before // 2**20}
    buf = bytearray(mb * 2**20)
    for i in range(0, len(buf), 4096):
        buf[i] = 1
    held = meminfo()["MemAvailable"]
    del buf
    return {"skipped": False, "touched_mb": mb, "available_before_mb": before // 2**20, "available_while_held_mb": held // 2**20}


def open_result_exclusive(out):
    """Create the result file; refuses an existing file, a symlink or a missing folder."""
    if os.path.lexists(out):
        refuse("result file already exists or is a symlink")
    try:
        return os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except OSError as e:
        refuse("cannot create the result file (%s)" % e.strerror)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--cpu-seconds", type=int, default=60)
    ap.add_argument("--allow-privileged", action="store_true", help="tests only; the real run must be unprivileged")
    a = ap.parse_args(argv)
    if os.geteuid() == 0 and not a.allow_privileged:
        refuse("run as an ordinary user, not root")
    if not 0 < a.scale <= 1.0:
        refuse("scale must be above 0 and at most 1")
    if not 1 <= a.cpu_seconds <= MAX_CPU_SECONDS:
        refuse("cpu seconds must be 1 to %d" % MAX_CPU_SECONDS)
    work, out = os.path.abspath(a.dir), os.path.abspath(a.out)
    parent = os.path.dirname(work)
    if os.path.lexists(work):
        refuse("work folder already exists; give a new name")
    if not os.path.isdir(parent) or os.path.islink(parent) or os.path.realpath(parent) != parent:
        refuse("the work folder's parent must be a real existing folder (no symlinks)")
    if out == work or out.startswith(work + os.sep):
        refuse("result file must be outside the work folder")
    st = os.statvfs(parent)
    p = plan(a.scale, st.f_frsize)
    if st.f_favail < 2 * p["files"] + 1000:
        refuse("free inodes under twice the planned files")
    if st.f_bavail * st.f_frsize < 2 * p["allocated_bytes"]:
        refuse("free disk under twice the planned allocated bytes (%d MB)" % (p["allocated_bytes"] // 2**20))
    fd = open_result_exclusive(out)
    ok = False
    os.mkdir(work, 0o700)
    made = os.lstat(work)
    fd_marker = os.open(os.path.join(work, MARKER), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    os.close(fd_marker)
    res = {"scale": a.scale, "started_unix": int(time.time()), "facts": facts(work),
           "planned_allocated_mb": p["allocated_bytes"] // 2**20, "skipped": []}
    try:
        pub, sto = os.path.join(work, "public"), os.path.join(work, "store")
        res["fsync"] = fsync_latency(work, 300 if a.scale >= 0.5 else 30)
        res["sequential"] = seq_io(work, p["seq_mb"])
        res["create_public"] = make_tree(pub, *p["pub"])
        res["create_store"] = make_tree(sto, *p["sto"])
        res["cut_copy_public"] = copy_with_synthetic_reader(pub, os.path.join(work, "public_copy"))
        res["cpu"] = cpu_and_steal(a.cpu_seconds)
        res["memory"] = memory_touch(MEM_TOUCH_MB if a.scale >= 0.5 else 16)
        if res["memory"].get("skipped"):
            res["skipped"].append("memory touch: " + res["memory"]["reason"])
        res["notes"] = ["reader stalls are synthetic, not viewer-pause measurements",
                        "sequential reads may come partly from the page cache",
                        "no system setting was changed"]
        res["finished_unix"] = int(time.time())
        ok = True
    finally:
        now = os.lstat(work) if os.path.lexists(work) else None
        if now and stat.S_ISDIR(now.st_mode) and (now.st_dev, now.st_ino) == (made.st_dev, made.st_ino) \
                and os.path.exists(os.path.join(work, MARKER)):
            shutil.rmtree(work)
        with os.fdopen(fd, "w") as f:
            if ok:
                json.dump(res, f, indent=1)
        if not ok and os.path.getsize(out) == 0:
            os.unlink(out)  # remove only the empty file this run created
    print(json.dumps(res, indent=1))
    if res["skipped"]:
        print("SKIPPED: " + "; ".join(res["skipped"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

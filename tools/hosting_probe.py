#!/usr/bin/env python3
"""Spoiler-free host probe for the manually supervised one-hour hosting test.

Measures what the local rehearsal could not: real-disk timings on a small
shared-CPU server. It uses synthetic files only (no league data, no network,
no credentials). It writes inside one new folder it creates itself, removes
only that folder, and writes one result file outside it.

  python3 -I tools/hosting_probe.py --dir /root/probe_work --out /root/probe_result.json
  python3 -I tools/hosting_probe.py --dir /tmp/p --out /tmp/r.json --scale 0.01   (small trial)

Default scale 1.0 models the measured package: a public tree of 59,290 small
files and a store of 268,598 files (about 1.9 GB). Scale shrinks both.
"""
import argparse, json, os, platform, shutil, subprocess, sys, threading, time

MARKER = ".hosting_probe_marker"
MEM_TOUCH_MB = 600  # league-process worst case is about 0.5 GB; bounded and refused if unsafe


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
    return {"total": sum(v[:8]), "steal": v[7], "idle": v[3] + v[4]}


def pct(vals, p):
    s = sorted(vals)
    return s[min(len(s) - 1, int(len(s) * p))] if s else None


def facts(work):
    st = os.statvfs(work)
    mi = meminfo()
    return {"python": platform.python_version(), "kernel": platform.release(), "cpus": os.cpu_count(),
            "ram_total_mb": mi["MemTotal"] // 2**20, "ram_available_mb": mi["MemAvailable"] // 2**20,
            "swap_total_mb": mi.get("SwapTotal", 0) // 2**20,
            "disk_free_mb": st.f_bavail * st.f_frsize // 2**20}


def fsync_latency(work, n):
    lat = []
    for i in range(n):
        t = time.perf_counter()
        with open(os.path.join(work, "fs.tmp"), "wb") as f:
            f.write(b"x" * 4096)
            f.flush()
            os.fsync(f.fileno())
        lat.append((time.perf_counter() - t) * 1000)
    os.unlink(os.path.join(work, "fs.tmp"))
    return {"n": n, "p50_ms": round(pct(lat, .5), 2), "p95_ms": round(pct(lat, .95), 2), "max_ms": round(max(lat), 2)}


def seq_io(work, mb):
    path, chunk = os.path.join(work, "seq.tmp"), os.urandom(1 << 20)
    t = time.perf_counter()
    with open(path, "wb") as f:
        for _ in range(mb):
            f.write(chunk)
        f.flush()
        os.fsync(f.fileno())
    w = time.perf_counter() - t
    dropped = False
    try:
        with open("/proc/sys/vm/drop_caches", "w") as f:
            f.write("3")
        dropped = True
    except OSError:
        pass
    t = time.perf_counter()
    with open(path, "rb") as f:
        while f.read(1 << 20):
            pass
    r = time.perf_counter() - t
    os.unlink(path)
    return {"mb": mb, "write_mb_s": round(mb / w, 1), "read_mb_s": round(mb / r, 1), "cache_dropped_before_read": dropped}


def make_tree(root, files, total_bytes):
    per = max(1, total_bytes // max(1, files))
    blob = os.urandom(min(per, 1 << 16)) * (per // min(per, 1 << 16) + 1)
    t = time.perf_counter()
    for i in range(files):
        d = os.path.join(root, "%03d" % (i % 256))
        if i < 256:
            os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "f%07d" % i), "wb") as f:
            f.write(blob[:per])
    return round(time.perf_counter() - t, 2)


def copy_with_stall(src, dst):
    """Copy a tree (the 'cut' analogue) while a reader touches a small file every 20 ms."""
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
    subprocess.run(["cp", "-a", src, dst], check=True)
    el = time.perf_counter() - t
    stop.set()
    th.join()
    os.unlink(probe)
    return {"copy_s": round(el, 2), "reader_max_gap_ms": round(max(gaps), 1), "reader_p99_gap_ms": round(pct(gaps, .99), 1)}


def cpu_and_steal(seconds):
    a, t0, c0 = cpu_ticks(), time.perf_counter(), time.process_time()
    end = t0 + seconds
    x = 0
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
        return {"skipped": "available memory under three times the request", "available_mb": before // 2**20}
    buf = bytearray(mb * 2**20)
    for i in range(0, len(buf), 4096):
        buf[i] = 1
    mid = meminfo()["MemAvailable"]
    del buf
    return {"touched_mb": mb, "available_before_mb": before // 2**20, "available_while_held_mb": mid // 2**20}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--cpu-seconds", type=int, default=60)
    a = ap.parse_args(argv)
    work = os.path.abspath(a.dir)
    if os.path.exists(work):
        sys.exit("refused: folder already exists; give a new folder name")
    out = os.path.abspath(a.out)
    if out.startswith(work + os.sep):
        sys.exit("refused: result file must be outside the work folder")
    os.makedirs(work)
    open(os.path.join(work, MARKER), "w").close()
    res = {"scale": a.scale, "started_unix": int(time.time()), "facts": facts(work)}
    try:
        seq_mb = max(8, int(256 * min(1, a.scale * 4)))
        need_mb = int(2300 * a.scale) + seq_mb + 50  # trees (with the public copy), sequential file, slack
        if res["facts"]["disk_free_mb"] < need_mb * 2:
            sys.exit("refused: free disk under twice the planned use (%d MB)" % need_mb)
        pub, sto = os.path.join(work, "public"), os.path.join(work, "store")
        res["fsync"] = fsync_latency(work, 300)
        res["sequential"] = seq_io(work, seq_mb)
        res["create_public_s"] = make_tree(pub, int(59290 * a.scale) or 1, int(134e6 * a.scale) or 1)
        res["create_store_s"] = make_tree(sto, int(268598 * a.scale) or 1, int(1.9e9 * a.scale) or 1)
        res["cut_copy_public"] = copy_with_stall(pub, os.path.join(work, "public_copy"))
        res["cpu"] = cpu_and_steal(a.cpu_seconds if a.scale >= 0.5 else min(3, a.cpu_seconds))
        res["memory"] = memory_touch(MEM_TOUCH_MB if a.scale >= 0.5 else 16)
        res["finished_unix"] = int(time.time())
    finally:
        if os.path.exists(os.path.join(work, MARKER)):
            shutil.rmtree(work)
    with open(out, "w") as f:
        json.dump(res, f, indent=1)
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

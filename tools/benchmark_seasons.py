#!/usr/bin/env python3
"""Multiseason generation and storage benchmark on a DISPOSABLE league (never the viewing league). Resumable: the league file is the only state.

  benchmark_seasons.py --dir DIR --seed 970001 --engine {spatial,play} --until-years 3 [--max-load 0.5]

Plays complete years through tools/league_store.py (the durable, kill-safe path the real runner uses), one year per call, and appends one line per year to
DIR/bench.jsonl: wall seconds, child CPU seconds, peak resident memory so far, league-file and archive bytes, archived games, trace bytes, load average at the
start and end of the call (a year with a busy machine is flagged `contaminated`, so a timing taken beside another job is never mistaken for a clean one).
Started again after an interruption it reads how many years the league has completed from the league itself and carries on; a year killed half way is
finished by the next call and its timing is flagged `resumed`. `summary` prints per-year means and the extrapolation to 100 years (linear in years; storage
grows with the archive, time with the league's size, so the extrapolation is an estimate to be checked against the next milestone, not a promise).

Disposable seeds only: this program refuses seeds below 970000 so the study seeds (91xxxx, 93xxxx, 95xxxx) and any viewing-league seed stay untouched.
"""
import argparse
import json
import os
import resource
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STORE = os.path.join(ROOT, "tools", "league_store.py")
FIRST_YEAR = 2000


def store(*args):
    r = subprocess.run([sys.executable, "-I", STORE, *args], capture_output=True, text=True, cwd=ROOT)
    if r.returncode != 0:
        sys.exit("league_store %s failed: %s" % (args[0], (r.stderr or r.stdout)[-300:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def years_done(league):
    last = store("status", league)["last"]
    if not last:
        return 0
    return last[0] - FIRST_YEAR + (1 if last[2] == "year_close" else 0)


def size(path):
    return sum(os.path.getsize(p) for p in (path, path + "-wal") if os.path.exists(p))


def load1():
    return float(open("/proc/loadavg").read().split()[0])


def child_cpu():
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return r.ru_utime + r.ru_stime, r.ru_maxrss / 1024.0


def is_contaminated(load_start, cpu_s, wall_s, max_load):
    """A year is clean when the machine was idle when it started (the benchmark's own process raises the load to about 1 while it runs, so the END load says nothing) and the
    benchmark got nearly a whole core for the whole year."""
    limit = 0.5 if max_load is None else max_load
    return load_start > limit or cpu_s < 0.9 * wall_s


def free_gb(path):
    st = os.statvfs(path)
    return st.f_bavail * st.f_frsize / 1e9


def mem_available_mb():
    for ln in open("/proc/meminfo"):
        if ln.startswith("MemAvailable:"):
            return int(ln.split()[1]) / 1024
    return float("inf")


def guard(free, mem, min_free_gb, min_mem_mb):
    """None when it is safe to start another year, else the reason to stop (stopping between years is stopping at a checkpoint: a year is only recorded once it closed)."""
    if min_free_gb is not None and free < min_free_gb:
        return "free disk space %.1f GB is below the reserve of %.1f GB" % (free, min_free_gb)
    if min_mem_mb is not None and mem < min_mem_mb:
        return "available memory %.0f MB is below the reserve of %.0f MB" % (mem, min_mem_mb)
    return None


def bench(a):
    if a.seed < 970000:
        sys.exit("refusing seed %d: benchmarks use disposable seeds of 970000 and above" % a.seed)
    os.makedirs(a.dir, exist_ok=True)
    league = os.path.join(a.dir, "bench.dfl")
    log = os.path.join(a.dir, "bench.jsonl")
    if not os.path.exists(league):
        store("init", league, "--seed", str(a.seed), *(["--play-level"] if a.engine == "play" else []))
    done = years_done(league)
    resumed = False
    while done < a.until_years:
        why = guard(free_gb(a.dir), mem_available_mb(), a.min_free_gb, a.min_mem_mb)
        if why:
            print(json.dumps({"stopped_at_year": done, "reason": why}), flush=True)
            return 3
        if a.max_load is not None:
            for _ in range(180):                       # wait up to an hour for an idle machine, then go on and flag the year
                if load1() <= a.max_load:
                    break
                time.sleep(20)
        l0, c0, t0 = load1(), child_cpu()[0], time.time()
        mid = store("status", league)["last"]
        resumed = bool(mid) and mid[2] != "year_close"
        store("run", league, "--years", "1")
        wall, (c1, rss) = time.time() - t0, child_cpu()
        done = years_done(league)
        arch = store("archive-stats", league + ".archive")
        line = {"year_index": done, "engine": a.engine, "seed": a.seed, "wall_s": round(wall, 1), "cpu_s": round(c1 - c0, 1), "peak_rss_mb": round(rss, 0),
                "league_bytes": size(league), "archive_bytes": size(league + ".archive"), "games": arch["games"], "traces": arch["traces"], "trace_bytes": arch["trace_bytes"],
                "load_start": l0, "load_end": load1(), "contaminated": is_contaminated(l0, c1 - c0, wall, a.max_load), "resumed": resumed}
        with open(log, "a") as f:
            f.write(json.dumps(line) + "\n")
        print(json.dumps({k: line[k] for k in ("year_index", "wall_s", "archive_bytes", "contaminated")}), flush=True)
        if a.after_year_cmd:
            import shlex
            r = subprocess.run([w.replace("{league}", league) for w in shlex.split(a.after_year_cmd)], capture_output=True, text=True, cwd=ROOT)
            print(json.dumps({"after_year_cmd": r.returncode, "out": r.stdout[-200:].strip(), "err": r.stderr[-200:].strip()}), flush=True)
    return 0


def summary(a):
    rows = [json.loads(x) for x in open(os.path.join(a.dir, "bench.jsonl"))]
    clean = [r for r in rows if not is_contaminated(r["load_start"], r["cpu_s"], r["wall_s"], a.max_load) and not r["resumed"]] if all("load_start" in r for r in rows) else [r for r in rows if not r["contaminated"] and not r["resumed"]]
    n = len(rows)
    out = {"years_recorded": n, "clean_years": len(clean), "engine": rows[0]["engine"] if rows else None}
    if clean:
        out["wall_s_per_year_mean"] = round(sum(r["wall_s"] for r in clean) / len(clean), 1)
        out["peak_rss_mb"] = max(r["peak_rss_mb"] for r in rows)
    if n:
        out["bytes_per_year_archive"] = round(rows[-1]["archive_bytes"] / n)
        out["bytes_per_year_league"] = round(rows[-1]["league_bytes"] / n)
        if clean:
            out["extrapolated_100y_hours"] = round(out["wall_s_per_year_mean"] * 100 / 3600, 1)
        out["extrapolated_100y_archive_gb"] = round(out["bytes_per_year_archive"] * 100 / 1e9, 2)
        out["extrapolated_100y_league_gb"] = round(out["bytes_per_year_league"] * 100 / 1e9, 2)
    print(json.dumps(out, indent=1))
    return 0


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    b = sp.add_parser("run")
    b.add_argument("--dir", required=True)
    b.add_argument("--seed", type=int, default=970001)
    b.add_argument("--engine", choices=["spatial", "play"], default="spatial")
    b.add_argument("--until-years", type=int, required=True)
    b.add_argument("--min-free-gb", type=float, help="stop safely (between years, at a closed-year checkpoint) when free disk falls below this")
    b.add_argument("--min-mem-mb", type=float, help="stop safely when available memory falls below this")
    b.add_argument("--after-year-cmd", help="a command (words split like a shell would; {league} is replaced by the league file) run after each closed year has been recorded, outside the timed part; "
                   "a failure is printed and never stops the run. Used to take the identity snapshot (tools/identity_ledger.py) while the year's cards still exist")
    b.add_argument("--max-load", type=float, help="wait (up to an hour) for the one-minute load average to fall to this before each year; years run busier are flagged")
    s = sp.add_parser("summary")
    s.add_argument("--dir", required=True)
    s.add_argument("--max-load", type=float, help="idle threshold used to judge each year when summarising (default 0.5); the flag stored at run time is recomputed from the recorded loads")
    a = ap.parse_args()
    return {"run": bench, "summary": summary}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())

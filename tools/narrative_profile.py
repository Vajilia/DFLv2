#!/usr/bin/env python3
"""Where the narrative generator spends its time, season by season (docs/INCREMENTAL_BUILD_DESIGN_2026-12-18.md): does the cost of ONE season grow with the history before it?

  narrative_profile.py --journal J.journal --out DIR --seasons N [--report FILE]

Runs the real pipeline (src/dflnews/pipeline.run, the real isolated worker) over the first N seasons of a journal file into a NEW archive under DIR, and records for every season the
wall seconds in: the worker calls (by op), Archive.memory, the slice feeder's advance, Archive.add, and the rest (orchestration). Nothing is published; DIR must not exist."""
import argparse, collections, hashlib, json, os, shutil, sys, time

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
for i, x in enumerate(sys.argv):                         # --src DIR: profile another revision's library (read first, before the imports below)
    if x == "--src": sys.path.insert(0, sys.argv[i + 1]); break
else:
    sys.path.insert(0, os.path.join(ROOT, "src"))
from dflnews import archive as A, pipeline as PL, profiles as P, source as S  # noqa: E402


class Limited(S.FileSource):
    def __init__(self, path, n):
        super().__init__(path); self.n = n
    def game_stubs(self): return [r for r in super().game_stubs() if r["season"] <= self.n]
    def trade_weeks(self): return {(s, w) for s, w in super().trade_weeks() if s <= self.n}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--journal", required=True); ap.add_argument("--out", required=True); ap.add_argument("--seasons", type=int, required=True); ap.add_argument("--report"); ap.add_argument("--src")
    a = ap.parse_args()
    os.makedirs(os.path.join(a.out, "work"))
    j = Limited(a.journal, a.seasons)
    clubs = P.load_clubs(os.path.join(ROOT, "data", "season1"))
    cur = [1]; tm = collections.defaultdict(lambda: collections.defaultdict(float)); cnt = collections.defaultdict(lambda: collections.defaultdict(int))
    def timed(label, fn):
        def w(*x, **k):
            t = time.perf_counter()
            try: return fn(*x, **k)
            finally:
                tm[cur[0]][label] += time.perf_counter() - t; cnt[cur[0]][label] += 1
        return w
    orig_call = PL.Worker.call
    def call(self, msg):
        s = msg.get("season") or (msg.get("own") or {}).get("season")
        if s: cur[0] = int(s)
        t = time.perf_counter()
        try: return orig_call(self, msg)
        finally:
            tm[cur[0]]["worker:" + msg["op"]] += time.perf_counter() - t; cnt[cur[0]]["worker:" + msg["op"]] += 1
    PL.Worker.call = call
    A.Archive.memory = timed("memory", A.Archive.memory); A.Archive.add = timed("archive_add", A.Archive.add)
    j.advance = timed("advance", j.advance); j.full = timed("full_row", j.full)
    seasons = sorted({r["season"] for r in j.game_stubs()})
    t0 = time.perf_counter()
    PL.run(j, os.path.join(a.out, "narrative.db"), os.path.join(a.out, "work"), clubs, P.outlets(clubs), close_seasons=tuple(seasons))
    total = time.perf_counter() - t0
    rows = []
    for s in sorted(tm):
        d = {k: round(v, 3) for k, v in tm[s].items()}
        rows.append({"season": s, "measured_s": round(sum(tm[s].values()), 2), "by": d, "calls": dict(cnt[s])})
    arc = A.Archive(os.path.join(a.out, "narrative.db")); h = hashlib.sha256(); n = 0
    for i in arc.items():                                 # the same digest as tools/run_narrative.py
        h.update(json.dumps(i, sort_keys=True, separators=(",", ":")).encode()); n += 1
    arc.close()
    rep = {"seasons": a.seasons, "total_s": round(total, 1), "items": n, "narrative_digest": h.hexdigest(), "library": os.path.dirname(A.__file__), "per_season": rows}
    shutil.rmtree(os.path.join(a.out, "work"), ignore_errors=True)
    if a.report:
        with open(a.report, "w") as f: json.dump(rep, f, indent=1)
    print("total %.1fs  items %d  digest %s  library %s" % (total, n, h.hexdigest()[:16], os.path.dirname(A.__file__)))
    for r in rows:
        top = sorted(r["by"].items(), key=lambda kv: -kv[1])[:3]
        print("season %3d  %6.1fs  %s" % (r["season"], r["measured_s"], "  ".join("%s=%.1f" % kv for kv in top)))


if __name__ == "__main__":
    main()

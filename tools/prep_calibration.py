#!/usr/bin/env python3
"""Game-level calibration of the experimental institutional-preparation edge (experiment branch only; nothing adopted).

  python3 -I tools/prep_calibration.py batch --dir <private dir> --chunks 10 --pairs 400 --budget 540      # resumable (tools/jobrunner.py)
  python3 -I tools/prep_calibration.py analyze <private dir> --out <private dir>/analysis.json                # technical detail, PRIVATE

Design: disposable synthetic league (seed 5), the prepared club A and an opponent B drawn at random; each pair is played at A's home, away, and neutral, and at every setting
with the SAME random seed (paired design). Mechanisms (per venue, in z): offensive (s, 0), defensive (0, s), balanced (s/2, s/2). Strengths s in GRID. Every record is a paired
difference against the same game without preparation. Detailed output is private (it contains measured advantages); this file never prints any."""
import argparse
import json
import math
import os
import random
import statistics as S
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
GRID = (0.15, 0.3, 0.5, 0.8)
MECH = {"off": lambda s: (s, 0.0), "def": lambda s: (0.0, s), "bal": lambda s: (s / 2, s / 2)}
VENUES = ("home", "away", "neutral")
KEYS = ("pass_yds", "rush_yds", "sacks", "ints", "fumbles_lost", "first_downs", "plays", "penalties", "comp", "pass_att", "rush_att", "points")


def _load():
    import random as _r
    from dfl.characters import Creator
    from dfl.engine.game import play_game
    from dfl.engine.squad import Squad
    clubs = [f"C{i:02d}" for i in range(48)]
    pop = Creator(5).founding(2001, clubs)
    sq = {c: Squad(c, pop["clubs"][c]["roster"] + pop["clubs"][c]["ps"]) for c in clubs}
    return clubs, sq, play_game, _r


class _Coach:                                   # the engine reads only .attrs of a staff card; SCH and MGT of 40 / 60 / 80 give bonuses of -0.5 / 0 / +0.5 (the per-coach cap)
    def __init__(self, v):
        self.attrs = {"SCH": v, "MGT": v}


TIERS = (40, 60, 80)                            # low, average, high coaching (offensive and defensive coordinators and head coach all at the tier)


def _staff(tier):
    from dfl.engine.squad import Staff
    c = _Coach(TIERS[tier])
    return Staff(hc=c, oc=c, dc=c)


def _strength(sq):
    z = sq.units()["z"]
    return sum(z[k] for k in ("runblock", "rb", "pro", "qb", "recv", "rdef", "prush", "cover"))


def run(a):
    clubs, sq, play_game, _r = _load()
    rng = _r.Random(a.chunk * 104729 + 17)
    recs = []
    for _ in range(a.pairs):
        A, B = rng.sample(clubs, 2)
        seed = rng.random()
        tA, tB = rng.randrange(3), rng.randrange(3)
        sq[A].staff, sq[B].staff = _staff(tA), _staff(tB)
        for s in sq.values():
            s._units = None
        info = {"tA": tA, "tB": tB, "A": A, "B": B, "strA": _strength(sq[A]), "strB": _strength(sq[B]),
                "cdA": sq[A].units()["z"]["off_coach"] - sq[B].units()["z"]["def_coach"], "cdB": sq[B].units()["z"]["off_coach"] - sq[A].units()["z"]["def_coach"]}
        games = []
        for v in VENUES:
            h, w, neutral = (A, B, False) if v == "home" else (B, A, False) if v == "away" else (A, B, True)
            settings = [("base", 0.0, None)] + [(m, s, MECH[m](s)) for m in MECH for s in GRID]
            for m, s, p in settings:
                for c in sq.values():
                    c.out.clear(); c.new_injuries.clear(); c._units = None; c.prep = None
                if p is not None:
                    sq[A].prep = {x: (p if x == v else (0.0, 0.0)) for x in VENUES}
                r = play_game(sq[h], sq[w], _r.Random(seed), neutral=neutral)
                ia, ib = (0, 1) if h == A else (1, 0)
                games.append([v, m, s, r.score[ia] - r.score[ib], [r.stats[ia].get(k, 0) for k in KEYS], [r.stats[ib].get(k, 0) for k in KEYS], sum(len(x) for x in r.injuries.values())])
        info["g"] = games
        recs.append(info)
    with open(a.out, "w") as f:
        json.dump({"keys": KEYS, "recs": recs}, f)
    return 0


def batch(a):
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import jobrunner as JR
    jobs = [JR.Job("p%02d" % i, [sys.executable, "-I", os.path.abspath(__file__), "run", "--chunk", str(i), "--pairs", str(a.pairs), "--out", "{out}"], "p%02d.json" % i) for i in range(a.chunks)]
    ok = lambda j, p: len(json.load(open(p))["recs"]) == a.pairs
    print(json.dumps(JR.run_jobs(jobs, a.dir, ok, workers=a.workers, budget=a.budget)))
    return 0


def _ms(xs):
    return (S.mean(xs), S.stdev(xs) / math.sqrt(len(xs))) if len(xs) > 1 else (xs[0], float("nan"))


def analyze(a):
    files = sorted(f for f in os.listdir(a.dir) if f.startswith("p") and f.endswith(".json"))
    recs = [r for f in files for r in json.load(open(os.path.join(a.dir, f)))["recs"]]
    keys = json.load(open(os.path.join(a.dir, files[0])))["keys"]
    out = {"pairs": len(recs), "table": {}, "slope": {}}
    tert = lambda vals: (sorted(vals)[len(vals) // 3], sorted(vals)[2 * len(vals) // 3])
    t_str = tert([r["strA"] for r in recs])
    for m in MECH:
        for v in VENUES:
            pts = []
            for s in GRID:
                d, dstat = [], {k: [] for k in keys}
                bystr, bycdA, bycdB = {0: [], 1: [], 2: []}, {0: [], 1: [], 2: []}, {0: [], 1: [], 2: []}
                for r in recs:
                    base = next(g for g in r["g"] if g[0] == v and g[1] == "base")
                    g = next(g for g in r["g"] if g[0] == v and g[1] == m and g[2] == s)
                    dm = g[3] - base[3]
                    d.append(dm)
                    for i, k in enumerate(keys):
                        dstat[k].append(("A_" + k, g[4][i] - base[4][i], "B_" + k, g[5][i] - base[5][i]))
                    bystr[(r["strA"] > t_str[0]) + (r["strA"] > t_str[1])].append(dm)
                    bycdA[r["tA"]].append(dm)
                    bycdB[r["tB"]].append(dm)
                mean, se = _ms(d)
                out["table"][f"{m}|{v}|{s}"] = {"dmargin": [round(mean, 3), round(se, 3)],
                                               "by_strength_tertile": [round(S.mean(x), 3) for x in bystr.values()], "by_A_coaching_tier": [round(S.mean(x), 3) for x in bycdA.values()], "by_B_coaching_tier": [round(S.mean(x), 3) for x in bycdB.values()],
                                               "stat_A": {k: round(S.mean(t[1] for t in dstat[k]), 2) for k in keys}, "stat_B": {k: round(S.mean(t[3] for t in dstat[k]), 2) for k in keys}}
                pts.append((s, mean))
            out["slope"][f"{m}|{v}"] = round(sum(s * y for s, y in pts) / sum(s * s for s, _ in pts), 3)        # least squares through the origin (points of margin per unit of s)
    with open(a.out, "w") as f:
        json.dump(out, f, indent=1)
    print("analysis written (private)")
    return 0


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    r = sp.add_parser("run"); r.add_argument("--chunk", type=int, required=True); r.add_argument("--pairs", type=int, default=400); r.add_argument("--out", required=True)
    b = sp.add_parser("batch"); b.add_argument("--dir", required=True); b.add_argument("--chunks", type=int, default=10); b.add_argument("--pairs", type=int, default=400)
    b.add_argument("--workers", type=int, default=1); b.add_argument("--budget", type=int, default=540)
    z = sp.add_parser("analyze"); z.add_argument("dir"); z.add_argument("--out", required=True)
    a = ap.parse_args()
    return {"run": run, "batch": batch, "analyze": analyze}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())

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


TIER_SETS = {"wide": (40, 60, 80), "realistic": (45, 60, 75)}      # wide: two standard deviations (play-level work); realistic: 1.5 sd of the generated coordinator ratings (mean 60, sd 10, data/characters/PROFILE.csv)
CFG = {"engine": "play", "mechs": list(MECH), "grid": list(GRID), "tiers": "wide"}


def _cfg(a):
    CFG["engine"] = getattr(a, "engine", "play")
    CFG["mechs"] = [m for m in getattr(a, "mechs", ",".join(MECH)).split(",")]
    CFG["grid"] = [float(x) for x in getattr(a, "grid", ",".join(str(g) for g in GRID)).split(",")]
    CFG["tiers"] = getattr(a, "tiers", "wide")


def _load():
    import random as _r
    from dfl.characters import Creator
    from dfl.engine.game import play_game
    from dfl.engine.squad import Squad
    clubs = [f"C{i:02d}" for i in range(48)]
    pop = Creator(5).founding(2001, clubs)
    sq = {c: Squad(c, pop["clubs"][c]["roster"] + pop["clubs"][c]["ps"]) for c in clubs}
    return clubs, sq, play_game, _r


def _cap():
    """Counters from the engine: how much of the intended preparation edge survived the spatial engine's +-1 limit (this process only)."""
    from dfl.engine import game
    return {k: float(v) for k, v in game.PREP_CAP.items()}


class _Coach:                                   # the engine reads only .attrs of a staff card; SCH and MGT of 40 / 60 / 80 give bonuses of -0.5 / 0 / +0.5 (the per-coach cap)
    def __init__(self, v):
        self.attrs = {"SCH": v, "MGT": v}


TIERS = (40, 60, 80)                            # low, average, high coaching (offensive and defensive coordinators and head coach all at the tier)


def _staff(tier):
    from dfl.engine.squad import Staff
    c = _Coach(TIER_SETS[CFG["tiers"]][tier])
    return Staff(hc=c, oc=c, dc=c)


def _strength(sq):
    z = sq.units()["z"]
    return sum(z[k] for k in ("runblock", "rb", "pro", "qb", "recv", "rdef", "prush", "cover"))


def run(a):
    _cfg(a)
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
            settings = [("base", 0.0, None)] + [(m, s, MECH[m](s)) for m in CFG["mechs"] for s in CFG["grid"]]
            for m, s, p in settings:
                for c in sq.values():
                    c.out.clear(); c.new_injuries.clear(); c._units = None; c.prep = None
                if p is not None:
                    sq[A].prep = {x: (p if x == v else (0.0, 0.0)) for x in VENUES}
                r = play_game(sq[h], sq[w], _r.Random(seed), neutral=neutral, spatial=(CFG["engine"] == "spatial"))
                ia, ib = (0, 1) if h == A else (1, 0)
                games.append([v, m, s, r.score[ia] - r.score[ib], [r.stats[ia].get(k, 0) for k in KEYS], [r.stats[ib].get(k, 0) for k in KEYS], sum(len(x) for x in r.injuries.values())])
        info["g"] = games
        recs.append(info)
    with open(a.out, "w") as f:
        json.dump({"keys": KEYS, "recs": recs, "cfg": dict(CFG), "cap": _cap()}, f)
    return 0


ZKEYS = ("runblock", "rb", "pro", "qb", "recv", "rdef", "prush", "cover")
NET_TARGET = {"home": 4.0, "away": 2.0, "neutral": 2.0}         # owner's net-margin targets against an equal opponent (2026-12-10); a normal club is +h at home, -h away, 0 neutral
TARGET_EXTRA = {"home": 2.5, "away": 3.5, "neutral": 2.0}      # net-margin targets minus the engine's measured league home field (about 1.5): owner's net-margin reading, 2026-12-10


def extras(hfa):
    """Extra margin over a normal club needed at each venue, given the engine's league home-field advantage `hfa` (home margin of equal clubs, points)."""
    return {"home": NET_TARGET["home"] - hfa, "away": NET_TARGET["away"] + hfa, "neutral": NET_TARGET["neutral"]}


def solve(analysis_path, hfa=1.5):
    """Strength per mechanism and venue that would give the target extra margin, from the linear slopes of the dose-response (least squares through the origin)."""
    d = json.load(open(analysis_path))
    ex = extras(hfa)
    mechs = sorted({k.split("|")[0] for k in d["slope"]})
    return {"hfa": hfa, "extras": ex, "strengths": {m: {v: round(ex[v] / d["slope"][f"{m}|{v}"], 3) for v in VENUES} for m in mechs}}


def validate_run(a):
    """Paired games at the solved strengths, a larger sample, recording more statistics and A's unit ratings (for positional-importance regressions)."""
    _cfg(a)
    clubs, sq, play_game, _r = _load()
    solved = json.load(open(a.solved))
    strengths = solved.get("strengths", solved)
    rng = _r.Random(a.chunk * 7907 + 5)
    recs = []
    for _ in range(a.pairs):
        A, B = rng.sample(clubs, 2)
        seed = rng.random()
        tA, tB = rng.randrange(3), rng.randrange(3)
        sq[A].staff, sq[B].staff = _staff(tA), _staff(tB)
        for c in sq.values():
            c._units = None
        z = sq[A].units()["z"]
        info = {"tA": tA, "tB": tB, "strA": _strength(sq[A]), "zA": [z[k] for k in ZKEYS], "g": []}
        for v in VENUES:
            h, w, neutral = (A, B, False) if v == "home" else (B, A, False) if v == "away" else (A, B, True)
            for m in ("base",) + tuple(strengths):
                for c in sq.values():
                    c.out.clear(); c.new_injuries.clear(); c._units = None; c.prep = None
                if m != "base":
                    p = MECH[m](strengths[m][v])
                    sq[A].prep = {x: (p if x == v else (0.0, 0.0)) for x in VENUES}
                r = play_game(sq[h], sq[w], _r.Random(seed), neutral=neutral, spatial=(CFG["engine"] == "spatial"))
                ia, ib = (0, 1) if h == A else (1, 0)
                info["g"].append([v, m, r.score[ia] - r.score[ib], [r.stats[ia].get(k, 0) for k in KEYS], [r.stats[ib].get(k, 0) for k in KEYS], sum(len(x) for x in r.injuries.values())])
        recs.append(info)
    with open(a.out, "w") as f:
        json.dump({"keys": KEYS, "zkeys": ZKEYS, "strengths": strengths, "extras": solved.get("extras", TARGET_EXTRA), "recs": recs, "cfg": dict(CFG), "cap": _cap()}, f)
    return 0


def validate_batch(a):
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import jobrunner as JR
    jobs = [JR.Job("v%02d" % i, [sys.executable, "-I", os.path.abspath(__file__), "validate-run", "--chunk", str(i), "--pairs", str(a.pairs), "--solved", a.solved, *_passthru(a), "--out", "{out}"], "v%02d.json" % i) for i in range(a.chunks)]
    ok = lambda j, p: len(json.load(open(p))["recs"]) == a.pairs
    print(json.dumps(JR.run_jobs(jobs, a.dir, ok, workers=a.workers, budget=a.budget)))
    return 0


def validate_analyze(a):
    files = sorted(f for f in os.listdir(a.dir) if f.startswith("v") and f.endswith(".json"))
    docs = [json.load(open(os.path.join(a.dir, f))) for f in files]
    recs = [r for d in docs for r in d["recs"]]
    keys, zkeys = docs[0]["keys"], docs[0]["zkeys"]
    extras_ = docs[0].get("extras", TARGET_EXTRA)
    cap = {k: sum(d.get("cap", {}).get(k, 0) for d in docs) for k in ("plays", "intended", "effective")}
    out = {"pairs": len(recs), "engine": docs[0].get("cfg", {}).get("engine", "play"), "cap_share_of_preparation_kept": (round(cap["effective"] / cap["intended"], 4) if cap["intended"] else None), "strengths": docs[0]["strengths"], "achieved": {}, "distortion": {}, "importance": {}, "by_strength": {}, "by_coach_tier": {}}
    t = sorted(r["strA"] for r in recs)
    cuts = (t[len(t) // 3], t[2 * len(t) // 3])
    def pick(r, v, m):
        return r["_i"][(v, m)]
    for r in recs:
        r["_i"] = {(g[0], g[1]): g for g in r["g"]}
    for m in docs[0]["strengths"]:
        for v in VENUES:
            dm = [pick(r, v, m)[2] - pick(r, v, "base")[2] for r in recs]
            mean, se = _ms(dm)
            out["achieved"][f"{m}|{v}"] = [round(mean, 3), round(se, 3), round(extras_[v], 3)]
            out["by_strength"][f"{m}|{v}"] = [round(S.mean(x for x, r in zip(dm, recs) if (r["strA"] > cuts[0]) + (r["strA"] > cuts[1]) == k), 3) for k in range(3)]
            out["by_coach_tier"][f"{m}|{v}"] = [[round(S.mean(x for x, r in zip(dm, recs) if r["tA"] == a_ and r["tB"] == b_), 2) for b_ in range(3)] for a_ in range(3)]
            d = {}
            for i, k in enumerate(keys):
                d["A_" + k] = round(S.mean(pick(r, v, m)[3][i] - pick(r, v, "base")[3][i] for r in recs), 2)
                d["B_" + k] = round(S.mean(pick(r, v, m)[4][i] - pick(r, v, "base")[4][i] for r in recs), 2)
            d["injuries"] = round(S.mean(pick(r, v, m)[5] - pick(r, v, "base")[5] for r in recs), 3)
            out["distortion"][f"{m}|{v}"] = d
            for j, zk in enumerate(zkeys):                      # does the margin depend on this unit more or less than before? (slope of margin on A's unit rating)
                xs = [r["zA"][j] for r in recs]
                mx = S.mean(xs)
                den = sum((x - mx) ** 2 for x in xs)
                def slope(ys):
                    my = S.mean(ys)
                    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den
                out["importance"].setdefault(f"{m}|{v}", {})[zk] = round(slope([pick(r, v, m)[2] for r in recs]) - slope([pick(r, v, "base")[2] for r in recs]), 3)
    with open(a.out, "w") as f:
        json.dump(out, f, indent=1)
    print("validation analysis written (private)")
    return 0


def _passthru(a):
    return ["--engine", a.engine, "--mechs", a.mechs, "--grid", a.grid, "--tiers", a.tiers]


def batch(a):
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import jobrunner as JR
    jobs = [JR.Job("p%02d" % i, [sys.executable, "-I", os.path.abspath(__file__), "run", "--chunk", str(i), "--pairs", str(a.pairs), *_passthru(a), "--out", "{out}"], "p%02d.json" % i) for i in range(a.chunks)]
    ok = lambda j, p: len(json.load(open(p))["recs"]) == a.pairs
    print(json.dumps(JR.run_jobs(jobs, a.dir, ok, workers=a.workers, budget=a.budget)))
    return 0


def _m(xs):
    return round(S.mean(xs), 3) if xs else None


def _ms(xs):
    return (S.mean(xs), S.stdev(xs) / math.sqrt(len(xs))) if len(xs) > 1 else (xs[0], float("nan"))


def analyze(a):
    files = sorted(f for f in os.listdir(a.dir) if f.startswith("p") and f.endswith(".json"))
    recs = [r for f in files for r in json.load(open(os.path.join(a.dir, f)))["recs"]]
    first = json.load(open(os.path.join(a.dir, files[0])))
    keys = first["keys"]
    cfg = first.get("cfg")
    if not cfg:      # chunk files carry no cfg: read the design from the data itself
        seen = {(g[1], g[2]) for g in recs[0]["g"] if g[1] != "base"}
        cfg = {"mechs": sorted({m for m, _ in seen}, key=lambda m: list(MECH).index(m) if m in MECH else 99),
               "grid": sorted({s for _, s in seen}), "engine": getattr(a, "engine", "play")}
    for r in recs:
        r["_i"] = {(g[0], g[1], g[2]): g for g in r["g"]}
    cap = {k: sum(json.load(open(os.path.join(a.dir, f))).get("cap", {}).get(k, 0) for f in files) for k in ("plays", "intended", "effective")}
    out = {"pairs": len(recs), "engine": cfg.get("engine", "play"), "table": {}, "slope": {}, "cap_share_of_preparation_kept": (round(cap["effective"] / cap["intended"], 4) if cap["intended"] else None)}
    tert = lambda vals: (sorted(vals)[len(vals) // 3], sorted(vals)[2 * len(vals) // 3])
    t_str = tert([r["strA"] for r in recs])
    for m in cfg["mechs"]:
        for v in VENUES:
            pts = []
            for s in cfg["grid"]:
                d, dstat = [], {k: [] for k in keys}
                bystr, bycdA, bycdB = {0: [], 1: [], 2: []}, {0: [], 1: [], 2: []}, {0: [], 1: [], 2: []}
                for r in recs:
                    base = r["_i"][(v, "base", 0.0)]
                    g = r["_i"][(v, m, s)]
                    dm = g[3] - base[3]
                    d.append(dm)
                    for i, k in enumerate(keys):
                        dstat[k].append(("A_" + k, g[4][i] - base[4][i], "B_" + k, g[5][i] - base[5][i]))
                    bystr[(r["strA"] > t_str[0]) + (r["strA"] > t_str[1])].append(dm)
                    bycdA[r["tA"]].append(dm)
                    bycdB[r["tB"]].append(dm)
                mean, se = _ms(d)
                out["table"][f"{m}|{v}|{s}"] = {"dmargin": [round(mean, 3), round(se, 3)],
                                               "by_strength_tertile": [_m(x) for x in bystr.values()], "by_A_coaching_tier": [_m(x) for x in bycdA.values()], "by_B_coaching_tier": [_m(x) for x in bycdB.values()],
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
    def common(x):
        x.add_argument("--engine", choices=["play", "spatial"], default="play"); x.add_argument("--mechs", default=",".join(MECH)); x.add_argument("--grid", default=",".join(str(g) for g in GRID))
        x.add_argument("--tiers", choices=list(TIER_SETS), default="wide")
    r = sp.add_parser("run"); common(r); r.add_argument("--chunk", type=int, required=True); r.add_argument("--pairs", type=int, default=400); r.add_argument("--out", required=True)
    b = sp.add_parser("batch"); common(b); b.add_argument("--dir", required=True); b.add_argument("--chunks", type=int, default=10); b.add_argument("--pairs", type=int, default=400)
    b.add_argument("--workers", type=int, default=1); b.add_argument("--budget", type=int, default=540)
    z = sp.add_parser("analyze"); z.add_argument("dir"); z.add_argument("--out", required=True); z.add_argument("--engine", choices=["play", "spatial"], default="play")
    q = sp.add_parser("solve"); q.add_argument("analysis"); q.add_argument("--out", required=True); q.add_argument("--hfa", type=float, default=1.5, help="measured league home-field advantage (points) for this engine")
    vr = sp.add_parser("validate-run"); common(vr); vr.add_argument("--chunk", type=int, required=True); vr.add_argument("--pairs", type=int, default=400); vr.add_argument("--solved", required=True); vr.add_argument("--out", required=True)
    vb = sp.add_parser("validate-batch"); common(vb); vb.add_argument("--dir", required=True); vb.add_argument("--solved", required=True); vb.add_argument("--chunks", type=int, default=10); vb.add_argument("--pairs", type=int, default=400)
    vb.add_argument("--workers", type=int, default=1); vb.add_argument("--budget", type=int, default=540)
    va = sp.add_parser("validate-analyze"); va.add_argument("dir"); va.add_argument("--out", required=True)
    a = ap.parse_args()
    if a.cmd == "solve":
        json.dump(solve(a.analysis, a.hfa), open(a.out, "w"))
        print("solved strengths written (private)")
        return 0
    return {"run": run, "batch": batch, "analyze": analyze, "validate-run": validate_run, "validate-batch": validate_batch, "validate-analyze": validate_analyze}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Measures the league-wide home-field advantage the engine actually produces (no assumption about its size). Disposable synthetic clubs only; league-wide, so no club-specific result is involved.

  python3 -I tools/measure_home_field.py --engine play --games 20000 --seed 5
  python3 -I tools/measure_home_field.py --engine spatial --games 1600 --seed 5 --procs 1

Each game pairs two different clubs drawn at random; every pair is played at one club's home and at a neutral venue, with the same random seed for both, so the
neutral game is the paired control (its mean margin must be about zero). Output: mean (home - away) points with a standard error, the home win rate, and per-statistic
home-minus-away differences (which show which channels the edge acts through). Prints nothing about any particular club."""
import argparse
import json
import math
import os
import random
import statistics as S
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from dfl.characters import Creator  # noqa: E402
from dfl.engine.game import play_game  # noqa: E402
from dfl.engine.squad import Squad  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--engine", choices=["play", "spatial"])
ap.add_argument("--pair-seed", type=int, default=None, help="seed of the pairings (default: --seed); the clubs always come from --seed so chunks share one league")
ap.add_argument("--out", help="write summary and raw per-game values here (for chunked, resumable runs)")
ap.add_argument("--combine", nargs="+", help="pool raw chunk files written with --out and print the combined summary")
ap.add_argument("--games", type=int, default=2000)
ap.add_argument("--seed", type=int, default=5)
ap.add_argument("--procs", type=int, default=1)
a = ap.parse_args()

if a.combine:
    docs = [json.load(open(p)) for p in a.combine]
    allres = [r for d in docs for r in d["res"]]
    import statistics as S, math  # noqa: E401
    KEYS = ("pass_yds", "rush_yds", "sacks", "ints", "fumbles_lost", "first_downs", "plays", "penalties", "comp", "pass_att", "rush_att")

    def mean_se(xs):
        return S.mean(xs), (S.stdev(xs) / math.sqrt(len(xs)) if len(xs) > 1 else float("nan"))
    hm, hse = mean_se([r["home"]["m"] for r in allres]); nm, nse = mean_se([r["neutral"]["m"] for r in allres]); pd, pse = mean_se([r["home"]["m"] - r["neutral"]["m"] for r in allres])
    print(json.dumps({"engine": docs[0]["engine"], "games": len(allres), "home_margin": [round(hm, 2), round(hse, 2)], "neutral_margin": [round(nm, 2), round(nse, 2)], "paired_home_minus_neutral": [round(pd, 2), round(pse, 2)], "home_win_rate": round(sum(r["home"]["m"] > 0 for r in allres) / len(allres), 3)}, indent=1))
    sys.exit(0)
if not a.engine:
    ap.error("--engine is required unless --combine is used")
clubs = [f"C{i:02d}" for i in range(48)]
pop = Creator(a.seed).founding(2001, clubs)
squads = {c: Squad(c, pop["clubs"][c]["roster"] + pop["clubs"][c]["ps"]) for c in clubs}
KEYS = ("pass_yds", "rush_yds", "sacks", "ints", "fumbles_lost", "first_downs", "plays", "penalties", "comp", "pass_att", "rush_att")


def one(job):
    h, w, seed = job
    out = {}
    for tag, neutral in (("home", False), ("neutral", True)):
        for s in (squads[h], squads[w]):
            s.out.clear(); s.new_injuries.clear(); s._units = None
        r = play_game(squads[h], squads[w], random.Random(seed), spatial=(a.engine == "spatial"), neutral=neutral)
        out[tag] = {"m": r.score[0] - r.score[1], "stats": [{k: r.stats[i].get(k, 0) for k in KEYS} for i in (0, 1)]}
    return out


rng = random.Random((a.pair_seed if a.pair_seed is not None else a.seed) * 7919)
jobs = []
for _ in range(a.games):
    h, w = rng.sample(clubs, 2)
    jobs.append((h, w, rng.random()))
if a.procs > 1:
    import multiprocessing as mp
    with mp.get_context("fork").Pool(a.procs) as pool:
        res = pool.map(one, jobs, chunksize=4)
else:
    res = [one(j) for j in jobs]


def mean_se(xs):
    return S.mean(xs), (S.stdev(xs) / math.sqrt(len(xs)) if len(xs) > 1 else float("nan"))


def summarise(engine, res):
    hm, hse = mean_se([r["home"]["m"] for r in res])
    nm, nse = mean_se([r["neutral"]["m"] for r in res])
    pd, pse = mean_se([r["home"]["m"] - r["neutral"]["m"] for r in res])             # paired: same clubs, same seed
    out = {"engine": engine, "games": len(res), "home_margin": [round(hm, 2), round(hse, 2)], "neutral_margin": [round(nm, 2), round(nse, 2)],
           "paired_home_minus_neutral": [round(pd, 2), round(pse, 2)], "home_win_rate": round(sum(r["home"]["m"] > 0 for r in res) / len(res), 3), "stat_home_minus_away_when_home": {}}
    for k in KEYS:
        d = [r["home"]["stats"][0].get(k, 0) - r["home"]["stats"][1].get(k, 0) for r in res]
        n = [r["neutral"]["stats"][0].get(k, 0) - r["neutral"]["stats"][1].get(k, 0) for r in res]
        out["stat_home_minus_away_when_home"][k] = [round(S.mean(d) - S.mean(n), 2), round(math.sqrt(S.variance(d) / len(d) + S.variance(n) / len(n)), 2)]
    return out


if a.out:
    with open(a.out, "w") as f:
        json.dump({"engine": a.engine, "res": res}, f)
print(json.dumps(summarise(a.engine, res), indent=1))

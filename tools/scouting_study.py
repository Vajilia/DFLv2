#!/usr/bin/env python3
"""Sacramento scouting-advantage study (experiment branch only; see docs/SCOUTING_STUDY_PREREGISTRATION.md).

  python3 -I tools/scouting_study.py run --seed 910001 --mult 0.7 --years 8 --out /tmp/study/m0.70-s910001.json
  python3 -I tools/scouting_study.py report /tmp/study/m*-s*.json

`run` plays one disposable league with the shipped rules (profile "tight", standard cap) and the play-level engine, with only Sacramento's
player-evaluation error scaled by `--mult`, and writes compact per-season facts for Sacramento and league-wide balance. `report` prints AGGREGATES
ONLY (means over seeds and years, paired differences against the control arm, bootstrap intervals); it never prints a single league's seasons.
Disposable leagues use seeds that are not the viewing league's; their files are kept outside the repository.
"""
import argparse
import glob
import json
import os
import random
import statistics as S
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
CLUB = "Sacramento"


def run(a):
    from dfl import fairness as F
    from dfl.year import Universe
    edge = {CLUB: a.mult} if a.mult != 1.0 else None
    u = Universe(os.path.join(ROOT, "data", "season1"), seed=a.seed, profile="tight", spatial=False, scouting_edge=edge)
    rows, t0 = [], time.time()
    for _ in range(a.years):
        rep = u.play_year()
        w = u.world
        rec = rep["result"]["outcome"]["records"]
        strength = {c: F.club_strength(w, c) for c in u.L.clubs}               # all 48 clubs: the league does not play every club every year
        wl = {c: (r.w + 0.5 * r.t) / max(1, r.w + r.l + r.t) for c, r in rec.items()}
        seeds = rep["result"]["outcome"]["seeds"]
        row = {"year": rep["year"], "played": CLUB in rec, "gap": strength[CLUB] - S.mean(strength.values()), "league_sd_winpct": S.pstdev(wl.values()),
               "champion": rep["result"]["coronation_winner"] == CLUB, "playoffs": any(CLUB in v for v in seeds.values())}
        if CLUB in rec:
            r = rec[CLUB]
            row.update({"w": r.w, "l": r.l, "t": r.t, "others_mean_winpct": S.mean(v for c, v in wl.items() if c != CLUB)})
        rows.append(row)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w") as f:
        json.dump({"seed": a.seed, "mult": a.mult, "years": a.years, "seconds": round(time.time() - t0), "rows": rows}, f)
    return 0


def _boot(xs, n=4000, seed=7):
    rng = random.Random(seed)
    m = [S.mean(rng.choice(xs) for _ in xs) for _ in range(n)]
    m.sort()
    return m[int(0.025 * n)], m[int(0.975 * n)]


def report(a):
    runs = {}
    for p in a.files:
        d = json.load(open(p))
        runs.setdefault(d["mult"], {})[d["seed"]] = [r for r in d["rows"] if r["year"] - d["rows"][0]["year"] >= a.burn_in]
    if 1.0 not in runs:
        sys.exit("no control arm (mult 1.0) in the files")
    ctl = runs[1.0]
    out = {}
    for m in sorted(runs, reverse=True):
        seeds = sorted(set(runs[m]) & set(ctl))
        seeds = [s for s in seeds if any(r["played"] for r in runs[m][s]) and any(r["played"] for r in ctl[s])]      # win percentage needs at least one played year in both arms
        if not seeds:
            continue

        def value(r, key):
            if key == "winpct":
                return (r["w"] + 0.5 * r["t"]) / (r["w"] + r["l"] + r["t"])
            if key == "exiled":
                return 0.0 if r["played"] else 1.0
            return float(r[key])

        def per_seed(arm, key):
            """Mean per league. Win percentage uses only the years Sacramento played the regular season (a division's last-place club is exiled and sits out
            the next one); every other measure uses every analysis year, with an exile year counting as no playoff and no title. A league with no value is dropped."""
            out = {}
            for s in seeds:
                rows = [r for r in arm[s] if key != "winpct" or r["played"]]
                if rows:
                    out[s] = S.mean(value(r, key) for r in rows)
            return out
        row = {"seeds": len(seeds), "years_per_seed": len(runs[m][seeds[0]])}
        for key, label in (("winpct", "win_pct_when_playing"), ("playoffs", "playoff_rate"), ("champion", "title_rate"), ("exiled", "exile_rate"), ("gap", "strength_gap")):
            x, c = per_seed(runs[m], key), per_seed(ctl, key)
            x = {k: v for k, v in x.items() if k in c}
            c = {k: v for k, v in c.items() if k in x}
            diffs = [x[k] - c[k] for k in x]
            lo, hi = _boot(diffs)
            row[label] = {"mean": round(S.mean(x.values()), 4), "paired_diff": round(S.mean(diffs), 4), "ci95": [round(lo, 4), round(hi, 4)]}
        row["years_played_share"] = round(S.mean(S.mean(1.0 if r["played"] else 0.0 for r in runs[m][s]) for s in seeds), 3)
        wp = per_seed(runs[m], "winpct")
        row["seed_mean_winpct_sd"] = round(S.pstdev(wp.values()), 4)
        row["share_of_leagues_with_mean_winpct_ge_0.75"] = round(sum(v >= 0.75 for v in wp.values()) / len(seeds), 3)
        row["share_of_leagues_never_in_playoffs"] = round(sum(all(not r["playoffs"] for r in runs[m][s]) for s in seeds) / len(seeds), 3)
        row["league_sd_winpct"] = round(S.mean(S.mean(r["league_sd_winpct"] for r in runs[m][s]) for s in seeds), 4)
        out[str(m)] = row
    if a.detail_out:
        with open(a.detail_out, "w") as f:
            json.dump(out, f, indent=1)
    print(json.dumps(_owner_summary(out, runs, a), indent=1))
    return 0


def _owner_summary(out, runs, a):
    """Spoiler-free verdicts only. The owner has asked not to see Sacramento's rates, frequencies or individual outcomes (2026-12-10).
    Detail goes to --detail-out, for technical use. Reading rules (conventions of this report, not pre-registered):
      effective: yes if the paired win-rate interval lies above zero; no if its upper end is below the pre-registered 'meaningful' threshold (+3.0 points); otherwise inconclusive.
      objectives: judged on the treated arm against the owner's calibration targets (win 50-60%, exile below 1/6, title about 7%); 'undetermined' where the data cannot separate it."""
    arm = out.get("0.5")
    if not arm:
        return {"error": "no treated arm in the files"}
    w = arm["win_pct_when_playing"]["paired_diff"], arm["win_pct_when_playing"]["ci95"]
    lo, hi = w[1]
    effective = "yes" if lo > 0 else ("no" if hi < 0.03 else "inconclusive")
    ctl_seeds = sorted(set(runs[0.5]) & set(runs[1.0]))
    titles = [S.mean(float(r["champion"]) for r in runs[0.5][s]) for s in ctl_seeds]
    tlo, thi = _boot(titles)
    win, exile = arm["win_pct_when_playing"]["mean"], arm["exile_rate"]["mean"]
    if not (0.50 <= win <= 0.60) or exile >= 1 / 6 or tlo > 0.07 or thi < 0.07:
        objectives = "no"
    elif tlo <= 0.07 <= thi and (thi - tlo) < 0.04:
        objectives = "yes"
    else:
        objectives = "undetermined"
    reliable = "sufficient" if effective != "inconclusive" and objectives != "undetermined" else "insufficient"
    return {"mechanism_effective": effective, "broadly_satisfies_objectives": objectives, "evidence": reliable,
            "more_testing_needed": "yes" if reliable == "insufficient" else "no",
            "recommend_adoption": "yes (awaiting owner approval)" if effective == "yes" and objectives == "yes" and reliable == "sufficient" else "no"}


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    r = sp.add_parser("run")
    r.add_argument("--seed", type=int, required=True)
    r.add_argument("--mult", type=float, default=1.0)
    r.add_argument("--years", type=int, default=8)
    r.add_argument("--out", required=True)
    p = sp.add_parser("report")
    p.add_argument("files", nargs="+")
    p.add_argument("--burn-in", type=int, default=2)
    p.add_argument("--detail-out", help="write the full technical report here (restricted; not for owner-facing use)")
    a = ap.parse_args()
    return run(a) if a.cmd == "run" else report(a)


if __name__ == "__main__":
    sys.exit(main())

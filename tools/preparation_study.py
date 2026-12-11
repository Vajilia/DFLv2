#!/usr/bin/env python3
"""Sacramento balanced-institutional-preparation league study (experiment branch only; see docs/PREPARATION_LONG_HORIZON_PLAN.md).

Same design, file format and owner-facing reading rules as tools/scouting_study.py, so the same tested report applies. The arm code is kept in the field `mult`:
1.0 = control (shipped league, no preparation), 0.5 = treated arm (Sacramento carries balanced preparation at the fixed strengths in --strengths). Control files made
by the scouting study (same engine, same seeds) are interchangeable with control files made here, because a control league is the shipped league either way.

  python3 -I tools/preparation_study.py run --seed 930001 --mult 0.5 --years 8 --strengths solved.json --out /tmp/study/m0.5-s930001.json
  python3 -I tools/preparation_study.py report /tmp/study/m*-s*.json --analysis stage2-independent-validation

`run` plays one disposable league with the shipped rules (profile "tight", standard cap) and the play-level engine, with only Sacramento's
player-evaluation error scaled by `--mult`, and writes compact per-season facts for Sacramento and league-wide balance. `report` prints only the owner-facing
verdict words (no figures); full aggregates go to --detail-out, a private path outside the repository. `batch` runs a seed range resumably (see tools/jobrunner.py).
Disposable leagues use seeds that are not the viewing league's; their files are kept outside the repository.
"""
import argparse
import glob
import json
import math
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
    prep = None
    if a.mult != 1.0:                                  # treated arm: a FIXED institutional property of the club; never adjusted from results
        st = json.load(open(a.strengths))["strengths"]["bal"]
        prep = {CLUB: {v: (st[v] / 2, st[v] / 2) for v in ("home", "away", "neutral")}}
    u = Universe(os.path.join(ROOT, "data", "season1"), seed=a.seed, profile="tight", spatial=False, preparation=prep)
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
            alo, ahi = _boot(list(x.values()))                       # resampling LEAGUES: consecutive seasons of one league are correlated, so the league is the unit
            row[label] = {"mean": round(S.mean(x.values()), 4), "paired_diff": round(S.mean(diffs), 4), "ci95": [round(lo, 4), round(hi, 4)], "arm_ci95": [round(alo, 4), round(ahi, 4)]}
        row["years_played_share"] = round(S.mean(S.mean(1.0 if r["played"] else 0.0 for r in runs[m][s]) for s in seeds), 3)
        wp = per_seed(runs[m], "winpct")
        row["seed_mean_winpct_sd"] = round(S.pstdev(wp.values()), 4)
        row["share_of_leagues_with_mean_winpct_ge_0.75"] = round(sum(v >= 0.75 for v in wp.values()) / len(seeds), 3)
        row["share_of_leagues_never_in_playoffs"] = round(sum(all(not r["playoffs"] for r in runs[m][s]) for s in seeds) / len(seeds), 3)
        row["league_sd_winpct"] = round(S.mean(S.mean(r["league_sd_winpct"] for r in runs[m][s]) for s in seeds), 4)
        row["diagnostics"] = _dependence(runs[m], seeds)
        out[str(m)] = row
    if a.detail_out:
        if os.path.abspath(a.detail_out).startswith(ROOT + os.sep):
            sys.exit("refusing to write detailed results inside the repository; use a private directory")
        with open(a.detail_out, "w") as f:
            json.dump(out, f, indent=1)
    print(json.dumps(_owner_summary(out, runs, a), indent=1))
    return 0


def _dependence(arm_runs, seeds):
    """Technical diagnostics of within-league dependence (detail file only): lag-1 autocorrelation of yearly win rate inside leagues, and the share of
    win-rate variance that lies between leagues (intraclass correlation, one-way ANOVA)."""
    series = []
    for sd in seeds:
        v = [(r["w"] + 0.5 * r["t"]) / (r["w"] + r["l"] + r["t"]) for r in arm_runs[sd] if r["played"]]
        if len(v) >= 3:
            series.append(v)
    if len(series) < 3:
        return {}
    num = den = 0.0
    for v in series:
        mu = S.mean(v)
        num += sum((a - mu) * (b - mu) for a, b in zip(v, v[1:]))
        den += sum((a - mu) ** 2 for a in v)
    k, n = len(series), S.mean(len(v) for v in series)
    grand = S.mean(x for v in series for x in v)
    msb = n * sum((S.mean(v) - grand) ** 2 for v in series) / (k - 1)
    msw = sum((x - S.mean(v)) ** 2 for v in series for x in v) / (k * (n - 1))
    return {"lag1_autocorr_winpct": round(num / den, 3) if den else None, "icc_winpct": round(max(0.0, (msb - msw) / (msb + (n - 1) * msw)), 3)}


def cluster_rate_ci(counts, alpha=0.05):
    """Interval for an event rate when the events come in leagues of correlated seasons. `counts` is a list of (events, seasons) per league.
    Resamples whole leagues (the unit that is independent) and returns the WIDER of that interval and the exact binomial interval that would hold if
    every season were independent. Taking the wider is deliberately conservative, because a bootstrap over a few dozen leagues is unreliable for rare events."""
    rng = random.Random(11)
    rates = []
    for _ in range(4000):
        pick = [rng.choice(counts) for _ in counts]
        rates.append(sum(e for e, _ in pick) / sum(n for _, n in pick))
    rates.sort()
    blo, bhi = rates[int(0.025 * len(rates))], rates[int(0.975 * len(rates))]
    elo, ehi = _binom_ci(sum(e for e, _ in counts), sum(n for _, n in counts), alpha)
    return min(blo, elo), max(bhi, ehi)


def _binom_ci(k, n, alpha=0.05):
    """Exact (Clopper-Pearson) interval for k events in n league-years. Used for the title target because titles are rare and a bootstrap over a few dozen leagues is unreliable."""
    def pmf(i, p):
        if p <= 0.0:
            return 1.0 if i == 0 else 0.0
        if p >= 1.0:
            return 1.0 if i == n else 0.0
        return math.exp(math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * math.log(p) + (n - i) * math.log(1 - p))

    def cdf(x, p):                                 # P(X <= x)
        return sum(pmf(i, p) for i in range(0, x + 1))

    def solve(f, target):                          # f decreasing in p; find p with f(p) = target
        lo, hi = 0.0, 1.0
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if f(mid) > target else (lo, mid)
        return (lo + hi) / 2
    lower = 0.0 if k == 0 else _cp_lower(k, n, alpha, cdf)
    upper = 1.0 if k == n else solve(lambda p: cdf(k, p), alpha / 2)
    return lower, upper


def _cp_lower(k, n, alpha, cdf):
    lo, hi = 0.0, 1.0
    for _ in range(60):                            # P(X >= k | p) increases with p; want it equal to alpha/2
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if 1 - cdf(k - 1, mid) > alpha / 2 else (mid, hi)
    return (lo + hi) / 2


def _owner_summary(out, runs, a):
    """Spoiler-free verdicts only. The owner has asked not to see Sacramento's rates, frequencies or individual outcomes (2026-12-10).
    Detail goes to --detail-out, outside the repository. Reading rules below are conventions of this report, NOT part of the pre-registration, which is unchanged.
    Conclusion (mechanism_effective), using the paired win-rate and playoff-rate intervals:
      effective     the win-rate interval lies above zero (an advantage is evident) and the treated arm broadly meets the owner's targets;
      excessive     an advantage is evident and the treated arm is stronger than the target range;
      insufficient  an advantage is evident but the treated arm does not meet the targets;
      ineffective   sufficient evidence of NO meaningful advantage: both upper ends are below the pre-registered thresholds (+3.0 win points, +8 playoff points);
      inconclusive  anything else (the evidence cannot separate these cases).
    Objectives (treated arm), each judged from an interval over LEAGUES (consecutive seasons of a league are correlated, so seasons are never treated as independent):
      win rate must lie within 50-60%, exile below 1/6, title within 5-9% (owner clarification of 2026-12-10, centred on 7%; the earlier strict reading is selectable with --targets owner-2026-12-10a). 'no' if any interval excludes its target, 'yes' only if every target is met with a tight interval,
      otherwise 'undetermined'."""
    arm = out.get("0.5")
    if not arm:
        return {"error": "no treated arm in the files"}
    wlo, whi = arm["win_pct_when_playing"]["ci95"]
    plo, phi = arm["playoff_rate"]["ci95"]
    seeds = sorted(set(runs[0.5]) & set(runs[1.0]))
    tlo, thi = cluster_rate_ci([(int(sum(bool(r["champion"]) for r in runs[0.5][s])), len(runs[0.5][s])) for s in seeds])
    (w_lo, w_hi), (e_lo, e_hi) = arm["win_pct_when_playing"]["arm_ci95"], arm["exile_rate"]["arm_ci95"]
    marks = [("no" if (w_hi < 0.50 or w_lo > 0.60) else "yes" if (w_lo >= 0.50 and w_hi <= 0.60) else "undetermined"),
             ("no" if e_lo >= 1 / 6 else "yes" if e_hi < 1 / 6 else "undetermined"),
             title_mark(tlo, thi, a.targets)]
    objectives = "no" if "no" in marks else ("yes" if all(m == "yes" for m in marks) else "undetermined")
    win = arm["win_pct_when_playing"]["mean"]
    if wlo > 0:
        conclusion = "excessive" if win > 0.60 else ("effective" if objectives == "yes" else ("insufficient" if objectives == "no" else "inconclusive"))
    else:
        conclusion = "ineffective" if (whi < 0.03 and phi < 0.08) else "inconclusive"
    reliable = "sufficient" if conclusion != "inconclusive" and objectives != "undetermined" else "insufficient"
    return {"analysis": a.analysis, "owner_targets": a.targets, "mechanism_effective": conclusion, "broadly_satisfies_objectives": objectives, "evidence": reliable,
            "more_testing_needed": "yes" if reliable == "insufficient" else "no",
            "recommend_adoption": "yes (awaiting owner approval)" if conclusion == "effective" and reliable == "sufficient" else "no"}


TARGETS = ("owner-2026-12-10b", "owner-2026-12-10a")      # b: title range 5-9% (owner clarification, recorded before Stage 2 was examined); a: title read as exactly 7%


def title_mark(lo, hi, targets):
    if targets == "owner-2026-12-10a":
        return "no" if (lo > 0.07 or hi < 0.07) else "yes" if (hi - lo) < 0.04 else "undetermined"
    return "no" if (hi < 0.05 or lo > 0.09) else "yes" if (lo >= 0.05 and hi <= 0.09) else "undetermined"


ANALYSES = ("stage1-preregistered", "stage2-independent-validation", "pooled-exploratory")


def _result_ok(job, path):
    """A finished league file is valid only if it parses, matches its job, and holds every analysis year with the fields the report reads."""
    d = json.load(open(path))
    need = {"year", "played", "gap", "league_sd_winpct", "champion", "playoffs"}
    return (d.get("seed") == job.seed and d.get("mult") == job.mult and d.get("years") == job.years and len(d["rows"]) == job.years
            and all(need <= set(r) and (not r["played"] or {"w", "l", "t"} <= set(r)) for r in d["rows"]))


def batch(a):
    """Run (or resume) every missing league in a seed range for both arms. Prints counts only."""
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import jobrunner as JR
    lo, hi = (int(x) for x in a.seeds.split("-"))
    jobs = []
    for seed in range(lo, hi + 1):
        for mult in (float(m) for m in a.mults.split(",")):
            j = JR.Job("m%s-s%d" % (mult, seed), [sys.executable, "-I", os.path.abspath(__file__), "run", "--seed", str(seed), "--mult", str(mult), "--years", str(a.years), "--out", "{out}"] + (["--strengths", a.strengths] if a.strengths else []), "m%s-s%d.json" % (mult, seed))
            j.seed, j.mult, j.years = seed, mult, a.years
            jobs.append(j)
    print(json.dumps(JR.run_jobs(jobs, a.dir, _result_ok, workers=a.workers, budget=a.budget)))
    return 0


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    r = sp.add_parser("run")
    r.add_argument("--seed", type=int, required=True)
    r.add_argument("--mult", type=float, default=1.0)
    r.add_argument("--years", type=int, default=8)
    r.add_argument("--out", required=True)
    r.add_argument("--strengths", help="solved preparation strengths (JSON from prep_calibration.py solve); needed for the treated arm")
    p = sp.add_parser("report")
    p.add_argument("files", nargs="+")
    p.add_argument("--burn-in", type=int, default=2)
    p.add_argument("--detail-out", help="write the full technical report here (a private path OUTSIDE the repository; not for owner-facing use)")
    p.add_argument("--targets", choices=TARGETS, default=TARGETS[0], help="owner target version; the default is the latest (title range 5-9%)")
    p.add_argument("--analysis", choices=ANALYSES, required=True, help="what this analysis is: the pre-registered stage 1, the independent stage 2 validation, or pooled/exploratory")
    b = sp.add_parser("batch")
    b.add_argument("--seeds", required=True, help="first-last, e.g. 930001-930048")
    b.add_argument("--mults", default="1.0,0.5")
    b.add_argument("--years", type=int, default=8)
    b.add_argument("--dir", required=True)
    b.add_argument("--strengths", help="solved preparation strengths for the treated arm")
    b.add_argument("--workers", type=int, default=2)
    b.add_argument("--budget", type=int, default=540, help="seconds; no job starts unless expected to finish inside it")
    a = ap.parse_args()
    return {"run": run, "report": report, "batch": batch}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())

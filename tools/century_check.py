#!/usr/bin/env python3
"""League-wide continuity and consistency check of a permanent game archive (read-only). Reports only league-wide quantities: nothing per franchise.

  century_check.py --archive A [--out report.json]

Per game: the final score equals the team lines' points and those equal the scoring rule; the winner and tie flag agree with the score; the player lines add up to the
team lines (passing, rushing, completions, attempts, carries, sacks, interceptions, field goals); the recorded number of traces equals the traces stored.
Per archive: game ids unique, dates never going back in event order, seasons contiguous, dates move forward season to season and never go back within a season, games per kind per
season. Per season: league scoring, home-win share, tie share and play counts, and their drift (first third against last third, in standard errors) so that a slow
change over a century is visible.
"""
import argparse
import collections
import json
import math
import sqlite3
import statistics
import sys
import zlib

PAIRS = [("pass_yds", "pass_yds"), ("rush_yds", "rush_yds"), ("comp", "comp"), ("att", "pass_att"), ("car", "rush_att"), ("sack", "sacks"), ("int", "ints"), ("fg_made", "fg_made"), ("rec", "comp")]


def check_game(rec, problems, gid):
    sc, st = rec["score"], rec["stats"]
    for i in (0, 1):
        if sc[i] != st[i]["points"]:
            problems["score_vs_team_points"].append(gid)
        want = 6 * st[i]["td"] + 3 * st[i]["fg_made"] + st[i]["pat_made"] + 2 * st[i]["two_made"] + 2 * st[i]["safeties"]
        if want != st[i]["points"]:
            problems["points_rule"].append(gid)
    tie = sc[0] == sc[1]
    if bool(rec["tie"]) != tie:
        problems["tie_flag"].append(gid)
    if not tie and rec.get("winner") != (rec["home"] if sc[0] > sc[1] else rec["away"]):
        problems["winner"].append(gid)
    if tie and rec.get("winner"):
        problems["winner"].append(gid)
    tot = collections.Counter()
    for line in rec["players"].values():
        for k, v in line.items():
            tot[k] += v
    for pk, tk in PAIRS:
        if abs(tot[pk] - (st[0][tk] + st[1][tk])) > 1e-6:
            problems["player_lines_vs_team"].append((gid, pk))


def drift(values):
    """(mean of first third, mean of last third, difference in standard errors) of a per-season series."""
    n = len(values)
    if n < 9:
        return None
    a, b = values[: n // 3], values[-(n // 3):]
    se = math.sqrt(statistics.pvariance(a) / len(a) + statistics.pvariance(b) / len(b)) or 1e-12
    return {"first_third": round(statistics.mean(a), 4), "last_third": round(statistics.mean(b), 4), "diff_in_se": round((statistics.mean(b) - statistics.mean(a)) / se, 2)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--archive", required=True)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    db = sqlite3.connect(f"file:{a.archive}?mode=ro", uri=True)
    problems = collections.defaultdict(list)
    seen, kinds = set(), collections.defaultdict(collections.Counter)
    per = collections.defaultdict(lambda: {"pts": 0, "g": 0, "home_w": 0, "dec": 0, "tie": 0, "plays": 0, "reg": 0})
    dates = collections.defaultdict(lambda: [None, None])   # (season, calendar) -> [first, last] date
    traces = dict(db.execute("SELECT game_id, COUNT(*) FROM traces GROUP BY game_id"))
    n = 0
    for gid, season, seq, kind, z, nt in db.execute("SELECT game_id, season, seq, kind, payload, n_traces FROM games ORDER BY seq"):
        n += 1
        if gid in seen:
            problems["duplicate_gid"].append(gid)
        seen.add(gid)
        # `seq` is the league event a game belongs to (many games share one, events without games leave gaps); games are read in event order, so a game recorded
        # under an earlier event than its date allows shows up as date_back below
        rec = json.loads(zlib.decompress(z))
        kinds[season][kind] += 1
        check_game(rec, problems, gid)
        if rec.get("engine") == "spatial" and traces.get(gid, 0) != nt:
            problems["trace_count"].append(gid)
        grp = "tour" if kind == "tour" else "league"        # the Ambassador Tour runs on its own calendar inside the year
        d = dates[(season, grp)]
        if d[1] and rec["date"] < d[1]:
            problems["date_back"].append(gid)
        d[0] = d[0] or rec["date"]
        d[1] = max(d[1] or rec["date"], rec["date"])
        if kind == "regular":
            s = per[season]
            s["g"] += 1
            s["pts"] += sum(rec["score"])
            s["plays"] += sum(x["plays"] for x in rec["stats"])
            if rec["score"][0] == rec["score"][1]:
                s["tie"] += 1
            elif not rec.get("neutral"):
                s["dec"] += 1
                s["home_w"] += rec["score"][0] > rec["score"][1]
    db.close()
    seasons = sorted(kinds)
    if seasons != list(range(seasons[0], seasons[-1] + 1)):
        problems["season_gap"].append(seasons)
    for s0, s1 in zip(seasons, seasons[1:]):
        if dates[(s1, "league")][0] <= dates[(s0, "league")][1]:
            problems["season_dates_overlap"].append((s0, s1))
    series = {"points_per_game": [], "home_win_share": [], "tie_share": [], "plays_per_game": []}
    for s in seasons:
        p = per[s]
        if p["g"]:
            series["points_per_game"].append(p["pts"] / p["g"])
            series["home_win_share"].append(p["home_w"] / p["dec"] if p["dec"] else 0.5)
            series["tie_share"].append(p["tie"] / p["g"])
            series["plays_per_game"].append(p["plays"] / p["g"])
    kind_counts = collections.Counter(tuple(sorted(c.items())) for s, c in kinds.items() if s != seasons[-1])
    rep = {"games": n, "seasons": [seasons[0], seasons[-1]], "problems": {k: {"count": len(v), "first": v[:3]} for k, v in problems.items()}, "ok": not problems,
           "games_per_kind_per_closed_season": [{"counts": dict(k), "seasons": c} for k, c in kind_counts.most_common()],
           "league_drift": {k: drift(v) for k, v in series.items()}, "league_average": {k: round(statistics.mean(v), 4) for k, v in series.items() if v}}
    print(json.dumps(rep, indent=1))
    if a.out:
        with open(a.out, "w") as f:
            json.dump(rep, f, indent=1)
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

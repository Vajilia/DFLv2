"""A synthetic multi-season journal for the narrative tests: real club abbreviations (data/season1/TEAMS.csv), made-up results, box scores that pass the public schema check.
Not a simulation: only a stand-in with the right shape, so the narrative's boundaries can be tested without running the engine."""
import copy
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from dflsite import journal as J  # noqa: E402
from dflsite import stats as S  # noqa: E402
from dflnews import profiles as P  # noqa: E402

CLUBS = P.load_clubs(os.path.join(ROOT, "data", "season1"))
ABBRS = sorted(CLUBS)
# games of a week, by kickoff group: Saturday afternoon (Ambassador Tour games), Saturday night, Sunday morning, afternoon, evening, Monday night
LAYOUT = ["1satA"] * 2 + ["2satN"] * 2 + ["3sunM"] * 6 + ["4sunA"] * 6 + ["5sunE"] * 6 + ["6mon"] * 2


def pairs(week):
    """Circle-method round robin of the 48 clubs; `week` picks the round."""
    ring = ABBRS[1:]
    k = (week - 1) % len(ring)
    ring = ring[-k:] + ring[:-k] if k else ring
    seq = [ABBRS[0]] + ring
    return [(seq[i], seq[-1 - i]) for i in range(len(seq) // 2)]


def points(rng):
    a, b = rng.randint(0, 4), rng.randint(0, 3)
    return 7 * a + 3 * b, a, b


def make_box(season, week, idx, slot, home, away, rng, kind):
    hp, ha, hb = points(rng)
    ap, aa, ab = points(rng)
    gid = f"S{season:03d}/{'reg' if kind == 'regular' else 'tour'}:w{week:02d}:g{idx:02d}"
    plays, sbp = [], {"home": [0, 0, 0, 0], "away": [0, 0, 0, 0]}
    for side, a, b in (("home", ha, hb), ("away", aa, ab)):
        abbr = home if side == "home" else away
        base = 1000 + ABBRS.index(abbr) * 10
        for i in range(a):
            per = rng.randint(1, 4)
            who = {"id": base + 1 + (i % 2), "name": f"{abbr} Scorer {1 + (i % 2)}", "pos": "RB"}
            plays.append({"period": per, "clock": 600 - 37 * i, "team": side, "kind": "touchdown", "points": 6, "player": who})
            plays.append({"period": per, "clock": 600 - 37 * i, "team": side, "kind": "extra point", "points": 1, "player": {"id": base + 9, "name": f"{abbr} Kicker", "pos": "K"}, "good": True})
            sbp[side][per - 1] += 7
        for i in range(b):
            per = rng.randint(1, 4)
            plays.append({"period": per, "clock": 300 - 41 * i, "team": side, "kind": "field goal", "points": 3, "player": {"id": base + 9, "name": f"{abbr} Kicker", "pos": "K"}, "good": True})
            sbp[side][per - 1] += 3
    plays.sort(key=lambda p: (p["period"], -p["clock"], p["team"]))
    tk = {k: 0 for k in S.TEAM_KEYS}

    def stats(points_):
        t = dict(tk)
        t.update(points=points_, plays=55, drives=10, pass_yds=rng.randint(120, 330), rush_yds=rng.randint(40, 190), ints=rng.randint(0, 2), fumbles_lost=rng.randint(0, 1), sacks=rng.randint(0, 4))
        return t
    winner = "home" if hp > ap else "away" if ap > hp else None
    return {"format": S.FORMAT, "format_version": S.VERSION, "kind": "box", "gid": gid, "id": S.slug(gid), "season": season, "game_kind": kind, "stat_group": "regular" if kind == "regular" else "tour",
            "date": "2000-01-01", "kickoff": "17:30", "neutral": False,
            "teams": {"home": {"abbr": home, "city": CLUBS[home]["city"], "name": CLUBS[home]["name"]}, "away": {"abbr": away, "city": CLUBS[away]["city"], "name": CLUBS[away]["name"]}},
            "final": {"home": hp, "away": ap}, "periods": 4, "tie": hp == ap, "winner": winner, "scoring_by_period": sbp, "scoring_plays": plays,
            "team_stats": {"home": stats(hp), "away": stats(ap)}, "penalties": None, "players": {"home": [], "away": [], "unattributed": []}, "drives": None,
            "integrity": {"scoring_matches_final": True, "yards_match_team": True, "plays_match_team": True, "drives_match_team": True}, "notes": []}


def build(seasons=2, weeks=8, seed=1):
    j = J.Journal()
    for season in range(1, seasons + 1):
        for week in range(1, weeks + 1):
            rows = []
            for idx, ((a, b), slot) in enumerate(zip(pairs(week), LAYOUT), 1):
                home, away = (a, b) if (season + week + idx) % 2 == 0 else (b, a)
                kind = "tour" if slot == "1satA" else "regular"
                rng = random.Random(seed * 1000003 + season * 10007 + week * 101 + idx)
                box = make_box(season, week, idx, slot, home, away, rng, kind)
                S.check_public(box)
                data = {"gid": box["gid"], "game_kind": kind, "stat_group": box["stat_group"], "home": home, "away": away, "final": box["final"], "periods": 4, "box": box}
                rows.append((J.step_id(season, week, slot), box["gid"], data))
            for step, gid, data in sorted(rows, key=lambda r: (r[0], r[1])):
                j.append(step, "game", season, data)
    return j


def altered(journal, gid, home_points, away_points):
    """A copy of the journal in which one game ended differently (the box's score, winner and scoring are rewritten consistently)."""
    out = J.Journal()
    for r in journal.rows:
        d = copy.deepcopy(r["data"])
        if r["kind"] == "game" and d["gid"] == gid:
            b = d["box"]
            b["final"] = {"home": home_points, "away": away_points}
            b["tie"] = home_points == away_points
            b["winner"] = "home" if home_points > away_points else "away" if away_points > home_points else None
            b["scoring_plays"] = []
            b["scoring_by_period"] = {"home": [home_points, 0, 0, 0], "away": [away_points, 0, 0, 0]}
            b["team_stats"]["home"]["points"], b["team_stats"]["away"]["points"] = home_points, away_points
            d["final"] = b["final"]
        out.append(r["step"], r["kind"], r["season"], d)
    return out


def build_with_league_activity(seasons=2, weeks=8, seed=1):
    """The synthetic games plus real transaction rows (a ledger-only league's first four weeks, in season 1) and real honors rows (season 3's, relabelled to season 1 and 2 so that
    they fall inside the synthetic seasons). Fixtures: tests/fixtures/journal_v1."""
    import gzip
    import json
    games = build(seasons, weeks, seed)
    fx = os.path.join(ROOT, "tests", "fixtures", "journal_v1")
    with gzip.open(os.path.join(fx, "ledger_excerpt.json.gz")) as f:
        led = json.loads(f.read())
    tx = J.from_ledger_events(led["events"], led["abbr"], lambda pid: (led["identity"][str(pid)]["name"], led["identity"][str(pid)]["pos"]) if str(pid) in led["identity"] else None)
    with gzip.open(os.path.join(fx, "honors_excerpt.json.gz")) as f:
        docs = json.loads(f.read())
    hon = J.Journal()
    for season in range(1, seasons + 1):
        relabelled = []
        for d in docs:
            d = dict(d)
            d["season"] = season
            relabelled.append(d)
        for r in J.from_honors_docs(relabelled).rows:
            if r["data"]["award"] in ("tour_ring", "tiara") and r["season"] == season and not any(x["step"] == r["step"] and x["data"]["award"] == r["data"]["award"] for x in hon.rows):
                hon.append(r["step"], r["kind"], r["season"], r["data"])
    return J.merge(games, tx, hon)

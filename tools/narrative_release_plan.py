#!/usr/bin/env python3
"""When each story of a built season may go public (prototype for the daemon's narrative reveals; reads private files, writes one JSON file, publishes nothing).

  narrative_release_plan.py --root BROADCAST_ROOT --journal JOURNAL --narrative NARRATIVE.db --out PLAN.json

The broadcast store (plan and builds) says when each game of the season is public: its window's actual start (overruns applied) plus the game's length and the viewer delay.
`dflnews.release` turns that into the earliest time of every journal step (the latest release of any game at that step or before), raised for steps whose subject is public later
(the first window of a week for the league activities before Saturday; the honors parts for the Bowl's and the year's close). Each story gets the time of its step. The output lists
every story id with its release second and runs the property check: no story is scheduled before a game it may use. Exit 0 only when the check finds nothing.
"""
import argparse
import json
import math
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
from dflnews import release as R  # noqa: E402
from dflsite import broadcast as B  # noqa: E402
from dflsite import journal as J  # noqa: E402
from dflsite import season as S  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", required=True)
    ap.add_argument("--journal", required=True)
    ap.add_argument("--narrative", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    store = os.path.join(a.root, "store")
    plan, builds = B.get(os.path.join(store, "plan.json")), B.get(os.path.join(store, "builds.json"))
    view = S.materialize(plan, builds)
    if not view.complete:
        raise SystemExit("the season is not completely built: %s" % view.horizon_why)
    release_s = {}
    for w in view.windows:
        for g in w["games"]:
            rec = builds["games"][g["gid"]]
            release_s[g["gid"]] = w["start_s"] + math.ceil(rec["length_s"] + rec["delay_s"])
    jdb = sqlite3.connect(f"file:{a.journal}?mode=ro", uri=True)
    game_steps = {json.loads(b)["gid"]: st for st, b in jdb.execute("SELECT step, body FROM journal WHERE kind = 'game'")}
    jdb.close()
    missing = [g for g in game_steps if g not in release_s]
    if missing:
        raise SystemExit("journal games the broadcast does not schedule: %s" % missing[:3])
    ndb = sqlite3.connect(f"file:{a.narrative}?mode=ro", uri=True)
    items = [(iid, step, kind) for iid, step, kind in ndb.execute("SELECT id, step, kind FROM items ORDER BY n")]
    ndb.close()
    non_game_steps = sorted({s for _, s, _ in items} - set(game_steps.values()))
    times = R.step_release_times(game_steps, release_s, extra_steps=non_game_steps)
    first_of_week = {}
    for g, st in game_steps.items():
        wk = int(st[6:8])
        first_of_week[wk] = min(first_of_week.get(wk, 10 ** 9), release_s[g])
    for st in non_game_steps:                                               # the league activities before Saturday are public once the week's games begin (conservative)
        if st.endswith("-0pre"):
            wk = int(st[6:8])
            later = min((t for k, t in first_of_week.items() if k >= wk), default=0)
            times = R.raise_to(times, st, later)
    for part in view.honors_parts:                                          # the Bowl's close (rings) and the year's close (tiara, halls, fan entrant)
        step = J.step_id(plan["season"], J.RING_STEP_WEEK if part["part"] == "rings" else J.YEAR_CLOSE_WEEK, "7post")
        times = R.raise_to(times, step, part["at_s"])
    sched = {iid: R.item_release_s(step, times) for iid, step, _ in items}
    bad = R.check([(iid, step) for iid, step, _ in items], game_steps, release_s, sched.get)
    rep = {"season": plan["season"], "games": len(game_steps), "items": len(items), "violations": len(bad), "first_violations": bad[:3],
           "first_release_s": min(sched.values()) if sched else None, "last_release_s": max(sched.values()) if sched else None, "season_end_s": view.end_s,
           "items_at_year_close_or_later": sum(1 for v in sched.values() if v >= (view.end_s - 600)),
           "non_game_steps": non_game_steps[:12]}
    with open(a.out, "w") as f:
        json.dump({"format": "dfl-narrative-release-plan", "format_version": 1, "season": plan["season"], "release_s": sched, "report": rep}, f, sort_keys=True)
    print(json.dumps(rep, sort_keys=True))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3 -I
"""Measure how long games, weeks and a season take to present (read-only; standard library plus dflsite.schedule).

Reads a league's game archive (SQLite, never written), takes each spatial game's recorded in-play movement (steps x dt of every stored trace) and its number of plays, and
applies the scheduler of src/dflsite/schedule.py with a pacing between plays. Prints aggregates only (never a game's result).

  measure_viewer_length.py ARCHIVE [--gap SECONDS] [--weeks N] [--activities SAT SUN WEEK]
"""
import argparse
import json
import os
import sqlite3
import statistics as st
import struct
import sys
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from dflsite import schedule as S  # noqa: E402

LAYOUT = {"1satA": 2, "2satN": 2, "3sunM": 6, "4sunA": 6, "5sunE": 6, "6mon": 2}      # the shipped week: 24 games over six groups


def read_games(path):
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        motion = {}
        for gid, payload in db.execute("SELECT game_id, payload FROM traces"):
            c = zlib.decompress(payload)
            if c[:4] != b"DFLT":
                raise SystemExit("not a trace container")
            _ver, hl = struct.unpack("<BI", c[4:9])
            h = json.loads(c[9:9 + hl])
            motion[gid] = motion.get(gid, 0.0) + h["steps"] * h["dt"]
        out = []
        for gid, kind, payload in db.execute("SELECT game_id, kind, payload FROM games ORDER BY season, seq"):
            if gid in motion:
                rec = json.loads(zlib.decompress(payload))
                out.append({"motion_s": motion[gid], "plays": len(rec["table"])})
        return out
    finally:
        db.close()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("archive")
    ap.add_argument("--gap", type=float, default=S.DEFAULT_GAP_S)
    ap.add_argument("--weeks", type=int, default=19)
    ap.add_argument("--activities", type=float, nargs=3, default=[0.0, 0.0, 0.0], metavar=("SAT", "SUN", "WEEK"), help="minutes of required league activity after Saturday night, Sunday evening and Monday night")
    a = ap.parse_args(argv)
    games = read_games(a.archive)
    if not games:
        raise SystemExit("no spatial games with traces in this archive")
    mins = [S.presentation_minutes(g["motion_s"], g["plays"], a.gap) for g in games]
    print(f"{len(games)} spatial games: movement {st.mean(g['motion_s'] for g in games):.0f} s on average ({min(g['motion_s'] for g in games):.0f} to {max(g['motion_s'] for g in games):.0f}), "
          f"{st.mean(g['plays'] for g in games):.0f} plays; pacing {a.gap:.2f} s between plays")
    print(f"presentation: mean {st.mean(mins):.1f} min, min {min(mins):.1f}, max {max(mins):.1f}; below 20 minutes before stretching: "
          f"{sum(1 for g in games if (g['motion_s'] + g['plays'] * a.gap) / 60 < 20)}")
    act = {"2satN": a.activities[0], "5sunE": a.activities[1], "week": a.activities[2]}
    weeks, k = [], 0
    for w in range(a.weeks):                                      # deterministic: games are dealt from the measured pool in order, wrapping around
        week = {}
        for g, n in LAYOUT.items():
            week[g] = [mins[(k + i) % len(mins)] for i in range(n)]
            k += n
        weeks.append(week)
    season = S.plan_season(weeks, act)
    lens = [p["week_end"] - p["groups"]["1satA"]["start"] for p in season["weeks"]]
    print(f"week (first start to last game end): mean {st.mean(lens) / 60:.2f} h, shortest {min(lens) / 60:.2f}, longest {max(lens) / 60:.2f}")
    print(f"{a.weeks} regular weeks: {season['length'] / 60:.1f} h including the one-minute transitions and the activities given ({act['2satN']:.0f}/{act['5sunE']:.0f}/{act['week']:.0f} min)")
    print("not included: the Ambassador Bowl, postseason and any required weekly league activities that were not passed in (none are invented)")
    need = (25 * 60 - st.mean(g["motion_s"] for g in games)) / st.mean(g["plays"] for g in games)
    print(f"for a 25-minute average on these games the pacing between plays would be {need:.2f} s")


if __name__ == "__main__":
    main()

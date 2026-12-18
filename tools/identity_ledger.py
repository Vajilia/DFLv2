#!/usr/bin/env python3
"""Identity ledger: who each player and staff member was, captured while they still exist.

  identity_ledger.py snapshot --league FILE --ledger LEDGER.sqlite
  identity_ledger.py stats --ledger LEDGER.sqlite

The engine drops a character's card when she retires and keeps a name only for players with recorded production; staff names are not kept when staff change. A journal built
afterwards from a finished league therefore cannot name some retired players or past staff. `snapshot` runs at a year close (the league is then between years, before the
league-year turn that retires anyone) and appends what exists at that moment to a private sqlite ledger: every player card (id, name, position, the first year seen) and every
club's staff (year, club, role, id, name). It reads a consistent copy of the league and changes nothing in it. Append-only: a person's first record is kept, never replaced, so
re-running a year changes nothing. A name taken at a year close is a name the person had already, so using it in that year's or a later journal row reveals nothing new.
The ledger is private tooling output; it is read by tools/build_narrative_journal.py (--identity-ledger) and never published as it stands.
"""
import argparse
import json
import os
import shutil
import sqlite3
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
from dfl import persist  # noqa: E402

SCHEMA = """
CREATE TABLE IF NOT EXISTS person (id INTEGER PRIMARY KEY, name TEXT NOT NULL, pos TEXT, first_year INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS staff (year INTEGER NOT NULL, club TEXT NOT NULL, role TEXT NOT NULL, id INTEGER NOT NULL, name TEXT NOT NULL, PRIMARY KEY (year, club, role));
CREATE INDEX IF NOT EXISTS staff_id ON staff (year, id);
CREATE TABLE IF NOT EXISTS roster (year INTEGER NOT NULL, id INTEGER NOT NULL, club TEXT NOT NULL, PRIMARY KEY (year, id));
CREATE TABLE IF NOT EXISTS league_means (year INTEGER NOT NULL, pos TEXT NOT NULL, n INTEGER NOT NULL, mean_ovr REAL NOT NULL, mean_age REAL NOT NULL, PRIMARY KEY (year, pos));
CREATE TABLE IF NOT EXISTS snapshots (year INTEGER PRIMARY KEY, players INTEGER NOT NULL, staff INTEGER NOT NULL);
"""


def read_league(league, scratch=None):
    """-> (year, players [(id, name, pos)], staff [(club, role, id, name)], at_year_close, league means by position [(pos, n, mean overall, mean age)] of rostered players: league-wide aggregates only,
    roster [(id, club)]: the club each rostered player is on, so a document of a past year can still say where she played) from a consistent copy of the league file."""
    own = scratch is None
    scratch = scratch or tempfile.mkdtemp(prefix="identity_ledger_")
    try:
        copy = os.path.join(scratch, "league.db")
        persist.backup(league, copy)
        r = persist.Runner.open(copy, heal=False, with_archive=False)
        try:
            w = r.u.world
            year = int(w.L.year)
            last = r.status().get("last")
            closed = bool(last) and last[2] == "year_close"
            players = [(int(pid), c.identity.name, c.identity.pos) for pid, c in sorted(w.cards.items())]
            means = {}
            for pid, p in w.L.players.items():
                if p.where in ("roster", "ps", "ir") and pid in w.rating:
                    m = means.setdefault(p.pos, [0, 0.0, 0.0])
                    m[0] += 1
                    m[1] += float(w.rating[pid])
                    m[2] += float(p.age)
            means = [(pos, n, o / n, a / n) for pos, (n, o, a) in sorted(means.items())]
            roster = sorted((int(pid), club) for club, c in w.L.clubs.items() for pid in c.roster)
            staff = [(club, role, int(card.identity.id), card.identity.name) for club, roles in sorted(w.leaders.items()) for role, card in sorted(roles.items()) if card is not None]
        finally:
            r.close()
        return year, players, staff, closed, means, roster
    finally:
        if own:
            shutil.rmtree(scratch, ignore_errors=True)


def snapshot(league, ledger, scratch=None, any_time=False):
    year, players, staff, closed, means, roster = read_league(league, scratch)
    if not closed and not any_time:
        raise SystemExit("refused: the league is not at a year close (a snapshot is only exact between years); --any-time overrides for experiments")
    db = sqlite3.connect(ledger)
    try:
        db.executescript(SCHEMA)
        db.executemany("INSERT OR IGNORE INTO person VALUES (?,?,?,?)", [(i, n, p, year) for i, n, p in players])
        db.executemany("INSERT OR IGNORE INTO staff VALUES (?,?,?,?,?)", [(year, c, r_, i, n) for c, r_, i, n in staff])
        db.executemany("INSERT OR IGNORE INTO roster VALUES (?,?,?)", [(year, i, c) for i, c in roster])
        db.executemany("INSERT OR IGNORE INTO league_means VALUES (?,?,?,?,?)", [(year, pos, n, o, a) for pos, n, o, a in means])
        db.execute("INSERT OR IGNORE INTO snapshots VALUES (?,?,?)", (year, len(players), len(staff)))
        db.commit()
    finally:
        db.close()
    return {"year": year, "players": len(players), "staff": len(staff)}


def load(ledger):
    """-> {"people": {id: (name, pos)}, "staff": {(year, id): (name, role, club)}, "years": [years snapshotted]}."""
    db = sqlite3.connect(f"file:{ledger}?mode=ro", uri=True)
    try:
        people = {i: (n, p) for i, n, p in db.execute("SELECT id, name, pos FROM person")}
        staff = {(y, i): (n, r, c) for y, c, r, i, n in db.execute("SELECT year, club, role, id, name FROM staff")}
        years = [y for (y,) in db.execute("SELECT year FROM snapshots ORDER BY year")]
        try:
            roster = {(y, i): c for y, i, c in db.execute("SELECT year, id, club FROM roster")}
        except sqlite3.OperationalError:                                                       # a ledger written before the roster was recorded
            roster = {}
        return {"people": people, "staff": staff, "years": years, "roster": roster}
    finally:
        db.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("snapshot")
    s.add_argument("--league", required=True)
    s.add_argument("--ledger", required=True)
    s.add_argument("--any-time", action="store_true", help="allow a snapshot that is not at a year close (experiments only)")
    t = sub.add_parser("stats")
    t.add_argument("--ledger", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "snapshot":
        print(json.dumps(snapshot(a.league, a.ledger, any_time=a.any_time), sort_keys=True))
    else:
        d = load(a.ledger)
        print(json.dumps({"people": len(d["people"]), "staff_rows": len(d["staff"]), "years": d["years"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())

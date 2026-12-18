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
CREATE TABLE IF NOT EXISTS digest (year INTEGER PRIMARY KEY, sha256 TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS conflicts (year INTEGER NOT NULL, id INTEGER NOT NULL, kept TEXT NOT NULL, seen TEXT NOT NULL, PRIMARY KEY (year, id));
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


def year_digest(db, year):
    """sha256 over everything this ledger holds for `year`: the people first seen that year, the staff, the roster and the snapshot counts, in a fixed order. A truncated or altered year changes it."""
    import hashlib
    h = hashlib.sha256()
    for q in ("SELECT id, name, pos FROM person WHERE first_year = ? ORDER BY id", "SELECT club, role, id, name FROM staff WHERE year = ? ORDER BY club, role",
              "SELECT id, club FROM roster WHERE year = ? ORDER BY id", "SELECT players, staff FROM snapshots WHERE year = ?"):
        for r in db.execute(q, (year,)):
            h.update(json.dumps(r, separators=(",", ":")).encode())
        h.update(b"|")
    return h.hexdigest()


def verify(ledger):
    """-> a list of problems (empty when sound): a year whose rows no longer hash to what was recorded when it was captured (truncated or altered), a year with no digest, a staff or roster
    count that exceeds the snapshot's, or a conflict between two names for one person (reported, not hidden: the earliest name is the one every journal row keeps)."""
    db = sqlite3.connect(f"file:{ledger}?mode=ro", uri=True)
    out = []
    try:
        recorded = dict(db.execute("SELECT year, sha256 FROM digest"))
        for year, players, staff in db.execute("SELECT year, players, staff FROM snapshots ORDER BY year"):
            if year not in recorded:
                out.append("year %d has no digest" % year)
            elif year_digest(db, year) != recorded[year]:
                out.append("year %d no longer matches the digest recorded when it was captured" % year)
            if db.execute("SELECT COUNT(*) FROM staff WHERE year = ?", (year,)).fetchone()[0] != staff:
                out.append("year %d holds %d staff rows, the snapshot recorded %d" % (year, db.execute("SELECT COUNT(*) FROM staff WHERE year = ?", (year,)).fetchone()[0], staff))
        for year, i, kept, seen in db.execute("SELECT year, id, kept, seen FROM conflicts ORDER BY year, id"):
            out.append("conflict: person %d was %r and is %r in year %d (the earlier name is kept)" % (i, kept, seen, year))
    finally:
        db.close()
    return out


def snapshot(league, ledger, scratch=None, any_time=False):
    year, players, staff, closed, means, roster = read_league(league, scratch)
    if not closed and not any_time:
        raise SystemExit("refused: the league is not at a year close (a snapshot is only exact between years); --any-time overrides for experiments")
    db = sqlite3.connect(ledger)
    try:
        db.executescript(SCHEMA)
        have = dict(db.execute("SELECT id, name FROM person WHERE id IN (%s)" % ",".join(str(i) for i, _n, _p in players)).fetchall()) if players else {}
        db.executemany("INSERT OR IGNORE INTO conflicts VALUES (?,?,?,?)", [(year, i, have[i], n) for i, n, _p in players if i in have and have[i] != n])
        db.executemany("INSERT OR IGNORE INTO person VALUES (?,?,?,?)", [(i, n, p, year) for i, n, p in players])
        db.executemany("INSERT OR IGNORE INTO staff VALUES (?,?,?,?,?)", [(year, c, r_, i, n) for c, r_, i, n in staff])
        db.executemany("INSERT OR IGNORE INTO roster VALUES (?,?,?)", [(year, i, c) for i, c in roster])
        db.executemany("INSERT OR IGNORE INTO league_means VALUES (?,?,?,?,?)", [(year, pos, n, o, a) for pos, n, o, a in means])
        db.execute("INSERT OR IGNORE INTO snapshots VALUES (?,?,?)", (year, len(players), len(staff)))
        if not db.execute("SELECT 1 FROM digest WHERE year = ?", (year,)).fetchone():
            db.execute("INSERT INTO digest VALUES (?,?)", (year, year_digest(db, year)))
        conflicts = db.execute("SELECT COUNT(*) FROM conflicts").fetchone()[0]
        db.commit()
    finally:
        db.close()
    return {"year": year, "players": len(players), "staff": len(staff), "conflicts": conflicts}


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

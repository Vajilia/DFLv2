#!/usr/bin/env python3
"""Build the narrative journal of a REAL multiseason league (a private, finished copy), ready for the narrative pipeline.

  build_narrative_journal.py --league LEAGUE_FILE --out JOURNAL.json [--through-season N]

Reads, from a consistent private COPY of the league and its permanent archive (the live files are never opened for writing):
  * every public game of the archive (regular season, Ambassador Tour, the playoff rounds, the Ambassador Bowl, the Coronation) as the public box score at the step of its
    kickoff group (`dflsite.journal_games`);
  * every public transaction of the ledger event log (`dflsite.journal.from_ledger_events`), with player names when the league knows them and null otherwise;
  * every honors document the league can show for the seasons built (`dflsite.honors`; a part that is not `recorded` writes nothing).
The three sources are merged in step order into one journal file. Nothing here changes the league. Names come from the league's own player cards, which is what the
honors documents use; a player the league cannot name is withheld, never guessed.
Prints one JSON object with counts, the journal digest and the seconds each part took.
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
from dfl import persist  # noqa: E402
from dflsite import feed, honors  # noqa: E402
from dflsite import journal as J  # noqa: E402
from dflsite import journal_games as JG  # noqa: E402
from dflsite import playback as P  # noqa: E402


def teams_of(u, year):
    doc = feed.teams_file(u, year)
    return {t["city"]: {"abbr": t["abbr"], "name": t["full_name"], "colors": [c["hex"] for c in t["colors"]][:3]} for t in doc["teams"]}


def build(league, through=None, scratch=None):
    t0 = time.time()
    own = scratch is None
    scratch = scratch or tempfile.mkdtemp(prefix="narr_journal_")
    try:
        copy = os.path.join(scratch, "league.db")
        persist.backup(league, copy)
        arch_path = None
        r = persist.Runner.open(copy, heal=False, with_archive=False)
        try:
            u, meta = r.u, r.meta
            events = list(u.world.L.events)
            last_year = max((e["year"] for e in events), default=2000)
            teams = teams_of(u, last_year)
            look = honors._Lookup(u, teams)
            abbr = {city: t["abbr"] for city, t in teams.items()}

            def identity(pid):
                p = look.person(pid)
                return (p["name"], p.get("pos")) if p.get("name") else None

            seasons = sorted({e["year"] for e in events})
            first = seasons[0] if seasons else 2000
            n_seasons = len(seasons) if through is None else min(through, len(seasons))
            if through is not None:
                events = [e for e in events if e["year"] - first + 1 <= n_seasons]
            tx = J.from_ledger_events(events, abbr, identity, base_year=first)
            docs = []
            for s in range(1, n_seasons + 1):
                for part in honors.PARTS:
                    d = honors.build_part(u, part, s, teams)
                    if d.get("status") == "recorded":
                        docs.append(d)
            hon = J.from_honors_docs(docs)
            arch_path = persist._resolve_archive(league, meta["archive"]["file"]) if meta.get("archive") else None
            if arch_path is None:
                raise SystemExit("this league has no archive: there are no games to build a journal from")
        finally:
            r.close()
        t1 = time.time()
        import sqlite3
        db = sqlite3.connect("file:%s?mode=ro" % arch_path, uri=True)
        try:
            rows = db.execute("SELECT game_id, payload FROM games WHERE season <= ? ORDER BY seq, game_id", (n_seasons,)).fetchall()
        finally:
            db.close()
        recs = [json.loads(zlib.decompress(z)) for _, z in rows]
        ident = {}
        for rec in recs:
            for pid in rec.get("players", {}):
                pid = int(pid)
                if pid not in ident:
                    got = identity(pid)
                    ident[pid] = {"name": got[0] if got else None, "pos": got[1] if got else None}
        gids = [r_[0] for r_ in rows]
        games = JG.from_archive_games(recs, teams, ident, JG.week_maps(os.path.join(os.path.dirname(HERE), "data", "season1")), feed_id=lambda rec: P.feed_id_for(rec["gid"], gids))
        t2 = time.time()
        journal = J.merge(tx, games, hon)
        return journal, {"seasons": n_seasons, "games": sum(1 for x in journal.rows if x["kind"] == "game"), "transactions": sum(1 for x in journal.rows if x["kind"] == "transaction"),
                         "awards": sum(1 for x in journal.rows if x["kind"] == "award"), "identities": sum(1 for x in journal.rows if x["kind"] == "identity"), "rows": len(journal.rows),
                         "digest": journal.digest(), "seconds": {"league": round(t1 - t0, 1), "games": round(t2 - t1, 1), "total": round(time.time() - t0, 1)}}
    finally:
        if own:
            shutil.rmtree(scratch, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--league", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--through-season", type=int)
    a = ap.parse_args(argv)
    journal, summary = build(a.league, a.through_season)
    J.save(journal, a.out)
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())

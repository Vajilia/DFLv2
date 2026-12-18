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


def build(league, through=None, scratch=None, ledger=None, frozen=None):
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
                if ledger is not None and pid in ledger["people"]:                 # captured at an earlier year close (tools/identity_ledger.py): the name and position a row first showed are kept
                    return ledger["people"][pid]
                p = look.person(pid)
                if p.get("name"):
                    return (p["name"], p.get("pos"))
                return None

            seasons = sorted({e["year"] for e in events})
            first = seasons[0] if seasons else 2000
            n_seasons = len(seasons) if through is None else min(through, len(seasons))
            if through is not None:
                events = [e for e in events if e["year"] - first + 1 <= n_seasons]
            tx = J.from_ledger_events(events, abbr, identity, base_year=first)
            docs = []
            for s in range(1, n_seasons + 1):
                for part in honors.PARTS:
                    d = frozen.get((s, part)) if frozen else None                 # a document already published is what is public: it is never recomputed from a later league
                    if d is None:
                        d = honors.build_part(u, part, s, teams, year=first + s - 1, ledger=ledger)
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


def build_to_file(league, out, through=None, scratch=None, ledger=None, frozen=None):
    """The same journal as `build` + `J.save`, written row by row so memory does not grow with the number of seasons (the games are decoded one at a time, twice: once for the
    step and the player ids, once to write). -> summary with the same fields as `build`. Row order, numbering and digest are identical to `build`."""
    import hashlib
    import heapq
    import sqlite3
    if os.path.exists(out):
        raise SystemExit(f"{out} already exists")
    t0 = time.time()
    own = scratch is None
    scratch = scratch or tempfile.mkdtemp(prefix="narr_journal_")
    try:
        copy = os.path.join(scratch, "league.db")
        persist.backup(league, copy)
        r = persist.Runner.open(copy, heal=False, with_archive=False)
        try:
            u, meta = r.u, r.meta
            events = list(u.world.L.events)
            last_year = max((e["year"] for e in events), default=2000)
            teams = teams_of(u, last_year)
            look = honors._Lookup(u, teams)
            abbr = {city: t["abbr"] for city, t in teams.items()}

            def identity(pid):
                if ledger is not None and pid in ledger["people"]:                 # captured at an earlier year close (tools/identity_ledger.py): the name and position a row first showed are kept
                    return ledger["people"][pid]
                p = look.person(pid)
                if p.get("name"):
                    return (p["name"], p.get("pos"))
                return None

            seasons = sorted({e["year"] for e in events})
            first = seasons[0] if seasons else 2000
            n_seasons = len(seasons) if through is None else min(through, len(seasons))
            if through is not None:
                events = [e for e in events if e["year"] - first + 1 <= n_seasons]
            tx = J.from_ledger_events(events, abbr, identity, base_year=first)
            docs = []
            for s in range(1, n_seasons + 1):
                for part in honors.PARTS:
                    d = frozen.get((s, part)) if frozen else None                 # a document already published is what is public: it is never recomputed from a later league
                    if d is None:
                        d = honors.build_part(u, part, s, teams, year=first + s - 1, ledger=ledger)
                    if d.get("status") == "recorded":
                        docs.append(d)
            hon = J.from_honors_docs(docs)
            arch_path = persist._resolve_archive(league, meta["archive"]["file"]) if meta.get("archive") else None
            if arch_path is None:
                raise SystemExit("this league has no archive: there are no games to build a journal from")
        finally:
            r.close()
        t1 = time.time()
        maps = JG.week_maps(os.path.join(os.path.dirname(HERE), "data", "season1"))
        adb = sqlite3.connect("file:%s?mode=ro" % arch_path, uri=True)
        try:
            gids = [g for (g,) in adb.execute("SELECT game_id FROM games WHERE season <= ? ORDER BY seq, game_id", (n_seasons,))]
            ident, staged = {}, []
            for gid, z in adb.execute("SELECT game_id, payload FROM games WHERE season <= ?", (n_seasons,)):
                rec = json.loads(zlib.decompress(z))
                for pid in rec.get("players", {}):
                    pid = int(pid)
                    if pid not in ident:
                        got = identity(pid)
                        ident[pid] = {"name": got[0] if got else None, "pos": got[1] if got else None}
                staged.append((JG.step_of(rec, maps), gid))
            staged.sort()

            def game_rows():
                for step, gid in staged:
                    (z,) = adb.execute("SELECT payload FROM games WHERE game_id = ?", (gid,)).fetchone()
                    rec = json.loads(zlib.decompress(z))
                    st, _, data, season = JG.game_row(rec, teams, ident, maps, feed_id=lambda rr: P.feed_id_for(rr["gid"], gids))
                    yield {"step": st, "kind": "game", "season": season, "data": data}

            sources = [iter(tx.rows), game_rows(), iter(hon.rows)]
            merged = heapq.merge(*[((r_["step"], i, r_) for r_ in src) for i, src in enumerate(sources)], key=lambda t: (t[0], t[1]))
            db = sqlite3.connect(out)
            counts = {"game": 0, "transaction": 0, "award": 0, "identity": 0}
            h, n, last = hashlib.sha256(), 0, None
            h.update(b"[")
            try:
                db.execute(J.SCHEMA)
                batch = []
                for step, _, row in merged:
                    n += 1
                    full = {"n": n, "step": row["step"], "kind": row["kind"], "season": row["season"], "data": row["data"]}
                    J.check_row(full)
                    if last is not None and step < last:
                        raise J.JournalError(f"step {step} is earlier than the journal's last step {last}")
                    last = step
                    counts[row["kind"]] = counts.get(row["kind"], 0) + 1
                    if n > 1:
                        h.update(b",")
                    h.update(json.dumps(full, sort_keys=True, separators=(",", ":")).encode())
                    batch.append((n, full["step"], full["kind"], full["season"], json.dumps(full["data"], sort_keys=True, separators=(",", ":"))))
                    if len(batch) >= 2000:
                        db.executemany("INSERT INTO journal VALUES (?,?,?,?,?)", batch)
                        batch = []
                if batch:
                    db.executemany("INSERT INTO journal VALUES (?,?,?,?,?)", batch)
                db.commit()
            finally:
                db.close()
            h.update(b"]")
        finally:
            adb.close()
        return {"seasons": n_seasons, "games": counts["game"], "transactions": counts["transaction"], "awards": counts["award"], "identities": counts["identity"], "rows": n,
                "digest": h.hexdigest(), "seconds": {"league": round(t1 - t0, 1), "games": round(time.time() - t1, 1), "total": round(time.time() - t0, 1)}}
    finally:
        if own:
            shutil.rmtree(scratch, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--league", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--through-season", type=int)
    ap.add_argument("--identity-ledger", help="a ledger written at each year close by tools/identity_ledger.py: names players and past staff the finished league no longer holds")
    a = ap.parse_args(argv)
    ledger = None
    if a.identity_ledger:
        sys.path.insert(0, HERE)
        import identity_ledger as IL
        ledger = IL.load(a.identity_ledger)
    summary = build_to_file(a.league, a.out, a.through_season, ledger=ledger)
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())

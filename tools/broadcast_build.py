#!/usr/bin/env python3
"""The PRIVATE per-event builder of a broadcast season (docs/BROADCAST_PLAN.md, "Season integration").

  broadcast_build.py init   --root R --seed N [--league-name NAME]      a fresh isolated league, the season plan, the event-0 feed release
  broadcast_build.py step   --root R [--events K]                        fire and build the next K events (default: all up to the end of the year)
  broadcast_build.py next-season --root R                                prepare the next season (store/seasons/sNNN/) once the current one is completely built
  broadcast_build.py status --root R

Everything it makes is PRIVATE. Under the root R:

  league/       the isolated development league (league.db, its archive) and its runner's control directory (ctl/); never a production league
  store/        the broadcast store: plan.json, builds.json, feed/ (a private feed root: one release and one pointer per event), playback/ (full replay
                files), games/ (live recordings), honors/ (parts), the clock and its log
  build.log.jsonl   what each event cost
  .builder.lock     the root's exclusive lock (tools/rootlock.py): every changing command holds it while it runs, and so does a recovery set being taken

The PUBLIC directory is a different folder that this program never receives, never writes and never derives a path into: only the daemon
(tools/broadcast_run.py) copies a finished piece of the store into it, when the broadcast clock reaches the time it belongs to. A copy of R is therefore
a copy of the future; a copy of the public directory is a copy of the past.

For each event N it does, in order, and each step leaves the store consistent:
  1. fires event N with the league runner (`--until-events N`), the one runner, one event at a time (the simulation is exactly the runner's, byte for byte);
  2. publishes the feed for N into the PRIVATE feed root with tools/export_public_feed.py, and keeps that release's pointer under its own name;
  3. exports the full replay of every game of N with tools/export_playback.py (into the private playback folder) and builds each game's live recording;
  4. at the Ambassador Bowl and at the year close, extracts the honours recorded by the engine (src/dflsite/honors.py);
  5. only then rewrites builds.json (atomically): the daemon sees an event only when everything belonging to it is on disk.
A builder killed anywhere restarts from the last builds.json. It never touches the engine, `src/dfl` or `data`.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import rootlock as RL  # noqa: E402
from dflsite import broadcast as B  # noqa: E402
from dflsite import closure as CL  # noqa: E402
from dflsite import journal_games as JG  # noqa: E402
from dflsite import season as S  # noqa: E402

PY = sys.executable


def paths(root):
    root = os.path.abspath(root)
    P = {"root": root, "league": os.path.join(root, "league", "league.db"), "ctl": os.path.join(root, "league", "ctl"), "store": os.path.join(root, "store"),
         "feed": os.path.join(root, "store", "feed"), "playback": os.path.join(root, "store", "playback"), "honors": os.path.join(root, "store", "honors"),
         "stats": os.path.join(root, "store", "stats"), "journal": os.path.join(root, "store", "journal"), "transactions": os.path.join(root, "store", "transactions"), "identity": os.path.join(root, "store", "identity"), "stories": os.path.join(root, "store", "stories"), "log": os.path.join(root, "build.log.jsonl")}
    P["bdir"], P["season_n"] = target(P["store"])
    return P


def target(store):
    """The season being built: the folder holding its plan and builds, and its number. The first season's are at the store root; each later season's are in
    store/seasons/sNNN/ (made by `next-season`). The builder always works on the highest one."""
    best, n = store, 1
    d = os.path.join(store, S.SEASONS)
    if os.path.isdir(d):
        for name in sorted(os.listdir(d)):
            if len(name) == 4 and name[0] == "s" and name[1:].isdigit() and os.path.exists(os.path.join(d, name, S.PLAN)) and int(name[1:]) > n:
                best, n = os.path.join(d, name), int(name[1:])
    return best, n


def run(args, what):
    p = subprocess.run([PY] + args, capture_output=True, text=True)
    if p.returncode != 0:
        raise SystemExit("%s failed (%d): %s" % (what, p.returncode, (p.stderr or p.stdout)[-600:]))
    return p.stdout


def load_builds(P):
    path = os.path.join(P["bdir"], S.BUILDS)
    if os.path.exists(path):
        return B.get(path)
    return {"format": S.BUILDS_FORMAT, "format_version": 1, "events": {}, "games": {}, "honors": {}, "league_id": None}


def league_events(P):
    sys.path.insert(0, os.path.join(ROOT, "src"))
    from dflsite import status as ST
    return ST.league_events(P["league"])


def event_key(P, seq):
    """The engine's own name for event `seq`, from the runner's private event log."""
    with open(os.path.join(P["ctl"], "events.jsonl"), encoding="utf-8") as f:
        for line in f:
            rec = json.loads(line)
            if rec["seq"] == seq:
                return rec["key"]
    raise SystemExit("event %d is not in the runner's log" % seq)


def export_feed(P, seq):
    """Publish the league's present state (event `seq`) into the PRIVATE feed root; return (release, pointer path inside the store)."""
    out = json.loads(run([os.path.join(ROOT, "tools", "export_public_feed.py"), P["league"], "--out", P["feed"], "--keep", "200", "--no-status",
                          "--runner-status", os.path.join(P["ctl"], "runner_status.json")], "feed export").strip().splitlines()[-1])
    if out.get("events") != seq:
        raise SystemExit("the exported feed has %s events, expected %d (the league moved?)" % (out.get("events"), seq))
    ptr_dir = os.path.join(P["feed"], "pointers")
    os.makedirs(ptr_dir, exist_ok=True)
    name = "e%05d.json" % seq
    shutil.copyfile(os.path.join(P["feed"], "latest.json"), os.path.join(ptr_dir, name))
    return out["release"], "feed/pointers/" + name


def build_games(P, builds, seq, key, slot_s, season=None):
    """Export every game of event `seq` that is not yet recorded and build its live recording in the store. Returns the new gids.
    The export covers the league's whole archive, so only this season's games are taken (an earlier season's belong to its own builds)."""
    run([os.path.join(ROOT, "tools", "export_playback.py"), "--archive", P["league"] + ".archive", "--feed", P["feed"], "--out", P["playback"]], "playback export")
    idx = B.get(os.path.join(P["playback"], "index.json"))
    new = []
    for e in idx["games"]:
        if e["gid"] in builds["games"] or (season is not None and int(e["season"]) != int(season)):
            continue
        path = os.path.join(P["playback"], e["file"])
        raw = open(path, "rb").read()
        game = json.loads(raw)
        rec = B.store_game(P["store"], game, slot_s, replay_name=os.path.basename(e["file"]))
        with open(os.path.join(P["store"], "games", B.safe(e["gid"]), "replay.json"), "wb") as f:     # the published file, byte for byte
            f.write(raw)
        builds["games"][e["gid"]] = {"seq": seq, "key": key, "away": game["teams"]["away"]["abbr"], "home": game["teams"]["home"]["abbr"], "segments": rec["segments"],
                                     "length_s": rec["length_s"], "delay_s": B.DELAY_S, "replay": rec["replay"], "entry": e}
        new.append(e["gid"])
    builds["league_id"] = idx.get("league_id") or builds.get("league_id")
    return new


def build_stats(P, seq):
    """Export the public statistics release for the games of events 1..seq (tools/export_stats.py reads the private feed, whose newest event is `seq`, and
    takes no game beyond it) into the private store. Returns its release name. Revealing it is a separate, later matter: it may be shown only once every
    game of event `seq` has been released."""
    out = json.loads(run([os.path.join(ROOT, "tools", "export_stats.py"), "--archive", P["league"] + ".archive", "--feed", P["feed"], "--out", P["stats"],
                          "--keep", "200"], "statistics export").strip().splitlines()[-1])
    if out.get("feed_events") != seq:
        raise SystemExit("the statistics release covers %s events, expected %d" % (out.get("feed_events"), seq))
    return out["release"]


def previous_journal_record(P, plan, builds, seq):
    """The journal record of the event before `seq`, which this event's closed slice must still contain exactly. It is read from this season's builds, or from the previous season's
    when `seq` opens a season (so the seal is carried across the year close and the roster turnover). Missing means STOP, except at the league's genesis (event 1)."""
    base = int(plan.get("event_base", 0))
    if seq == 1:
        return None
    if seq - 1 > base:
        rec = (builds["events"].get(str(seq - 1)) or {}).get("journal")
        where = "this season's builds"
    else:
        n = int(plan["season"]) - 1
        d = P["store"] if n == 1 else os.path.join(P["store"], S.SEASONS, "s%03d" % n)
        path = os.path.join(d, S.BUILDS)
        if n < 1 or not os.path.exists(path):
            raise SystemExit("event %d opens season %s but the builds of the season before it are missing (%s): the closed journal cannot be verified" % (seq, plan["season"], path))
        rec = (B.get(path)["events"].get(str(seq - 1)) or {}).get("journal")
        where = "the builds of season %d" % n
    if not rec or "closed_digest" not in rec:
        raise SystemExit("the journal record of event %d is missing from %s: the closed journal cannot be verified (no migration of older builds is defined)" % (seq - 1, where))
    return rec


def committed_closed_rows(P, builds):
    """The rows a reader may use: the journal's closed slice as recorded by the LAST COMMITTED event, re-checked against the snapshot on disk. A newer journal file whose event never
    committed grants nothing; if the recorded count or digest does not match what is on disk the answer is None (HOLD), never a guess. -> (rows, record) or None."""
    import sqlite3
    done = max([int(k) for k in builds["events"]] or [0])
    rec = (builds["events"].get(str(done)) or {}).get("journal") if done else None
    path = os.path.join(P["journal"], "journal.sqlite")
    if not rec or not os.path.exists(path):
        return None
    db = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
    try:
        out = []
        for n, st, k, se, body in db.execute("SELECT n, step, kind, season, body FROM journal WHERE step < ? ORDER BY n", (rec["closed_below"],)):
            out.append({"n": n, "step": st, "kind": k, "season": se, "data": json.loads(body)})
    except (ValueError, sqlite3.Error):
        return None                                                      # unreadable is HOLD, not an exception a caller might swallow
    finally:
        db.close()
    n, d = CL.closed_slice_digest(out, rec["closed_below"])
    if (n, d) != (rec["closed_rows"], rec["closed_digest"]):
        return None
    return out, rec


def build_transactions(P, builds, seq):
    """The public transactions of the journal's CLOSED slice as of the last committed record (never a row at or above the closure; the journal file may be newer than the record, which grants
    nothing), written as an immutable release in the private store. -> {"release", "horizon"} or None while nothing is closed or the closed slice does not verify (HOLD)."""
    from dflsite import journal as J
    from dflsite import transactions as TX
    got = committed_closed_rows(P, builds)
    if got is None:
        return None
    rows, rec = got
    horizon = CL.inclusive_horizon(rec["closed_below"])
    if horizon is None:
        return None
    files, summary = TX.build(J.Journal(rows), horizon)
    name = "e%05d-%s" % (int(max(int(k) for k in builds["events"])), summary["digest"])
    rdir = os.path.join(P["transactions"], "releases", name)
    if not os.path.isdir(rdir):
        tmp = rdir + ".tmp-%d" % os.getpid()
        for path, body in files.items():
            full = os.path.join(tmp, path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "wb") as f:
                f.write(body)
        os.makedirs(os.path.dirname(rdir), exist_ok=True)
        os.replace(tmp, rdir)
    return {"release": name, "horizon": horizon, "transactions": summary["transactions"]}


def build_stories(P, builds, seq):
    """Stories of the journal's CLOSED slice, as of the last committed record in `builds` (never a row at or above the closure). The narrative generator is run over the closed rows alone,
    with a season closed only once its year close is inside the closure, and only stories below the closure are kept. Everything committed earlier must come out identical (same ids,
    same public bytes) or the builder stops; only new stories are written. -> {"new": [[id, step], ...], "game_steps": {gid: step}, "count"} or None while nothing is closed."""
    import sqlite3
    from dflnews import archive as A
    from dflnews import pipeline as PL
    from dflnews import profiles as PR
    from dflnews import source as SRC
    from dflsite import journal as J
    from dflsite import stories as ST
    got = committed_closed_rows(P, builds)
    if got is None:
        return None
    rows, rec = got
    below = rec["closed_below"]
    work = tempfile.mkdtemp(prefix="dfl-stories-")
    try:
        slice_path = os.path.join(work, "closed.sqlite")
        shutil.copyfile(os.path.join(P["journal"], "journal.sqlite"), slice_path)
        db = sqlite3.connect(slice_path)
        try:
            db.execute("DELETE FROM journal WHERE step >= ?", (below,))
            db.commit()
            n = db.execute("SELECT COUNT(*) FROM journal").fetchone()[0]
            gsteps = {json.loads(b)["gid"]: st for st, b in db.execute("SELECT step, body FROM journal WHERE kind = 'game'")}
            seasons = sorted({s for (s,) in db.execute("SELECT DISTINCT season FROM journal WHERE kind = 'game'")})
        finally:
            db.close()
        if n != rec["closed_rows"]:
            raise SystemExit("the closed slice for stories has %d rows, the record says %d" % (n, rec["closed_rows"]))
        closed = tuple(s for s in seasons if below > J.step_id(s, 98, "7post"))              # a season is closed only when its year close is inside the closure
        clubs = PR.load_clubs(os.path.join(ROOT, "data", "season1"))
        arc_path = os.path.join(work, "narrative.db")
        PL.run(SRC.FileSource(slice_path), arc_path, os.path.join(work, "w"), clubs, PR.outlets(clubs), close_seasons=closed)
        arc = A.Archive(arc_path)
        try:
            items = [i for i in arc.items() if i["step"] < below]
        finally:
            arc.close()
    finally:
        shutil.rmtree(work, ignore_errors=True)
    docs = {i["id"]: (ST.public_item(i), i["step"]) for i in items}
    committed, known = {}, {}
    for r in committed_records(P, builds):
        for ev in r["events"].values():
            for e in ((ev.get("stories") or {}).get("new") or []):
                committed[e["id"]] = e["step"]
            known.update(((ev.get("stories") or {}).get("game_steps")) or {})
    sdir = os.path.join(P["stories"], "items")
    os.makedirs(sdir, exist_ok=True)
    for iid in sorted(committed):                                                         # what was committed must come out exactly as it went out
        path = os.path.join(sdir, iid + ".json")
        if iid not in docs or not os.path.isfile(path):
            raise SystemExit("story %s was committed but the closed journal no longer produces it" % iid)
        with open(path, "rb") as f:
            if f.read() != ST.canonical(docs[iid][0]):
                raise SystemExit("story %s differs from the bytes committed for it" % iid)
    new = sorted(((iid, st) for iid, (_d, st) in docs.items() if iid not in committed), key=lambda x: (x[1], docs[x[0]][0]["outlet"], docs[x[0]][0]["kind"], x[0]))
    for iid, _st in new:
        path = os.path.join(sdir, iid + ".json")
        body = ST.canonical(docs[iid][0])
        if os.path.isfile(path):
            with open(path, "rb") as f:
                if f.read() != body:
                    raise SystemExit("an orphan file for story %s holds other bytes" % iid)
        else:
            with open(path + ".tmp-%d" % os.getpid(), "wb") as f:
                f.write(body)
            os.replace(path + ".tmp-%d" % os.getpid(), path)
    own = {g: st for g, st in gsteps.items() if g in builds["games"] and g not in known}
    meta = []
    for iid, st in new:
        d = docs[iid][0]
        meta.append({"id": iid, "step": st, "season": d["season"], "week": d["week"], "outlet": d["outlet"], "kind": d["kind"], "headline": d["headline"]})
    return {"new": meta, "game_steps": own, "count": len(docs)}


def capture_identity(P, key):
    """Mandatory identity capture. The engine drops a retired player's card at the league-year turn, so a journal rebuilt after it could no longer name her in rows the closed slice
    already holds (found by the T1b season-transition run: 117 identity rows and 48 box scores lost names). The year-close event is the last moment the whole league is still
    named, so its step refuses to commit unless `tools/identity_ledger.py` has recorded and verified that year (the right year, every card and every club's staff).
    -> {"year", "players", "staff"} at a year close, None at every other event."""
    if key != "year_close":
        return None
    import identity_ledger as IL
    os.makedirs(P["identity"], exist_ok=True)
    ledger = os.path.join(P["identity"], "ledger.sqlite")
    got = IL.snapshot(P["league"], ledger)                                                 # refuses (SystemExit) when the league is not at a year close
    year, players, staff, closed, _means, roster = IL.read_league(P["league"])
    if not closed or got["year"] != year or (got["players"], got["staff"]) != (len(players), len(staff)):
        raise SystemExit("identity capture could not be verified for year %s" % year)
    bad = [x for x in IL.verify(ledger) if not x.startswith("conflict")]
    if bad:
        raise SystemExit("identity ledger is not sound after the capture: " + "; ".join(bad))
    d = IL.load(ledger)
    if year not in d["years"] or any(d["people"].get(i, (None,))[0] != n for i, n, _p in players if not conflicts_with(ledger, year, i)) or any(d["staff"].get((year, i), (None,))[0] != n for _c, _r, i, n in staff) or any(d["roster"].get((year, i)) != c for i, c in roster):
        raise SystemExit("identity ledger does not hold the year-%s league it was taken from" % year)
    return got


def conflicts_with(ledger, year, pid):
    """True when the ledger recorded, for this year, that the person already had another name (the earlier name is kept and the difference is reported, not an error)."""
    import sqlite3
    db = sqlite3.connect("file:%s?mode=ro" % ledger, uri=True)
    try:
        return db.execute("SELECT 1 FROM conflicts WHERE year = ? AND id = ?", (year, pid)).fetchone() is not None
    finally:
        db.close()


def load_ledger(P, builds=None, current=None):
    """The identity ledger captured at earlier year closes, or None before the first. It is verified before it is trusted: every year must still hash to the digest recorded when it was
    captured (a truncated or altered year stops the builder), and the years it holds must be exactly the years whose year-close events were committed (a missing year, or one from a
    future the broadcast has not reached, stops the builder). Two names for one person are not hidden: the earliest is kept, and the count is reported. `current`: the identity record of
    the event being built (its year close has captured but not yet committed)."""
    path = os.path.join(P["identity"], "ledger.sqlite")
    if not os.path.exists(path):
        if builds is not None and current is None and any(ev.get("identity") for r in committed_records(P, builds) for ev in r["events"].values()):
            raise SystemExit("the identity ledger is missing although a year close was committed")
        return None
    import identity_ledger as IL
    bad = [x for x in IL.verify(path) if not x.startswith("conflict")]
    if bad:
        raise SystemExit("identity ledger is not sound: " + "; ".join(bad))
    d = IL.load(path)
    if builds is not None:
        want = sorted([ev["identity"]["year"] for r in committed_records(P, builds) for ev in r["events"].values() if ev.get("identity")] + ([current["year"]] if current else []))
        if d["years"] != want:
            raise SystemExit("identity ledger holds years %s but the committed year closes are %s" % (d["years"], want))
    return d


def committed_records(P, builds):
    """The builds records that are committed: this season's `builds`, then the builds file of every earlier season (a missing one stops the builder)."""
    records = [builds]
    for k in range(1, int(P["season_n"])):
        path = os.path.join(P["store"], S.BUILDS) if k == 1 else os.path.join(P["store"], S.SEASONS, "s%03d" % k, S.BUILDS)
        if not os.path.exists(path):
            raise SystemExit("the builds record of season %d is missing: what it published cannot be verified" % k)
        records.append(B.get(path))
    return records


def committed_honors(P, builds):
    """The honors documents that are historical authority: only those named by a COMMITTED builds record (this season's `builds`, and the builds file of every earlier season), each
    verified against the digest recorded with it, read back as {(season, part): document}. A file in the folder that no committed record names (an orphan left by a crash) is never read;
    a committed file that is missing, altered or without a digest stops the builder (SystemExit) instead of being guessed at."""
    records = committed_records(P, builds)
    out = {}
    for rec in records:
        for part, rel in sorted((rec.get("honors") or {}).items()):
            want = (rec.get("honors_digest") or {}).get(part)
            path = os.path.join(P["honors"], rel)
            if not want or not os.path.isfile(path):
                raise SystemExit("honors part %s (%s) is committed but its file or digest is missing" % (part, rel))
            with open(path, "rb") as f:
                got = hashlib.sha256(f.read()).hexdigest()
            if got != want:
                raise SystemExit("honors part %s (%s) does not match its committed digest" % (part, rel))
            season = int(rel[1:4])
            if (season, part) in out:
                raise SystemExit("honors part %s of season %d is committed twice" % (part, season))
            out[(season, part)] = B.get(path)
    return out


def build_journal(P, seq, plan, prev=None, honors_docs=None, ledger=None):
    """The public journal of everything the league has committed through event `seq` (tools/build_narrative_journal.py reads the committed league and its archive; nothing in the
    simulation, the runner or the saved league changes). Only the newest journal is kept (`store/journal/journal.sqlite`, replaced in one rename).

    The journal is NOT append-only across events: row order is chronological (by step), event order is not, so a later event can add rows in front of rows already there
    (src/dflsite/closure.py). `rows` and `digest` therefore describe this one snapshot only. What later events can never touch is the CLOSED slice, the rows with a step strictly below
    `closed_below`; its row count and digest are recorded separately, and each rebuild first checks that the slice recorded by the previous event is still byte-identical (refusing, before
    anything is replaced, when it is not) and that the closure did not move back. Only the closed slice may be published, numbered or turned into stories.
    -> {"rows", "digest", "last_step", "closed_below", "closed_rows", "closed_digest"}."""
    import build_narrative_journal as NJ
    import sqlite3
    os.makedirs(P["journal"], exist_ok=True)
    tmp = os.path.join(P["journal"], "journal.sqlite.tmp-%d" % os.getpid())
    if os.path.exists(tmp):
        os.unlink(tmp)
    summary = NJ.build_to_file(P["league"], tmp, ledger=ledger, frozen=honors_docs)
    maps = JG.week_maps(os.path.join(ROOT, "data", "season1"))
    base = int(plan.get("event_base", 0))
    below = CL.closed_below(int(plan["season"]), plan["events"], seq - base, maps, CL.calendar_breaks(os.path.join(ROOT, "data", "season1")))
    db = sqlite3.connect(tmp)
    try:
        def rows():
            for n, st, k, se, body in db.execute("SELECT n, step, kind, season, body FROM journal ORDER BY n"):
                yield {"n": n, "step": st, "kind": k, "season": se, "data": json.loads(body)}
        last = db.execute("SELECT MAX(step) FROM journal").fetchone()[0]
        try:
            CL.advance(prev["closed_below"] if prev else None, below)
            if prev:
                n0, d0 = CL.closed_slice_digest(rows(), prev["closed_below"])
                if (n0, d0) != (prev["closed_rows"], prev["closed_digest"]):
                    raise SystemExit("the closed part of the journal (steps below %s) changed after event %d: %d rows then, %d now; nothing was replaced"
                                     % (prev["closed_below"], seq - 1, prev["closed_rows"], n0))
        except Exception:
            db.close()
            os.unlink(tmp)
            raise
        closed_rows, closed_digest = CL.closed_slice_digest(rows(), below)
    finally:
        try:
            db.close()
        except Exception:
            pass
    os.replace(tmp, os.path.join(P["journal"], "journal.sqlite"))
    return {"rows": summary["rows"], "digest": summary["digest"], "last_step": last, "closed_below": below, "closed_rows": closed_rows, "closed_digest": closed_digest}


def compute_honors(P, key, plan, teams):
    """The honors documents this event publishes, {part: document}, made from the league as it is now and written nowhere. The journal and the release of this event are both made from
    these very documents, so they cannot differ."""
    parts = [p["part"] for it in plan["items"] if it["kind"] == "block" for p in it["parts"] if p["event"] == key]
    if not parts:
        return {}
    from dflsite import honors as H
    sys.path.insert(0, os.path.join(ROOT, "src"))
    from dfl import persist
    from dfl.engine.production import tables
    rules = {"hall_min_seasons": int(tables()["a"]["hall_min_seasons"]), "fan_candidates": int(tables()["a"]["fan_candidates"])}
    tmp = tempfile.mkdtemp(prefix="dfl-honors-")
    docs = {}
    try:
        copy = os.path.join(tmp, "league.db")
        persist.backup(P["league"], copy)
        r = persist.Runner.open(copy, heal=False, with_archive=False)
        try:
            for part in parts:
                doc = H.build_part(r.u, part, plan["season"], teams, rules)
                H.check_public(doc)
                docs[part] = doc
        finally:
            r.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return docs


def write_honors(P, builds, plan, docs):
    """Write the documents (an existing file of the same name is replaced by the identical bytes of a retry) and record, in the builds that the event is about to commit, each part's file and
    the sha256 of its bytes. Nothing here is authority until that commit."""
    builds.setdefault("honors_digest", {})
    for part, doc in sorted(docs.items()):
        rel = "s%03d/%s.json" % (plan["season"], part)
        path = os.path.join(P["honors"], rel)
        B.put(path, doc)
        with open(path, "rb") as f:
            builds["honors_digest"][part] = hashlib.sha256(f.read()).hexdigest()
        builds["honors"][part] = rel
    return sorted(docs)


def teams_of(P, release):
    rel = os.path.join(P["feed"], "releases", release)
    return {t["city"]: {"abbr": t["abbr"], "name": t["full_name"]} for t in B.get(os.path.join(rel, "teams.json"))["teams"]}


def cmd_init(a):
    P = paths(a.root)
    if os.path.exists(P["league"]) or os.path.exists(P["store"]):
        raise SystemExit("%s already holds a league or a store; choose a new folder" % P["root"])
    for d in (os.path.dirname(P["league"]), P["ctl"], P["store"]):
        os.makedirs(d, exist_ok=True)
    run([os.path.join(ROOT, "tools", "league_store.py"), "init", P["league"], "--seed", str(a.seed)], "league init")
    import broadcast_plan as BP
    plan = BP.build_plan(season=1)
    B.put(os.path.join(P["store"], S.PLAN), plan)
    release, ptr = export_feed(P, 0)
    builds = load_builds(P)
    builds["genesis"] = {"release": release, "events": 0, "pointer": ptr}
    B.put(os.path.join(P["bdir"], S.BUILDS), builds)
    if a.continuous:
        mark_continuous(P)
    print(json.dumps({"root": P["root"], "genesis": release, "events_in_plan": len(plan["events"]), "continuous": bool(a.continuous)}))
    return 0


def mark_continuous(P, on=True):
    """The marker the daemon reads (`store/continuous`): the broadcast is a recurring league, so the clock holds at the end of a season until the next is on air."""
    path = os.path.join(P["store"], S.CONTINUOUS)
    if on:
        with open(path, "a", encoding="utf-8"):
            pass
    elif os.path.exists(path):
        os.unlink(path)


def cmd_continuous(a):
    P = paths(a.root)
    if not os.path.isdir(P["store"]):
        raise SystemExit("%s has no store" % P["root"])
    mark_continuous(P, not a.off)
    print(json.dumps({"continuous": not a.off}))
    return 0


def step_one(P, plan, slot_s):
    builds = load_builds(P)
    base = int(plan.get("event_base", 0))                      # league events of the seasons before this one
    done = max([int(k) for k in builds["events"]] or [base])
    seq = done + 1
    t0 = time.time()
    have = league_events(P)
    if have == done:
        run([os.path.join(ROOT, "tools", "league_runner.py"), P["league"], "--until-events", str(seq), "--control-dir", P["ctl"]], "league runner")
    elif have != seq:
        raise SystemExit("the league has %d events but %d are built: the builder fires the league one event at a time and nothing else may" % (have, done))
    t1 = time.time()
    key = event_key(P, seq)
    if key != plan["events"][seq - base - 1]:
        raise SystemExit("event %d is %r but the plan expects %r" % (seq, key, plan["events"][seq - base - 1]))
    release, ptr = export_feed(P, seq)
    t2 = time.time()
    new = build_games(P, builds, seq, key, slot_s, plan["season"])
    identity = capture_identity(P, key)
    stats = build_stats(P, seq)
    prev = previous_journal_record(P, plan, builds, seq)
    docs = compute_honors(P, key, plan, teams_of(P, release))
    honors_docs = committed_honors(P, builds)
    honors_docs.update({(int(plan["season"]), part): doc for part, doc in docs.items()})              # this event's documents: the journal and the release are made from the same ones
    journal = build_journal(P, seq, plan, prev, honors_docs, load_ledger(P, builds, identity))
    if os.environ.get("DFL_BUILDER_FAULT") == "after_journal":            # fault injection (docs/INTEGRATION_REHEARSAL_DESIGN_2026-12-18.md): killed after the journal file was replaced, before anything was committed
        raise SystemExit("injected fault: stopped after the journal was replaced and before the event was committed")
    t3 = time.time()
    parts = write_honors(P, builds, plan, docs)
    if os.environ.get("DFL_BUILDER_FAULT") == "after_honors":             # killed after the honors files were written, before the event (and so their digests) was committed
        raise SystemExit("injected fault: stopped after the honors were written and before the event was committed")
    t4 = time.time()
    pending = dict(builds, events=dict(builds["events"], **{str(seq): {"journal": journal}}))      # this event's record, not committed yet, is what the surface is built from
    transactions = build_transactions(P, pending, seq)
    stories = build_stories(P, pending, seq)
    builds["events"][str(seq)] = {"key": key, "release": release, "events": seq, "pointer": ptr, "stats": stats, "journal": journal, "transactions": transactions, "stories": stories}
    if identity:
        builds["events"][str(seq)]["identity"] = identity
    B.put(os.path.join(P["bdir"], S.BUILDS), builds)
    rec = {"seq": seq, "key": key, "release": release, "games": len(new), "honors": parts,
           "seconds": {"league": round(t1 - t0, 1), "feed": round(t2 - t1, 1), "games": round(t3 - t2, 1), "honors": round(t4 - t3, 1)}, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    with open(P["log"], "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, sort_keys=True) + "\n")
    print(json.dumps(rec, sort_keys=True), flush=True)
    return seq


def cmd_step(a):
    P = paths(a.root)
    plan = B.get(os.path.join(P["bdir"], S.PLAN))
    slot = plan["params"]["slot_s"]
    base = int(plan.get("event_base", 0))
    n = 0
    while True:
        done = max([int(k) for k in load_builds(P)["events"]] or [base])
        if done >= base + len(plan["events"]) or (a.events is not None and n >= a.events):
            break
        step_one(P, plan, slot)
        n += 1
    return 0


def set_aside(path):
    """Whatever is at `path` (a folder, a file, a link) is renamed to `<path>.interrupted-<UTC time>-<pid>` (a number is added if that name exists): one atomic rename in the
    same folder, so nothing is copied, deleted or overwritten. -> the new path, or None if there was nothing."""
    if not os.path.lexists(path):
        return None
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    for k in range(1000):
        dst = "%s.interrupted-%s-%d%s" % (path, stamp, os.getpid(), "" if k == 0 else "-%d" % k)
        if not os.path.lexists(dst):
            os.rename(path, dst)
            return dst
    raise SystemExit("cannot keep the leftover %s as evidence: 1000 names are taken" % path)


def cmd_next_season(a):
    """Prepare the next season in store/seasons/sNNN/ once the one being built is complete. The league has fired exactly the events built so far, so the next
    season's first event is the league's next one; its plan carries the league's own event numbers (event_base). Nothing of it is public: only the daemon, at the
    end of the season on air, starts it (src/dflsite/season.py)."""
    P = paths(a.root)
    plan = B.get(os.path.join(P["bdir"], S.PLAN))
    builds = load_builds(P)
    base = int(plan.get("event_base", 0))
    done = max([int(k) for k in builds["events"]] or [base])
    if done < base + len(plan["events"]):
        raise SystemExit("season %d is not completely built (%d of %d events): build it first" % (plan["season"], done - base, len(plan["events"])))
    if league_events(P) != done:
        raise SystemExit("the league has %d events but %d are built" % (league_events(P), done))
    n = int(plan["season"]) + 1
    d = os.path.join(P["store"], S.SEASONS, "s%03d" % n)
    if os.path.exists(d):
        raise SystemExit("season %d is already prepared: %s" % (n, d))
    import broadcast_plan as BP
    # Both files are written into `sNNN.partial` and the folder is renamed into place only when both are complete: a process killed between the two writes leaves
    # nothing the builder (which selects the highest folder with a plan) or the daemon (which starts a season whose plan and builds exist) could mistake for a season.
    # A leftover `.partial` from such a crash is EVIDENCE of what was interrupted: it is renamed aside (never deleted, never overwritten) and the season is made again.
    tmp = d + ".partial"
    aside = set_aside(tmp)
    os.makedirs(tmp)
    B.put(os.path.join(tmp, S.PLAN), BP.build_plan(season=n, event_base=done))
    B.put(os.path.join(tmp, S.BUILDS), {"format": S.BUILDS_FORMAT, "format_version": 1, "events": {}, "games": {}, "honors": {}, "league_id": builds.get("league_id")})
    os.rename(tmp, d)
    out = {"season": n, "dir": d, "event_base": done}
    if aside:
        out["interrupted_leftover"] = aside
    print(json.dumps(out))
    return 0


def cmd_status(a):
    P = paths(a.root)
    b = load_builds(P)
    print(json.dumps({"season": P["season_n"], "events_built": len(b["events"]), "games_built": len(b["games"]), "honors": sorted(b["honors"])}))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init")
    p.add_argument("--root", required=True)
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--continuous", action="store_true", help="mark the store as a recurring league (the clock holds at the end of each season)")
    p.set_defaults(fn=cmd_init)
    p = sub.add_parser("continuous")
    p.add_argument("--root", required=True)
    p.add_argument("--off", action="store_true")
    p.set_defaults(fn=cmd_continuous)
    p = sub.add_parser("step")
    p.add_argument("--root", required=True)
    p.add_argument("--events", type=int)
    p.set_defaults(fn=cmd_step)
    p = sub.add_parser("next-season")
    p.add_argument("--root", required=True)
    p.set_defaults(fn=cmd_next_season)
    p = sub.add_parser("status")
    p.add_argument("--root", required=True)
    p.set_defaults(fn=cmd_status)
    a = ap.parse_args(argv)
    if a.cmd == "status":
        return a.fn(a)
    # every command that changes the root takes the root's exclusive lock (tools/rootlock.py): a recovery set, which needs a root that does not move, takes the same one
    try:
        with RL.hold(a.root, "broadcast_build.py " + a.cmd):
            return a.fn(a)
    except RL.Busy as e:
        print(json.dumps({"busy": True, "detail": str(e)}), file=sys.stderr)
        return RL.EXIT_BUSY


if __name__ == "__main__":
    sys.exit(main())

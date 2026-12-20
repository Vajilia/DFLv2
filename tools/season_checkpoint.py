#!/usr/bin/env python3
"""End-of-season CHECKPOINT: a recovery set (league + private store + public folder, tools/recovery_set.py) taken only after a VERIFIED TERMINAL COMPLETION of the season on air, plus
what a later restore needs to prove it came back whole. Private tooling: nothing here is deployed, scheduled or run against a league unless the owner says so.

  season_checkpoint.py create  --root R --public P --out CP --guard G [--no-guard] [--evidence DIR] [--config FILE] [--note TEXT]
  season_checkpoint.py verify  CP [--deep]
  season_checkpoint.py restore CP DEST                 DEST is a NEW folder; nothing is started
  season_checkpoint.py check   DEST CP [--expect-pause]    the post-restore proof, runnable again at any time before a restart

What create refuses (all of it is listed, nothing is written): the daemon runs (its lock is held); the season is not "complete" in BOTH the private completion record and the public status
(a stale or finishing status never counts); the status heartbeat says the export failed (a league runner that is running is refused by the recovery set itself); a successor is committed or planned (carry record, hand-over hold,
any plan under store/seasons); a monitor folder that is missing, unreadable, inside the root or public folder, latched, without a heartbeat or with one older than the season's completion (--no-guard says plainly there was none); a clock that is not paused at or after the season's end; a completion record, plan and schedule that name different seasons; any reveal due at the clock's position that is not public as committed (re-derived from the plan and builds, so a stale record cannot hide it); games that do not reconcile (duplicate, missing or extra ids or files); any credential-looking file in the store, league or public folder. The owner's access token lives beside the root, never inside it.

What a checkpoint holds: set/ (the recovery set: public, store with the owner's private review notes and audit, league), evidence/ (the monitor's own files, copied with digests), config/ (the
site configuration, if given), and CHECKPOINT.json: the completion records' digests, the clock record, the notes' digest and count, counts of what the public folder holds, the league digest,
the revision and tool digests that made it, and the measured files, bytes and inodes.

What restore does: DEST gets root/ (league and the private store) and public/ side by side (a public folder inside the private root is refused by the daemon); verifies the whole checkpoint again (every byte) BEFORE writing anything; restores into DEST with real copies (never hard links); proves the restored bytes equal the
checkpoint's, independently of the tools that wrote them, and the position, the histories, the notes, the playback, the completion and the absence of a successor; only then adds an empty
store/PAUSE, so that whatever is started later on DEST stays paused until an operator resumes it on purpose (the owner's page cannot lift a pause it did not make). Nothing is started.
"""
import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import public_backup as PBK  # noqa: E402
import recovery_set as RS  # noqa: E402
from dflsite import status as ST  # noqa: E402
from dflsite import season as SE  # noqa: E402
from dflsite import broadcast as BC  # noqa: E402

FORMAT = "dfl-season-checkpoint"
DESCRIPTOR = "CHECKPOINT.json"
SECRET = re.compile(r"(^|/)(token|\.env|credentials[^/]*|secret[^/]*|[^/]*\.pem|[^/]*\.key|id_rsa[^/]*|owner_control\.token)$", re.I)
NOTES = os.path.join("owner_control", "review", "notes.jsonl")
TOOLS = ("season_checkpoint.py", "recovery_set.py", "public_backup.py", "league_backup.py")


class Refused(Exception):
    pass


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def jload(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def walk(top):
    """(relative path, absolute path) of every regular file under top, sorted; a symbolic link is never followed and is reported by the caller's check."""
    out = []
    for d, dirs, files in os.walk(top):
        dirs.sort()
        for n in sorted(files):
            p = os.path.join(d, n)
            out.append((os.path.relpath(p, top), p))
    return out


def tree_digests(top, skip=()):
    return {rel: sha(p) for rel, p in walk(top) if rel not in skip}


def measure(top):
    files = bytes_ = dirs = alloc = 0
    for d, ds, fs in os.walk(top):
        dirs += 1
        alloc += os.lstat(d).st_blocks * 512
        for n in fs:
            files += 1
            try:
                st = os.lstat(os.path.join(d, n))
                bytes_ += st.st_size
                alloc += st.st_blocks * 512
            except OSError:
                pass
    return {"files": files, "directories": dirs, "inodes": files + dirs, "bytes": bytes_, "allocated_bytes": alloc}


def lock_free(path):
    """True when nothing holds the advisory lock on `path` (or it does not exist)."""
    if not os.path.exists(path):
        return True
    fd = os.open(path, os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False
    finally:
        os.close(fd)


def consistency(store, public):
    """Read-only checks that hold for the LIVE tree and again for the SNAPSHOT: the clock is paused at or after the season's end, the completion record, the plan and the schedule name the same season, and
    every reveal due at the clock's position is public with its committed bytes (re-derived from the plan and builds, not taken from the completion record, which can be stale)."""
    problems = []
    try:
        clock, plan, comp = jload(os.path.join(store, "clock.json")), jload(os.path.join(store, "plan.json")), jload(os.path.join(store, "season_completion.json"))
        builds = jload(os.path.join(store, "builds.json"))
    except (OSError, ValueError) as e:
        return ["cannot read the clock, plan, builds or completion record: %s" % type(e).__name__]
    if clock.get("state") != "paused":
        problems.append("the broadcast clock is %r, not paused: a checkpoint is taken from a paused clock" % clock.get("state"))
    season = plan.get("season")
    if comp.get("season") != season:
        problems.append("the completion record is for season %r but the plan on air is season %r" % (comp.get("season"), season))
    try:
        sched = jload(os.path.join(public, "broadcast", "schedule.json"))
        gids = [g["gid"] for w in sched["windows"] for g in w["games"]]
        wrong = [g for g in gids if not g.startswith("S%03d/" % int(season))]
        if wrong or not gids:
            problems.append("the public schedule does not belong to season %s (%d games, e.g. %s)" % (season, len(gids), (wrong or ["none"])[0]))
    except (OSError, ValueError, KeyError, TypeError):
        problems.append("the public schedule is unreadable")
    try:
        view = SE.materialize(plan, builds)
        if view.end_s is None:
            problems.append("the season's builds are not complete: it has no end on the clock")
        else:
            pos = float(clock.get("anchor_pos", -1))
            if pos < view.end_s - 1e-6:
                problems.append("the clock stands at %.1f, before the season's end at %.1f" % (pos, view.end_s))
            left = BC.pending_reveals(store, public, view.reveals, pos)
            if left:
                problems.append("%d reveals due at the clock's position are not public as committed (first: %s: %s)" % (len(left), left[0][0], left[0][1]))
    except Exception as e:  # noqa: BLE001 - any failure to re-derive is a refusal, never a pass
        problems.append("the due files could not be re-derived from the plan and builds: %s: %s" % (type(e).__name__, str(e)[:160]))
    return problems


def binding(root):
    """The daemon's own record of the monitor folder its last launch obeyed (store/guard_binding.json), or None if no daemon was ever launched on this root."""
    try:
        return jload(os.path.join(root, "store", "guard_binding.json"))
    except (OSError, ValueError):
        return None


def bound_problems(guard, root, public):
    """The folder named by the caller must be the one this root's daemon was launched with, and the daemon's record must be for this root and public folder."""
    b = binding(root)
    if b is None:
        return ["no launch record (store/guard_binding.json) says which monitor folder this root's daemon obeyed, so %s cannot be shown to be its monitor" % guard]
    out = []
    if b.get("root") != os.path.realpath(root) or b.get("public") != os.path.realpath(public):
        out.append("the launch record is for %s / %s, not this root and public folder" % (b.get("root"), b.get("public")))
    if not b.get("guard"):
        out.append("the daemon was launched without a monitor folder; give --no-guard, not %s" % guard)
    elif b["guard"] != os.path.realpath(guard):
        out.append("the daemon was launched with monitor folder %s, not %s" % (b["guard"], guard))
    return out


def guard_problems(guard, root, public, comp):
    """The configured monitor folder: given, a readable directory outside the root and public, free of a latch, and showing a monitor heartbeat written at or after this season's completion (a folder left over
    from another run, or an unrelated one, has an older or no heartbeat). The tool cannot prove which root a monitor was watching; it proves the folder is a monitor's and was alive after completion."""
    if not guard:
        return ["no monitor folder was given (--guard); a guarded checkpoint needs the folder the daemon obeyed, or --no-guard to say plainly that there was none"]
    g = os.path.abspath(guard)
    if not os.path.isdir(g) or not os.access(g, os.R_OK | os.X_OK):
        return ["the monitor folder %s is missing or not readable" % guard]
    for inner in (root, public):
        if g == os.path.abspath(inner) or g.startswith(os.path.abspath(inner) + os.sep):
            return ["the monitor folder %s is inside %s: not a separate monitor folder" % (guard, inner)]
    problems = bound_problems(guard, root, public)
    if os.path.exists(os.path.join(g, "TRIPPED")):
        problems.append("the monitor's trip latch is set (%s)" % os.path.join(g, "TRIPPED"))
    try:
        hb = jload(os.path.join(g, "heartbeat"))
        at, done = float(hb["at"]), float((comp or {}).get("complete_wall") or 0)
        if hb.get("root") != os.path.realpath(root) or hb.get("public") != os.path.realpath(public):
            problems.append("the heartbeat in %s was written by a monitor watching %s / %s, not this root and public folder" % (guard, hb.get("root"), hb.get("public")))
        if at < done:
            problems.append("the monitor's last heartbeat (%.0f) is older than this season's completion (%.0f): this is not the folder that watched it" % (at, done))
    except (OSError, ValueError, KeyError, TypeError):
        problems.append("the monitor folder has no readable heartbeat: it is not a monitor's folder")
    return problems


def preconditions(root, public, guard=None, no_guard=False):
    store = os.path.join(root, "store")
    problems = []
    if not lock_free(os.path.join(store, "daemon.lock")):
        problems.append("the broadcast daemon is running (store/daemon.lock is held): stop it first; a checkpoint is taken from a stopped, complete season")
    try:
        comp = jload(os.path.join(store, "season_completion.json"))
        if comp.get("state") != "complete" or comp.get("pending"):
            problems.append("the private completion record says %r with %s pending reveals, not complete" % (comp.get("state"), comp.get("count")))
    except (OSError, ValueError):
        comp = None
        problems.append("there is no readable store/season_completion.json: completion is not verified")
    try:
        st = jload(os.path.join(public, ST.FILE))
        if st.get("season_state") != "complete":
            problems.append("the public status says %r, not complete" % st.get("season_state"))
        if not (st.get("export") or {}).get("ok"):
            problems.append("the public status heartbeat says the last export failed")
    except (OSError, ValueError):
        problems.append("there is no readable public status heartbeat")
    if os.path.exists(os.path.join(store, "carry.json")):
        problems.append("a successor season is committed (store/carry.json): this is not a terminal season")
    sd = os.path.join(store, "seasons")
    if os.path.isdir(sd) and os.listdir(sd):
        problems.append("a successor season's plan or builds are in store/seasons (%s)" % ", ".join(sorted(os.listdir(sd))[:3]))
    if os.path.exists(os.path.join(store, "handover_hold.json")):
        problems.append("a hand-over hold is recorded (store/handover_hold.json)")
    if not no_guard:
        problems += guard_problems(guard, root, public, comp)
    else:
        if guard:
            problems.append("--guard and --no-guard were both given")
        b = binding(root)
        if b is not None and b.get("guard"):
            problems.append("--no-guard is refused: this root's daemon was launched with monitor folder %s" % b["guard"])
    if comp is not None:
        problems += consistency(store, public)
    for top in ("store", "league", "public"):
        base = os.path.join(root, top) if top != "public" else public
        for rel, _ in walk(base):
            if SECRET.search(rel):
                problems.append("a credential-looking file is inside the %s folder: %s (a checkpoint never carries credentials)" % (top, rel))
    return problems, comp


def histories(public):
    """What the public folder holds, by meaning: release directories, story items, honors parts, and the GAMES reconciled three ways (the schedule's game ids, the replay index with its payload files, the
    ended live directories). Index and metadata files are not counted as game payloads."""
    def n(rel):
        p = os.path.join(public, rel)
        return len(os.listdir(p)) if os.path.isdir(p) else 0
    hdir = os.path.join(public, "broadcast", "honors")
    honors = sorted(os.path.relpath(p, hdir) for _, p in walk(hdir)) if os.path.isdir(hdir) else []
    rdir = os.path.join(public, "broadcast", "replays")
    try:
        entries = jload(os.path.join(rdir, "index.json")).get("games", [])
    except (OSError, ValueError):
        entries = []
    ids = [e.get("gid") for e in entries]
    dup = sorted({g for g in ids if ids.count(g) > 1})
    want = sorted(e.get("replay") for e in entries)
    have = sorted(f for f in (os.listdir(rdir) if os.path.isdir(rdir) else []) if f != "index.json" and not f.startswith("."))
    try:
        sched = [g["gid"] for w in jload(os.path.join(public, "broadcast", "schedule.json"))["windows"] for g in w["games"]]
    except (OSError, ValueError, KeyError):
        sched = []
    ldir = os.path.join(public, "broadcast", "live")
    ended = sorted(d for d in (os.listdir(ldir) if os.path.isdir(ldir) else []) if os.path.isfile(os.path.join(ldir, d, "end.json")))
    sched_dirs, replay_dirs = {BC.safe(g) for g in sched}, {BC.safe(g) for g in set(ids)}
    games = {"scheduled": len(set(sched)), "scheduled_duplicates": sorted({g for g in sched if sched.count(g) > 1})[:5], "replay_index_entries": len(ids), "replay_unique_ids": len(set(ids)), "replay_duplicate_ids": dup[:5],
             "replay_payload_files": len(have), "replay_indexed_but_missing": sorted(set(want) - set(have))[:5], "replay_payload_not_indexed": sorted(set(have) - set(want))[:5],
             "ended_live_directories": len(ended), "scheduled_without_ended_live": sorted(sched_dirs - set(ended))[:5], "ended_live_not_scheduled": sorted(set(ended) - sched_dirs)[:5],
             "scheduled_without_replay": sorted(sched_dirs - replay_dirs)[:5], "replay_not_scheduled": sorted(replay_dirs - sched_dirs)[:5]}
    return {"stats_releases": n("stats/releases"), "transactions_releases": n("transactions/releases"), "stories_items": n("stories/items"), "games": games, "honors_files": honors}


def game_problems(h):
    g = h["games"]
    bad = [k for k in ("scheduled_duplicates", "replay_duplicate_ids", "replay_indexed_but_missing", "replay_payload_not_indexed", "scheduled_without_ended_live", "ended_live_not_scheduled", "scheduled_without_replay", "replay_not_scheduled") if g[k]]
    if g["scheduled"] != g["replay_unique_ids"] or g["scheduled"] != g["ended_live_directories"] or g["replay_payload_files"] != g["replay_unique_ids"] or not g["scheduled"]:
        bad.append("counts disagree (scheduled %d, replay ids %d, replay payload files %d, ended live directories %d)" % (g["scheduled"], g["replay_unique_ids"], g["replay_payload_files"], g["ended_live_directories"]))
    return ["the games do not reconcile: " + ", ".join(bad)] if bad else []


def by_directory(top):
    """Files, apparent bytes and ALLOCATED bytes (blocks actually used on disk) per first- and second-level directory, so counts can be compared like for like."""
    out = {}
    for d, _, fs in os.walk(top):
        rel = os.path.relpath(d, top)
        parts = [] if rel == "." else rel.split(os.sep)
        keys = {".": None}
        if parts:
            keys[parts[0]] = None
        if len(parts) > 1:
            keys[os.sep.join(parts[:2])] = None
        for n in fs:
            try:
                st = os.lstat(os.path.join(d, n))
            except OSError:
                continue
            for k in keys:
                e = out.setdefault(k, {"files": 0, "bytes": 0, "allocated": 0})
                e["files"] += 1
                e["bytes"] += st.st_size
                e["allocated"] += st.st_blocks * 512
    return dict(sorted(out.items()))


def notes_record(store):
    p = os.path.join(store, NOTES)
    if not os.path.exists(p):
        return {"present": False, "lines": 0, "sha256": None}
    ids, lines = set(), 0
    with open(p, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            lines += 1
            ids.add(d["mark"]["id"])
    return {"present": True, "lines": lines, "unique_marks": len(ids), "sha256": sha(p)}


def git_state():
    try:
        rev = subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "-C", ROOT, "status", "--porcelain", "--", "src", "tools", "site"], capture_output=True, text=True, check=True).stdout.strip())
        return {"revision": rev, "source_modified": dirty}
    except (OSError, subprocess.CalledProcessError):
        return {"revision": None, "source_modified": None}


def league_digest(league_db):
    p = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "league_store.py"), "digest", league_db], capture_output=True, text=True)
    return json.loads(p.stdout) if p.returncode == 0 else {"error": (p.stderr or p.stdout)[-200:]}


def _fsync_dir(path):
    PBK.fsync_dir(path)


def create(root, public, out, guard=None, evidence=None, config=None, note=None, no_guard=False, hook=None):
    root, public, out = os.path.abspath(root), os.path.abspath(public), os.path.abspath(out)
    if os.path.exists(out) or os.path.exists(out + ".partial"):
        return {"ok": False, "stage": "destination", "problems": ["%s (or its .partial) exists: a checkpoint is never overwritten" % out]}
    problems, comp = preconditions(root, public, guard, no_guard)
    if problems:
        return {"ok": False, "stage": "preconditions", "problems": problems}
    store = os.path.join(root, "store")
    lockfd = os.open(os.path.join(store, "daemon.lock"), os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(lockfd, fcntl.LOCK_EX | fcntl.LOCK_NB)       # HELD for the whole snapshot: a daemon that starts meanwhile cannot take its own lock and refuses to run (broadcast_run.py)
    except BlockingIOError:
        os.close(lockfd)
        return {"ok": False, "stage": "preconditions", "problems": ["the broadcast daemon is running (store/daemon.lock is held)"]}
    try:
        return _create_locked(root, public, out, store, comp, evidence, config, note, hook, no_guard)
    finally:
        os.close(lockfd)                                         # (closing releases the lock; the lock file itself is left as the daemon expects it)


def _discard(part):
    """The checkpoint's own half-made folder (never the source) is removed when create refuses after the snapshot; a killed create leaves it, and no reader accepts a .partial."""
    shutil.rmtree(part, ignore_errors=True)


def _create_locked(root, public, out, store, comp, evidence, config, note, hook, no_guard=False):
    t0 = time.time()
    part = out + ".partial"
    os.makedirs(part)
    try:
        r = RS.create(root, public, os.path.join(part, "set"), note=note or "season checkpoint", hook=hook)
    except RS.Failed as e:
        _discard(part)
        return {"ok": False, "stage": "recovery set", "problems": [str(e)]}
    if not r.get("ok"):
        _discard(part)
        return {"ok": False, "stage": "recovery set", "problems": [str(r)[:500]]}
    sdir = os.path.join(part, "set")
    spub, sstore = os.path.join(sdir, "public", PBK.FILES), os.path.join(sdir, "store", PBK.FILES)
    again = consistency(sstore, spub)                             # the same checks on the SNAPSHOT: the cut itself must show a complete, paused season with every due file public
    again += game_problems(histories(spub))
    again += [x for x in ("the snapshot has a carry record" if os.path.exists(os.path.join(sstore, "carry.json")) else None,) if x]
    if again:
        _discard(part)
        return {"ok": False, "stage": "snapshot recheck", "problems": again}
    ev = []
    if evidence:
        os.makedirs(os.path.join(part, "evidence"))
        for rel, p in walk(os.path.abspath(evidence)):
            if SECRET.search(rel):
                continue
            dst = os.path.join(part, "evidence", rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(p, "rb") as a, open(dst, "wb") as b:
                for chunk in iter(lambda: a.read(1 << 20), b""):
                    b.write(chunk)
                b.flush()
                os.fsync(b.fileno())
            ev.append({"path": rel, "bytes": os.path.getsize(dst), "sha256": sha(dst)})
    cfg = None
    if config:
        os.makedirs(os.path.join(part, "config"))
        dst = os.path.join(part, "config", os.path.basename(config))
        with open(config, "rb") as a, open(dst, "wb") as b:
            b.write(a.read())
            b.flush()
            os.fsync(b.fileno())
        cfg = {"file": os.path.basename(config), "sha256": sha(dst)}
    snap_comp = jload(os.path.join(sstore, "season_completion.json"))
    clock = jload(os.path.join(sstore, "clock.json"))
    notes = notes_record(sstore)
    doc = {"format": FORMAT, "format_version": 2, "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": note,
           "terminal": {"completion_record_sha256": sha(os.path.join(sstore, "season_completion.json")), "completion": {k: snap_comp.get(k) for k in ("season", "state", "complete_wall")},
                        "public_status_sha256": sha(os.path.join(spub, ST.FILE)), "season_state": jload(os.path.join(spub, ST.FILE)).get("season_state"),
                        "no_successor": True, "rechecked_on_snapshot": True, "due_reveals_public": True, "unguarded": bool(no_guard)},
           "clock": clock, "notes": notes, "public": histories(spub),
           "league": league_digest(os.path.join(root, "league", "league.db")),
           "recovery_set_descriptor_sha256": sha(os.path.join(sdir, RS.DESCRIPTOR)), "evidence": ev, "config": cfg,
           "made_by": {"python": sys.version.split()[0], "tools": {n: sha(os.path.join(ROOT, "tools", n)) for n in TOOLS}, **git_state()}}
    doc["measured"] = measure(part)
    doc["by_directory"] = {"public": by_directory(spub), "store": by_directory(sstore)}
    doc["seconds"] = round(time.time() - t0, 1)
    after = notes_record(store)
    appended = max(0, after["lines"] - notes["lines"])           # notes the owner saved AFTER the cut: not in this checkpoint, reported, never lost (the source keeps them)
    p = os.path.join(part, DESCRIPTOR)
    with open(p + ".tmp", "w") as f:
        json.dump(doc, f, indent=1, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(p + ".tmp", p)
    os.replace(part, out)
    _fsync_dir(os.path.dirname(out))
    return {"ok": True, "checkpoint": out, "measured": doc["measured"], "seconds": doc["seconds"], "notes": notes, "notes_saved_after_the_cut": appended, "public": doc["public"]}


def verify(cp, deep=True):
    cp = os.path.abspath(cp)
    problems = []
    if cp.endswith(".partial") or not os.path.isfile(os.path.join(cp, DESCRIPTOR)):
        return {"ok": False, "problems": ["%s is not a finished checkpoint" % cp]}
    try:
        doc = jload(os.path.join(cp, DESCRIPTOR))
    except ValueError:
        return {"ok": False, "problems": ["%s is not readable JSON" % DESCRIPTOR]}
    if doc.get("format") != FORMAT:
        problems.append("not a season checkpoint")
    sdir = os.path.join(cp, "set")
    if sha(os.path.join(sdir, RS.DESCRIPTOR)) != doc.get("recovery_set_descriptor_sha256"):
        problems.append("the recovery set is not the one this checkpoint recorded")
    for e in doc.get("evidence", []):
        p = os.path.join(cp, "evidence", e["path"])
        if not os.path.isfile(p) or sha(p) != e["sha256"]:
            problems.append("evidence file %s is missing or changed" % e["path"])
    if doc.get("config") and sha(os.path.join(cp, "config", doc["config"]["file"])) != doc["config"]["sha256"]:
        problems.append("the recorded site configuration changed")
    spub, sstore = os.path.join(sdir, "public", PBK.FILES), os.path.join(sdir, "store", PBK.FILES)
    try:
        if sha(os.path.join(sstore, "season_completion.json")) != doc["terminal"]["completion_record_sha256"] or sha(os.path.join(spub, ST.FILE)) != doc["terminal"]["public_status_sha256"]:
            problems.append("a completion record is not the one that proved completion")
    except OSError:
        problems.append("a completion record is missing from the set")
    if notes_record(sstore) != doc.get("notes"):
        problems.append("the review notes are not the ones this checkpoint recorded")
    if not problems:
        v = RS.verify(sdir, deep=deep)
        problems += ["set: " + x for x in v["problems"]]
    return {"ok": not problems, "problems": problems[:30], "checkpoint": cp}


def check(dest, cp, expect_pause=False):
    """The proof that a restored tree is the checkpoint: every byte, then what the bytes mean. Returns a list of {name, ok, detail}."""
    dest, cp = os.path.abspath(dest), os.path.abspath(cp)
    doc = jload(os.path.join(cp, DESCRIPTOR))
    sdir = os.path.join(cp, "set")
    res = []

    def add(name, ok, detail=""):
        res.append({"name": name, "ok": bool(ok), "detail": detail})
    allowed_extra = {"PAUSE"} if expect_pause else set()
    where = {"public": os.path.join(dest, "public"), "store": os.path.join(dest, "root", "store"), "league": os.path.join(dest, "root", "league")}
    for part, src in (("public", os.path.join(sdir, "public", PBK.FILES)), ("store", os.path.join(sdir, "store", PBK.FILES))):
        want, got = tree_digests(src), tree_digests(where[part])
        extra = sorted(k for k in got if k not in want and not (part == "store" and k in allowed_extra))
        missing = sorted(k for k in want if k not in got)
        changed = sorted(k for k in want if k in got and want[k] != got[k])
        add("bytes: %s equal the checkpoint's (%d files)" % (part, len(want)), not (extra or missing or changed),
            "extra %s, missing %s, changed %s" % (extra[:3], missing[:3], changed[:3]) if (extra or missing or changed) else "")
    ld = league_digest(os.path.join(where["league"], "league.db"))
    add("league digest equals the checkpoint's", ld == doc["league"] and "error" not in ld, str(ld)[:160] if ld != doc["league"] else "")
    multi = [rel for top in ("public", "store", "league") for rel, p in walk(where[top]) if os.lstat(p).st_nlink > 1]
    add("no file shares an inode with another (no hard links)", not multi, str(multi[:3]))
    links = [os.path.join(d, n) for top in ("public", "store", "league") for d, ds, fs in os.walk(where[top]) for n in ds + fs if os.path.islink(os.path.join(d, n))]
    add("no symbolic links", not links, str(links[:3]))
    sec = [rel for top in ("public", "store", "league") for rel, _ in walk(where[top]) if SECRET.search(rel)]
    add("no credential-looking file", not sec, str(sec[:3]))
    store, public = where["store"], where["public"]
    add("no service is running on it (daemon lock free, no pid files)", lock_free(os.path.join(store, "daemon.lock")) and not [r for r, _ in walk(store) if r.endswith(".pid")])
    try:
        clock = jload(os.path.join(store, "clock.json"))
        add("position: the clock record is the checkpoint's", clock == doc["clock"], "" if clock == doc["clock"] else "%s vs %s" % (clock, doc["clock"]))
    except (OSError, ValueError):
        add("position: the clock record is the checkpoint's", False, "unreadable")
    try:
        comp, st = jload(os.path.join(store, "season_completion.json")), jload(os.path.join(public, ST.FILE))
        add("completion: private record complete, public status complete", comp.get("state") == "complete" and st.get("season_state") == "complete" and not comp.get("pending"))
    except (OSError, ValueError):
        add("completion: private record complete, public status complete", False, "unreadable")
    add("no successor: no carry record, no plan in store/seasons, no hold", not os.path.exists(os.path.join(store, "carry.json")) and not (os.path.isdir(os.path.join(store, "seasons")) and os.listdir(os.path.join(store, "seasons")))
        and not os.path.exists(os.path.join(store, "handover_hold.json")))
    h = histories(public)
    add("histories equal the checkpoint's (%d stats and %d transactions releases, %d unique games, %d replay payload files)" % (h["stats_releases"], h["transactions_releases"], h["games"]["replay_unique_ids"], h["games"]["replay_payload_files"]), h == doc["public"], "" if h == doc["public"] else "%s vs %s" % (h, doc["public"]))
    add("games reconcile (schedule, replay index and files, ended live directories: no duplicate, missing or extra)", not game_problems(h), "; ".join(game_problems(h)))
    nr = notes_record(store)
    add("review notes: same bytes, same %d lines, %s marks" % (doc["notes"]["lines"], doc["notes"].get("unique_marks")), nr == doc["notes"], "" if nr == doc["notes"] else "%s vs %s" % (nr, doc["notes"]))
    if expect_pause:
        p = os.path.join(store, "PAUSE")
        add("paused on purpose: an empty store/PAUSE exists, so nothing resumes by itself", os.path.isfile(p) and os.path.getsize(p) == 0)
    return res


def relayout(dest):
    """RS.restore puts league, store and public side by side in one folder; the daemon refuses a public folder INSIDE the private root, so the public folder moves out beside it."""
    os.rename(os.path.join(dest, "root", "public"), os.path.join(dest, "public"))
    _fsync_dir(dest)
    _fsync_dir(os.path.join(dest, "root"))


def restore(cp, dest):
    cp, dest = os.path.abspath(cp), os.path.abspath(dest)
    t0 = time.time()
    v = verify(cp, deep=True)
    if not v["ok"]:
        return {"ok": False, "stage": "verify checkpoint", "problems": v["problems"]}
    if os.path.exists(dest) and (not os.path.isdir(dest) or os.listdir(dest)):
        return {"ok": False, "stage": "destination", "problems": ["%s exists and is not empty" % dest]}
    os.makedirs(dest, exist_ok=True)
    r = RS.restore(os.path.join(cp, "set"), os.path.join(dest, "root"))
    if not r.get("ok"):
        return {"ok": False, "stage": "restore set: " + str(r.get("stage")), "problems": r.get("problems")}
    relayout(dest)
    before = check(dest, cp, expect_pause=False)
    if not all(c["ok"] for c in before):
        return {"ok": False, "stage": "check before any pause is added", "checks": before, "dest": dest}
    p = os.path.join(dest, "root", "store", "PAUSE")
    with open(p, "w") as f:
        f.flush()
        os.fsync(f.fileno())
    _fsync_dir(os.path.join(dest, "root", "store"))
    after = check(dest, cp, expect_pause=True)
    doc = jload(os.path.join(cp, DESCRIPTOR))
    rec = {"format": "dfl-checkpoint-restore", "restored_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "from": cp, "checkpoint_created_at": doc["created_at"],
           "checkpoint_descriptor_sha256": sha(os.path.join(cp, DESCRIPTOR)), "added": ["root/store/PAUSE (empty): the restored broadcast stays paused until an operator resumes it"],
           "started": [], "measured": measure(dest), "layout": "DEST/root/{league,store} and DEST/public: the daemon refuses a public folder inside the private root", "seconds": round(time.time() - t0, 1), "checks": after}
    with open(os.path.join(dest, "RESTORE_RECORD.json"), "w") as f:
        json.dump(rec, f, indent=1, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    return {"ok": all(c["ok"] for c in after), "dest": dest, "measured": rec["measured"], "seconds": rec["seconds"], "checks": after}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("create"); p.add_argument("--root", required=True); p.add_argument("--public", required=True); p.add_argument("--out", required=True)
    p.add_argument("--guard"); p.add_argument("--no-guard", action="store_true"); p.add_argument("--evidence"); p.add_argument("--config"); p.add_argument("--note")
    p = sub.add_parser("verify"); p.add_argument("cp"); p.add_argument("--deep", action="store_true")
    p = sub.add_parser("restore"); p.add_argument("cp"); p.add_argument("dest")
    p = sub.add_parser("check"); p.add_argument("dest"); p.add_argument("cp"); p.add_argument("--expect-pause", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "create":
        out = create(a.root, a.public, a.out, a.guard, a.evidence, a.config, a.note, a.no_guard)
    elif a.cmd == "verify":
        out = verify(a.cp, a.deep)
    elif a.cmd == "restore":
        out = restore(a.cp, a.dest)
    else:
        c = check(a.dest, a.cp, a.expect_pause)
        out = {"ok": all(x["ok"] for x in c), "checks": c}
    print(json.dumps(out, indent=1, sort_keys=True))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""End-of-season CHECKPOINT: a recovery set (league + private store + public folder, tools/recovery_set.py) taken only after a VERIFIED TERMINAL COMPLETION of the season on air, plus
what a later restore needs to prove it came back whole. Private tooling: nothing here is deployed, scheduled or run against a league unless the owner says so.

  season_checkpoint.py create  --root R --public P --out CP [--evidence DIR] [--config FILE] [--note TEXT]
  season_checkpoint.py verify  CP [--deep]
  season_checkpoint.py restore CP DEST                 DEST is a NEW folder; nothing is started
  season_checkpoint.py check   DEST CP [--expect-pause]    the post-restore proof, runnable again at any time before a restart

What create refuses (all of it is listed, nothing is written): the daemon runs (its lock is held); the season is not "complete" in BOTH the private completion record and the public status
(a stale or finishing status never counts); the status heartbeat says the export failed (a league runner that is running is refused by the recovery set itself); a successor is committed or planned (carry record, hand-over hold,
any plan under store/seasons); a monitor trip latch; any credential-looking file in the store, league or public folder. The owner's access token lives beside the root, never inside it.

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
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import public_backup as PBK  # noqa: E402
import recovery_set as RS  # noqa: E402
from dflsite import status as ST  # noqa: E402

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
    files = bytes_ = dirs = 0
    for d, ds, fs in os.walk(top):
        dirs += 1 + 0 * len(ds)
        for n in fs:
            files += 1
            try:
                bytes_ += os.lstat(os.path.join(d, n)).st_size
            except OSError:
                pass
    return {"files": files, "directories": dirs, "inodes": files + dirs, "bytes": bytes_}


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


def preconditions(root, public, guard=None):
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
    if guard and os.path.exists(os.path.join(guard, "TRIPPED")):
        problems.append("the monitor's trip latch is set (%s)" % os.path.join(guard, "TRIPPED"))
    for top in ("store", "league", "public"):
        base = os.path.join(root, top) if top != "public" else public
        for rel, _ in walk(base):
            if SECRET.search(rel):
                problems.append("a credential-looking file is inside the %s folder: %s (a checkpoint never carries credentials)" % (top, rel))
    return problems, comp


def histories(public):
    def n(rel):
        p = os.path.join(public, rel)
        return len(os.listdir(p)) if os.path.isdir(p) else 0
    honors = sorted(os.path.relpath(p, os.path.join(public, "broadcast", "honors")) for _, p in walk(os.path.join(public, "broadcast", "honors"))) if os.path.isdir(os.path.join(public, "broadcast", "honors")) else []
    return {"stats_releases": n("stats/releases"), "transactions_releases": n("transactions/releases"), "stories_items": n("stories/items"),
            "playback_games": len([x for x in walk(os.path.join(public, "broadcast", "live")) if x[0].endswith("end.json")]) if os.path.isdir(os.path.join(public, "broadcast", "live")) else 0,
            "replays": n("broadcast/replays"), "honors_files": honors}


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


def create(root, public, out, guard=None, evidence=None, config=None, note=None):
    root, public, out = os.path.abspath(root), os.path.abspath(public), os.path.abspath(out)
    if os.path.exists(out) or os.path.exists(out + ".partial"):
        return {"ok": False, "stage": "destination", "problems": ["%s (or its .partial) exists: a checkpoint is never overwritten" % out]}
    problems, comp = preconditions(root, public, guard)
    if problems:
        return {"ok": False, "stage": "preconditions", "problems": problems}
    store = os.path.join(root, "store")
    t0 = time.time()
    part = out + ".partial"
    os.makedirs(part)
    try:
        r = RS.create(root, public, os.path.join(part, "set"), note=note or "season checkpoint")
    except RS.Failed as e:
        return {"ok": False, "stage": "recovery set", "problems": [str(e)], "partial": part}
    if not r.get("ok"):
        return {"ok": False, "stage": "recovery set", "problems": [str(r)[:500]], "partial": part}
    sdir = os.path.join(part, "set")
    spub, sstore = os.path.join(sdir, "public", PBK.FILES), os.path.join(sdir, "store", PBK.FILES)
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
    clock = jload(os.path.join(sstore, "clock.json")) if os.path.exists(os.path.join(sstore, "clock.json")) else None
    doc = {"format": FORMAT, "format_version": 1, "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": note,
           "terminal": {"completion_record_sha256": sha(os.path.join(sstore, "season_completion.json")), "completion": {k: comp.get(k) for k in ("season", "state", "complete_wall")},
                        "public_status_sha256": sha(os.path.join(spub, ST.FILE)), "season_state": jload(os.path.join(spub, ST.FILE)).get("season_state"),
                        "no_successor": True},
           "clock": clock, "notes": notes_record(sstore), "public": histories(spub),
           "league": league_digest(os.path.join(root, "league", "league.db")),
           "recovery_set_descriptor_sha256": sha(os.path.join(sdir, RS.DESCRIPTOR)), "evidence": ev, "config": cfg,
           "made_by": {"python": sys.version.split()[0], "tools": {n: sha(os.path.join(ROOT, "tools", n)) for n in TOOLS}, **git_state()}}
    doc["measured"] = measure(part)
    doc["seconds"] = round(time.time() - t0, 1)
    p = os.path.join(part, DESCRIPTOR)
    with open(p + ".tmp", "w") as f:
        json.dump(doc, f, indent=1, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(p + ".tmp", p)
    os.replace(part, out)
    _fsync_dir(os.path.dirname(out))
    return {"ok": True, "checkpoint": out, "measured": doc["measured"], "seconds": doc["seconds"], "notes": doc["notes"], "public": doc["public"]}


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
    add("histories and playback counts equal the checkpoint's (%d stats and %d transactions releases, %d games, %d replays)" % (h["stats_releases"], h["transactions_releases"], h["playback_games"], h["replays"]), h == doc["public"], "" if h == doc["public"] else "%s vs %s" % (h, doc["public"]))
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
    p.add_argument("--guard"); p.add_argument("--evidence"); p.add_argument("--config"); p.add_argument("--note")
    p = sub.add_parser("verify"); p.add_argument("cp"); p.add_argument("--deep", action="store_true")
    p = sub.add_parser("restore"); p.add_argument("cp"); p.add_argument("dest")
    p = sub.add_parser("check"); p.add_argument("dest"); p.add_argument("cp"); p.add_argument("--expect-pause", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "create":
        out = create(a.root, a.public, a.out, a.guard, a.evidence, a.config, a.note)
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

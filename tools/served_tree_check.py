#!/usr/bin/env python3
"""Allow-list check of the two folders the public web server will serve, run BEFORE a hostname is pointed at them (offline; read-only; standard library only).

  served_tree_check.py site --site-root R --reference DIR
        R (the installed site, e.g. $BASE/site/current) must be exactly DIR (the reviewed code's site/ folder, e.g. $BASE/repo/site): the same set of files, each with the same
        size and SHA-256. A file that DIR does not have fails EVEN IF IT HAS AN ORDINARY PUBLIC NAME (notes.json, assets/extra.js, readme.txt): the Caddy rules hide private NAMES,
        they cannot know that a file with a harmless name was never reviewed.
  served_tree_check.py feed --feed-root R
        R (the feed folder) may hold only: latest.json (a dfl-public-feed pointer naming a release that exists), releases/<name>/manifest.json, and in each release directory exactly the
        files its manifest lists, with the size and SHA-256 it lists, plus the publisher's two own dotfiles (.publish.lock, .export_inputs.json), which the server answers 404 for.
        Anything else fails: another top-level name, a file in a release the manifest does not list, a listed file that is missing or changed, a release name that is not
        e<digits>-<10 hex>, a `.tmp-` leftover (a publisher is, or was, in flight), a symlink, a hard link, a dotfile, an empty directory.
        The BROADCAST folders (broadcast/, playback/, stats/, status.json ...) are not described by a release manifest: their exact file list is the plan's. Without --store the check FAILS
        CLOSED and names them. With --store STORE (the private store of the run that publishes into this feed, read only) every public file must be a name the plan has (the independent
        oracle tools/broadcast_season_check.py, the same list the monitor enforces) and must not be released before its time: nothing may be listed that the broadcast position
        (--position S, else the store clock, else 0) plus --tolerance (default 0: STRICT, so run it with the daemon stopped or paused; the monitor's own 6 s margin is for a live tick) allows.
        Four independent layers, each reported on its own line: (1) plan names: a file the plan does not have; (2) eligibility: a file the position does not yet allow; (3) required files:
        a file the position requires that is absent; (4) content: the tree the daemon's own placement code (broadcast.reconcile) builds from the store at that position, in a scratch folder, must match
        byte for byte (JSON files by value), so altered content under an allowed name fails. Files from earlier seasons are name-checked only (their source is not in this store). Temporary `.tmp-`
        names fail (the publisher is, or was, in flight). Further layers: (5) reference completeness: every file the placement code makes at the position (in all sampled positions) must be present; (6) status.json is
        validated against the public schema (dfl-feed-status 1, exact keys, plain words and times only, no path or message) and the state the plan gives (release and event counts from the pointers,
        runner paused when the store clock is paused), never name-only; broadcast/clock.json must equal the store clock; (7) no file may be left to a name check: a file the reference cannot make (a
        prior season's, say) fails a single-season launch unless --allow-unverified-prior-seasons is given explicitly.
        WHAT THIS IS: layers 4-7 are a CONSISTENCY check of the served tree against the daemon's own placement code, which shares production logic with the publisher; they do not prove that logic
        right. Timing and spoiler properties stay with the independent checks (tools/rehearsal_check.py, tools/broadcast_season_check.py)."""
import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUBLISHER_DOTFILES = (".publish.lock", ".export_inputs.json")
RELEASE = re.compile(r"^e\d+-[0-9a-f]{10}$")
SECRET = re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|(?i:\b(?:password|passwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token)\b[\"']?\s*[:=]\s*[\"']?[A-Za-z0-9/+_.=-]{8,})|\bgh[pousr]_[A-Za-z0-9]{20,}|\bAKIA[0-9A-Z]{16}\b|\bsk-[A-Za-z0-9]{20,}|DFL-[A-Z]*-?CANARY")
MAX_SCAN = 8 * 1024 * 1024


class Report:
    def __init__(self):
        self.failed = 0
        self.lines = []

    def check(self, ok, text):
        self.lines.append(("PASS " if ok else "FAIL ") + text)
        if not ok:
            self.failed += 1
        return ok


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def walk(root, rep, label):
    """Every entry under root as {relpath: kind}; kinds are file, dir. Symlinks, hard links and special files are failures here (never followed)."""
    entries = {}
    bad = []
    for dp, dns, fns in os.walk(root, followlinks=False):
        for n in list(dns):
            p = os.path.join(dp, n)
            if os.path.islink(p):
                bad.append((os.path.relpath(p, root), "symlink to a directory")); dns.remove(n)
            else:
                entries[os.path.relpath(p, root)] = "dir"
        for n in fns:
            p = os.path.join(dp, n)
            rel = os.path.relpath(p, root)
            st = os.lstat(p)
            if stat.S_ISLNK(st.st_mode):
                bad.append((rel, "symlink"))
            elif not stat.S_ISREG(st.st_mode):
                bad.append((rel, "not a regular file"))
            elif st.st_nlink > 1:
                bad.append((rel, "hard link (%d names)" % st.st_nlink))
            else:
                entries[rel] = "file"
    rep.check(not bad, "%s: no symlink, hard link or special file%s" % (label, "" if not bad else " (found %d, e.g. %s: %s)" % (len(bad), bad[0][0], bad[0][1])))
    return entries


def scan_secrets(root, rels, rep, label):
    hit = []
    for rel in rels:
        try:
            with open(os.path.join(root, rel), "rb") as f:
                raw = f.read(MAX_SCAN)
        except OSError as e:
            hit.append("%s unreadable (%s)" % (rel, e)); continue
        if SECRET.search(raw):
            hit.append(rel)
    rep.check(not hit, "%s: no credential-looking text in %d served files%s" % (label, len(rels), "" if not hit else " (found in %s)" % hit[:3]))


def check_site(site_root, reference, rep):
    for what, p in (("site root", site_root), ("reference", reference)):
        if not rep.check(os.path.isdir(p), "%s %s is a directory" % (what, "given")):
            return
    mine = walk(site_root, rep, "site root")
    ref = walk(reference, rep, "reference site")
    mf = {r for r, k in mine.items() if k == "file"}
    rf = {r for r, k in ref.items() if k == "file"}
    extra, missing = sorted(mf - rf), sorted(rf - mf)
    rep.check(not extra, "site root: no file the reviewed site does not have%s" % ("" if not extra else " (%d extra, e.g. %s)" % (len(extra), extra[:3])))
    rep.check(not missing, "site root: no reviewed file missing%s" % ("" if not missing else " (%d missing, e.g. %s)" % (len(missing), missing[:3])))
    changed = []
    for r in sorted(mf & rf):
        with open(os.path.join(site_root, r), "rb") as a, open(os.path.join(reference, r), "rb") as b:
            if sha(a.read()) != sha(b.read()):
                changed.append(r)
    rep.check(not changed, "site root: every reviewed file is byte-identical (%d compared)%s" % (len(mf & rf), "" if not changed else "; DIFFERENT: %s" % changed[:3]))
    xdirs = sorted(r for r, k in mine.items() if k == "dir" and ref.get(r) != "dir")
    rep.check(not xdirs, "site root: no directory the reviewed site does not have%s" % ("" if not xdirs else " (%s)" % xdirs[:3]))
    rep.check(os.path.isfile(os.path.join(site_root, "index.html")), "site root: index.html exists")
    scan_secrets(site_root, sorted(mf), rep, "site root")


def reference_tree(store, pos):
    """The tree the daemon's own placement code (the season broadcaster's schedule and reveals, then broadcast.reconcile) makes at `pos`, in a scratch folder.
    Read only on the store: the clock and state files live in a second scratch folder and the constructor's carry-record repair is switched off for this
    instance. Returns (folder, {relpath}, [(at_s, events, release)] of the season's release pointers)."""
    from dflsite import broadcast as B
    from dflsite import season as S
    d = tempfile.mkdtemp(prefix="served-ref-")
    state = tempfile.mkdtemp(prefix="served-ref-state-")
    old, repair = B.FSYNC, S.SeasonBroadcaster._sync_carry_commit
    B.FSYNC = False
    S.SeasonBroadcaster._sync_carry_commit = lambda self: None
    try:
        bc = S.SeasonBroadcaster(store, d, guard_publication=False, state_dir=state)
        B.reconcile(store, d, bc.schedule(), pos, bc.view().reveals)
        pointers = [(float(x["at_s"]), int(x["events"]), x["release"]) for x in bc.view().pointers]
    finally:
        B.FSYNC = old
        S.SeasonBroadcaster._sync_carry_commit = repair
        shutil.rmtree(state, ignore_errors=True)
    return d, {os.path.relpath(os.path.join(dp, f), d) for dp, _, fs in os.walk(d) for f in fs}, pointers


def same_content(a, b):
    """Bytes equal, or (for JSON) values equal: the daemon re-serialises some files."""
    with open(a, "rb") as f, open(b, "rb") as g:
        x, y = f.read(), g.read()
    if x == y:
        return True
    try:
        return json.loads(x) == json.loads(y)
    except ValueError:
        return False


ISO = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
SAFE_WORD = re.compile(r"^[A-Za-z0-9_.:\-]*$")


def status_problems(doc, pointers_by_position, clock_state):
    """Why `doc` (feed/status.json) is not what the broadcaster writes at this position, as a list (empty when it is). The public schema is dfl-feed-status 1 as src/dflsite/season.py
    writes it: exactly these keys, times in UTC ISO form, counts, the runner's state word, no path, message or process id (every string is a plain word or a time); the release and the
    event counts must be the ones the plan's pointers give at a position in the window (`pointers_by_position`: a list of the pointer lists at each sampled position, with that position);
    a paused store clock must read paused."""
    bad = []
    if not isinstance(doc, dict):
        return ["not a JSON object"]
    top = {"format", "format_version", "checked_at", "league_events", "published_events", "release", "source", "export", "runner"}
    extra, absent = sorted(set(doc) - top - {"season_state"}), sorted(top - set(doc))
    if extra or absent:
        bad.append("keys differ from the public schema (unexpected %s, missing %s)" % (extra, absent))
        return bad
    if doc["format"] != "dfl-feed-status" or doc["format_version"] != 1 or doc["source"] != "broadcast":
        bad.append("format, format_version or source is not dfl-feed-status / 1 / broadcast")
    if doc.get("season_state", "complete") not in ("finishing", "complete"):
        bad.append("season_state is not finishing or complete")

    def words(o, where):
        if isinstance(o, dict):
            for k, v in o.items():
                words(v, where + "." + str(k))
        elif isinstance(o, str):
            if not SAFE_WORD.match(o):
                bad.append("%s holds text that is not a plain word or time" % where)
        elif not (o is None or isinstance(o, (bool, int, float))):
            bad.append("%s has an unexpected type" % where)
    words(doc, "status")
    if not (isinstance(doc["checked_at"], str) and ISO.match(doc["checked_at"])):
        bad.append("checked_at is not a UTC ISO time")
    ex, rn = doc["export"], doc["runner"]
    if not isinstance(ex, dict) or set(ex) != {"ok", "error", "last_success_at", "last_publish_at", "seconds"}:
        bad.append("export keys differ from the schema"); ex = {}
    elif ex["ok"] is not True or ex["error"] is not None:
        bad.append("export reports a failure")
    for k in ("last_success_at", "last_publish_at"):
        if ex.get(k) is not None and not (isinstance(ex[k], str) and ISO.match(ex[k])):
            bad.append("export.%s is not a UTC ISO time" % k)
    if not isinstance(rn, dict) or set(rn) != {"state", "updated_at", "pace_seconds", "next_event_due", "last_event_at", "events", "until_events", "limit_reached"}:
        bad.append("runner keys differ from the schema"); rn = {}
    else:
        if rn["state"] not in ("running", "paused"):
            bad.append("runner.state is not running or paused")
        if clock_state == "paused" and rn["state"] != "paused":
            bad.append("the store clock is paused but runner.state says %s" % rn["state"])
        if rn["limit_reached"] is not False:
            bad.append("runner.limit_reached is not false")
        if not (isinstance(rn["updated_at"], str) and ISO.match(rn["updated_at"])):
            bad.append("runner.updated_at is not a UTC ISO time")
    ok_state = False
    for _pos, pointers in pointers_by_position:
        due = [p for p in pointers if p[0] <= _pos]
        cur = max(due, key=lambda p: (p[0], p[1])) if due else None
        want = (cur[1], cur[1], cur[2]) if cur else (0, None, None)
        if (doc["league_events"], doc["published_events"], doc["release"]) == want and (not rn or rn.get("events") == (cur[1] if cur else 0)):
            ok_state = True
    if not ok_state:
        bad.append("the release and event counts (%s, %s, %s) are not what the plan's pointers give at this position" % (doc["league_events"], doc["published_events"], doc["release"]))
    return bad


def check_broadcast_tree(feed_root, store, position, rep, tolerance=0.0, allow_prior_seasons=False):
    """The plan-derived allow-list for a populated broadcast tree. Read only. Returns the served names (for the credential scan)."""
    sys.path.insert(0, os.path.join(ROOT, "src")); sys.path.insert(0, os.path.join(ROOT, "tools"))
    try:
        from dflsite import broadcast as B
        import broadcast_season_check as SC
        import rehearsal_check as RC
    except Exception as e:                                                       # fail closed with a readable line, never a traceback and never a pass
        rep.check(False, "the plan tools (src/dflsite, tools/broadcast_season_check.py, tools/rehearsal_check.py) could be imported from %s (%s: %s)" % (ROOT, type(e).__name__, str(e)[:100]))
        return []
    try:
        oracle = SC.FollowingOracle(store)
        everything, _ = oracle.expected(10 ** 9)
    except Exception as e:
        rep.check(False, "the plan could be read from the store (%s: %s)" % (type(e).__name__, str(e)[:120]))
        return []
    if position is None:
        try:
            position = B.Clock(store, os.path.join(store, "_unused")).position(time.time())
        except Exception:
            position = None
        position = 0.0 if position is None else position
    tol = float(tolerance)
    allowed, _ = oracle.expected(position + tol)
    due, _ = oracle.expected(position - tol) if position - tol > 0 else (set(), None)
    listing = SC.list_public(feed_root)
    tmp = sorted(f for f in listing if RC.under_tmp(f))
    rep.check(not tmp, "broadcast tree (temporary files): none, so no publisher is mid-write%s" % ("" if not tmp else " (%d, e.g. %s)" % (len(tmp), tmp[:3])))
    names = {f for f in listing if not RC.under_tmp(f) and f not in PUBLISHER_DOTFILES}
    unknown = sorted(f for f in names if f not in everything)                 # `Expected` supports membership and `listing - expected`, not set intersection
    early = sorted(f for f in names if f in everything and f not in allowed)
    missing = sorted(f for f in due if f not in listing and f != "broadcast/clock.json")
    rep.check(not unknown, "broadcast tree (1, plan names): every file is a name the plan has%s" % ("" if not unknown else " (%d the plan does not have, e.g. %s)" % (len(unknown), unknown[:3])))
    rep.check(not early, "broadcast tree (2, eligibility): nothing the position does not allow, at %.1f s with tolerance %.1f s%s" % (position, tol, "" if not early else " (%d released before its time, e.g. %s)" % (len(early), early[:3])))
    rep.check(not missing, "broadcast tree (3, required files): every file the position requires is present%s" % ("" if not missing else " (%d required files missing, e.g. %s)" % (len(missing), missing[:3])))
    # (4..7) the daemon's own placement code, run into a scratch folder, is the reference. This is a CONSISTENCY check (it shares production logic with the daemon): the independent
    # timing and spoiler checks (tools/rehearsal_check.py, tools/broadcast_season_check.py) remain the evidence for those properties.
    refs = []
    try:
        n = int(tol) + 1                                                  # every second of the window a live tick may have placed files in (strict: the single position)
        sampled = sorted({max(0.0, position - tol + k * (2 * tol / n if n > 1 else 0)) for k in range(n + 1)} | {position})
        for p in sampled:
            refs.append(reference_tree(store, p))
        altered = []
        for f in sorted(names):
            hits = [r for r in refs if f in r[1]]
            if hits and not any(same_content(os.path.join(feed_root, f), os.path.join(r[0], f)) for r in hits):
                altered.append(f)
        clock_doc = None
        try:
            clock_doc = B.get(os.path.join(store, "clock.json"))
        except OSError:
            pass
        mirror = os.path.join(feed_root, "broadcast", "clock.json")
        if "broadcast/clock.json" in names:
            if clock_doc is None or not same_content(mirror, os.path.join(store, "clock.json")):
                altered.append("broadcast/clock.json")
        verified = {f for f in names if any(f in r[1] for r in refs)} | ({"broadcast/clock.json"} & names)
        rep.check(not altered, "broadcast tree (4, content): every file matches what the daemon's own placement code builds from the store at this position (%d compared)%s" % (len(verified), "" if not altered else "; DIFFERENT: %s (%d)" % (altered[:3], len(altered))))
        # (5) reference completeness: a file every sampled reference makes, that the tree lacks, is an omission (not only what the plan oracle says is due)
        always = set.intersection(*[set(r[1]) for r in refs])
        omitted = sorted(f for f in always if f not in listing)
        rep.check(not omitted, "broadcast tree (5, reference completeness): every file the daemon's own placement code makes at this position is present%s" % ("" if not omitted else " (%d omitted, e.g. %s)" % (len(omitted), omitted[:3])))
        # (6) status.json: validated against the public schema and the expected state, never name-only
        sp = os.path.join(feed_root, "status.json")
        if os.path.isfile(sp) and not os.path.islink(sp):
            try:
                with open(sp, "rb") as fh:
                    sdoc = json.loads(fh.read())
                bad = status_problems(sdoc, [(p, r[2]) for p, r in zip(sampled, refs)], (clock_doc or {}).get("state"))
            except (OSError, ValueError) as e:
                bad = ["unreadable (%s)" % type(e).__name__]
        else:
            bad = ["status.json is missing"]
        rep.check(not bad, "broadcast tree (6, status.json): matches the public schema and the state the plan gives at this position%s" % ("" if not bad else "; PROBLEMS: %s" % bad[:3]))
        # (7) nothing is left to a name check: a file the reference does not make and that is not status.json or the clock mirror cannot be verified (prior seasons' files, say)
        unverified = sorted(f for f in names if f not in verified and f != "status.json")
        if allow_prior_seasons:
            rep.check(True, "broadcast tree (7, unverified files): %d files the reference does not make are checked by name only (--allow-unverified-prior-seasons)" % len(unverified))
        else:
            rep.check(not unverified, "broadcast tree (7, unverified files): none (a single-season launch has no file the reference cannot verify)%s" % ("" if not unverified else "; %d, e.g. %s" % (len(unverified), unverified[:3])))
    except Exception as e:
        rep.check(False, "broadcast tree (4-7, reference): the reference tree could be built from the store (%s: %s)" % (type(e).__name__, str(e)[:120]))
    finally:
        for r in refs:
            shutil.rmtree(r[0], ignore_errors=True)
    rep.check(True, "broadcast tree: %d files listed, %d allowed at this position, %d in the whole plan" % (len(names), len(allowed), len(everything)))
    return sorted(names)


def check_feed(feed_root, rep, store=None, position=None, tolerance=0.0, allow_prior_seasons=False):
    if not rep.check(os.path.isdir(feed_root), "feed root is a directory"):
        return
    entries = walk(feed_root, rep, "feed root")
    tops = sorted({r.split(os.sep)[0] for r in entries})
    allowed_top = {"latest.json", "releases", *PUBLISHER_DOTFILES}
    broadcast = [t for t in tops if t not in allowed_top and not t.startswith(".")]
    served = []
    if broadcast and store:
        served = check_broadcast_tree(feed_root, store, position, rep, tolerance, allow_prior_seasons)
    else:
        rep.check(not broadcast, "feed root: no top-level name outside latest.json and releases/%s" % ("" if not broadcast else
                  " (FOUND %s: broadcast folders have no release manifest, so without --store this tool refuses them; the list that decides them is the plan's, tools/rehearsal_check.py full)" % broadcast))
    dots = sorted(r for r in entries if any(part.startswith(".") for part in r.split(os.sep)) and r not in PUBLISHER_DOTFILES)
    rep.check(not dots, "feed root: no dotfile or temporary leftover other than the publisher's own%s" % ("" if not dots else " (%d, e.g. %s)" % (len(dots), dots[:3])))
    ptr = None
    lj = os.path.join(feed_root, "latest.json")
    try:
        with open(lj, "rb") as f:
            ptr = json.loads(f.read())
        ok = isinstance(ptr, dict) and ptr.get("format") == "dfl-public-feed" and RELEASE.match(str(ptr.get("release", "")))
    except (OSError, ValueError):
        ok = False
    rep.check(ok, "latest.json is a dfl-public-feed pointer naming a release")
    if os.path.isfile(lj):
        served.append("latest.json")
    rdir = os.path.join(feed_root, "releases")
    names = sorted({r.split(os.sep)[1] for r in entries if r.startswith("releases" + os.sep) and entries[r] == "dir" and r.count(os.sep) == 1})
    badnames = [n for n in names if not RELEASE.match(n)]
    rep.check(not badnames, "releases/: every directory is named e<events>-<10 hex>%s" % ("" if not badnames else " (not: %s)" % badnames[:3]))
    stray = sorted(r for r, k in entries.items() if r.startswith("releases" + os.sep) and r.count(os.sep) == 1 and k == "file")
    rep.check(not stray, "releases/: no loose file beside the release directories%s" % ("" if not stray else " (%s)" % stray[:3]))
    if ptr and ok:
        rep.check(ptr["release"] in names, "the release latest.json names (%s) exists" % ptr["release"])
    for n in names:
        if not RELEASE.match(n):
            continue
        base = os.path.join(rdir, n)
        try:
            with open(os.path.join(base, "manifest.json"), "rb") as f:
                raw = f.read()
            manifest = json.loads(raw)
            listed = manifest["files"]
            assert isinstance(listed, dict)
        except (OSError, ValueError, KeyError, AssertionError) as e:
            rep.check(False, "release %s: manifest.json is readable and lists its files (%s)" % (n, type(e).__name__))
            continue
        if ptr and n == ptr.get("release"):
            rep.check(sha(raw) == ptr.get("manifest_sha256"), "release %s: its manifest is the one latest.json commits to" % n)
        have = {os.path.relpath(os.path.join(dp, f), base) for dp, _, fs in os.walk(base) for f in fs}
        extra = sorted(have - set(listed) - {"manifest.json"})
        missing = sorted(set(listed) - have)
        rep.check(not extra, "release %s: no file its manifest does not list%s" % (n, "" if not extra else " (%d extra, e.g. %s)" % (len(extra), extra[:3])))
        rep.check(not missing, "release %s: no listed file missing%s" % (n, "" if not missing else " (%s)" % missing[:3]))
        wrong = []
        for name, ent in listed.items():
            p = os.path.join(base, name)
            if os.path.isfile(p):
                with open(p, "rb") as f:
                    body = f.read()
                if len(body) != ent.get("bytes") or sha(body) != ent.get("sha256"):
                    wrong.append(name)
        rep.check(not wrong, "release %s: every listed file has the size and SHA-256 the manifest states (%d)%s" % (n, len(listed), "" if not wrong else "; WRONG: %s" % wrong[:3]))
        served += [os.path.join("releases", n, r) for r in sorted(have)]
    scan_secrets(feed_root, sorted(set(served)), rep, "feed root")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    s = sub.add_parser("site"); s.add_argument("--site-root", required=True); s.add_argument("--reference", required=True)
    f = sub.add_parser("feed"); f.add_argument("--feed-root", required=True); f.add_argument("--store"); f.add_argument("--position", type=float); f.add_argument("--tolerance", type=float, default=0.0); f.add_argument("--allow-unverified-prior-seasons", action="store_true")
    a = ap.parse_args(argv)
    rep = Report()
    if a.mode == "site":
        check_site(os.path.realpath(a.site_root), os.path.realpath(a.reference), rep)
    else:
        check_feed(os.path.realpath(a.feed_root), rep, os.path.realpath(a.store) if a.store else None, a.position, a.tolerance, a.allow_unverified_prior_seasons)
    print("\n".join(rep.lines))
    print("RESULT: %s (%d failed)" % ("PASSED" if not rep.failed else "FAILED", rep.failed))
    return 0 if not rep.failed else 1


if __name__ == "__main__":
    sys.exit(main())

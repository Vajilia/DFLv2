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
        (--position S, else the store clock, else 0) plus the monitor's tolerance does not allow. Temporary `.tmp-` names fail (the publisher is, or was, in flight). Missing files are
        allowed (the broadcast is progressive); extra, unknown or early files are not.
  Both modes also scan every served file for credential-looking text (private-key blocks, key=value secrets, token prefixes, the rehearsal canary marker) and fail on any.

Exit status 0 only if nothing FAILED. Every check prints PASS or FAIL; a check that could not be made is a FAIL, never a quiet skip."""
import argparse
import hashlib
import json
import os
import re
import stat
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


def check_broadcast_tree(feed_root, store, position, rep):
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
    allowed, _ = oracle.expected(position + RC.TOL_S)
    listing = SC.list_public(feed_root)
    tmp = sorted(f for f in listing if RC.under_tmp(f))
    rep.check(not tmp, "broadcast tree: no temporary file (a publisher is not mid-write)%s" % ("" if not tmp else " (%d, e.g. %s)" % (len(tmp), tmp[:3])))
    names = {f for f in listing if not RC.under_tmp(f) and f not in PUBLISHER_DOTFILES}
    unknown = sorted(f for f in names if f not in everything)                 # `Expected` supports membership and `listing - expected`, not set intersection
    early = sorted(f for f in names if f in everything and f not in allowed)
    rep.check(not unknown, "broadcast tree: every file is a name the plan has%s" % ("" if not unknown else " (%d the plan does not have, e.g. %s)" % (len(unknown), unknown[:3])))
    rep.check(not early, "broadcast tree: nothing released before its time at position %.1f s%s" % (position, "" if not early else " (%d early, e.g. %s)" % (len(early), early[:3])))
    rep.check(True, "broadcast tree: %d files listed, %d allowed at this position, %d in the whole plan" % (len(names), len(allowed), len(everything)))
    return sorted(names)


def check_feed(feed_root, rep, store=None, position=None):
    if not rep.check(os.path.isdir(feed_root), "feed root is a directory"):
        return
    entries = walk(feed_root, rep, "feed root")
    tops = sorted({r.split(os.sep)[0] for r in entries})
    allowed_top = {"latest.json", "releases", *PUBLISHER_DOTFILES}
    broadcast = [t for t in tops if t not in allowed_top and not t.startswith(".")]
    served = []
    if broadcast and store:
        served = check_broadcast_tree(feed_root, store, position, rep)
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
    f = sub.add_parser("feed"); f.add_argument("--feed-root", required=True); f.add_argument("--store"); f.add_argument("--position", type=float)
    a = ap.parse_args(argv)
    rep = Report()
    if a.mode == "site":
        check_site(os.path.realpath(a.site_root), os.path.realpath(a.reference), rep)
    else:
        check_feed(os.path.realpath(a.feed_root), rep, os.path.realpath(a.store) if a.store else None, a.position)
    print("\n".join(rep.lines))
    print("RESULT: %s (%d failed)" % ("PASSED" if not rep.failed else "FAILED", rep.failed))
    return 0 if not rep.failed else 1


if __name__ == "__main__":
    sys.exit(main())

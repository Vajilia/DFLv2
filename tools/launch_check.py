#!/usr/bin/env python3
"""Launch check: a revision may differ from an independently reviewed immutable base ONLY by the paths, statuses, modes and content digests a reviewed manifest lists.

  launch_check.py verify  --repo R --base BASE40 --revision REV40 --manifest M --manifest-sha256 HEX [--checkout] [--forbid PREFIX ...]
  launch_check.py propose --repo R --base BASE40 --revision REV40 --out M

The expectations come from the REVIEWER, never from the checkout under test:
  * BASE and REVISION are full 40-hex commit ids given on the command line (a branch name, a tag or an abbreviation is refused: it could move).
  * The manifest is a file OUTSIDE the repository (a manifest inside R is refused) and its SHA-256 is given on the command line by whoever reviewed it: a changed or
    swapped manifest fails before anything else is read.
  * The delta is read from git objects (`git diff-tree -r --raw --no-renames BASE REVISION`) and each new file's SHA-256 is computed from `git cat-file blob`, not from the
    working tree. Run this tool from a checkout you trust (a different one from the revision under test) with --repo pointing at the revision's repository.
  * Every git command's return code is asserted: a missing repository, an unknown commit or any git failure is a FAIL, never an empty (and so "clean") diff.
Fails when: a path changed that the manifest does not list; a listed path did not change; a status (A, M, D), mode or SHA-256 differs; a mode other than 100644 or 100755 is
involved (symlinks and submodules are refused); REVISION is not a descendant of BASE; a path sits under a --forbid prefix (default: deploy/supervisor/, the candidate's own unit
files). --checkout also requires HEAD of R to be REVISION and the working tree to be clean (for the isolated checkout the launch is built from).

`propose` writes the manifest for a reviewer to read; it is a draft, never a pass: only `verify` with the digest the reviewer states is evidence. Standard library only, offline."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys

FORMAT = "dfl-launch-delta"
FORBID_DEFAULT = ["deploy/supervisor/"]
MODES = ("100644", "100755")
HEX40 = re.compile(r"^[0-9a-f]{40}$")


class Report:
    def __init__(self):
        self.lines, self.failed = [], 0

    def check(self, ok, text):
        self.lines.append("%s %s" % ("PASS" if ok else "FAIL", text))
        self.failed += 0 if ok else 1
        return ok


def git(repo, *args, raw=False):
    """(returncode, stdout, stderr); never raises for a git failure."""
    try:
        r = subprocess.run(["git", "-C", repo, *args], capture_output=True)
    except OSError as e:
        return 127, b"" if raw else "", str(e)
    return r.returncode, (r.stdout if raw else r.stdout.decode("utf-8", "replace")), r.stderr.decode("utf-8", "replace")


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def read_delta(repo, base, rev, rep):
    """{path: (status, mode, sha256)} for BASE..REVISION from git objects, or None (already reported) when git could not say."""
    rc, out, err = git(repo, "diff-tree", "-r", "--raw", "--no-renames", "-z", base, rev, raw=True)
    if not rep.check(rc == 0, "git diff-tree %s %s ran (exit %d%s)" % (base[:10], rev[:10], rc, "" if rc == 0 else ": " + err.strip()[:120])):
        return None
    parts = out.split(b"\0")
    delta, i, bad = {}, 0, []
    while i + 1 < len(parts) and parts[i]:
        meta, path = parts[i].decode(), parts[i + 1].decode("utf-8", "surrogateescape")
        i += 2
        m = re.match(r"^:(\d{6}) (\d{6}) ([0-9a-f]{40}) ([0-9a-f]{40}) ([A-Z])\d*$", meta)
        if not m:
            bad.append(meta)
            continue
        old_mode, new_mode, _old, new, st = m.groups()
        if st not in "AMD":
            bad.append("%s %s" % (st, path))
            continue
        mode = new_mode if st != "D" else old_mode
        if mode not in MODES or (st == "M" and old_mode not in MODES):
            bad.append("%s %s (mode %s)" % (st, path, mode)); continue
        digest = None
        if st != "D":
            rc2, body, err2 = git(repo, "cat-file", "blob", new, raw=True)
            if rc2 != 0:
                bad.append("%s unreadable (%s)" % (path, err2.strip()[:80])); continue
            digest = sha256(body)
        delta[path] = (st, mode, digest)
    rep.check(not bad, "every changed path is an added, modified or deleted regular file%s" % ("" if not bad else " (REFUSED: %s)" % bad[:3]))
    return delta if not bad else None


def commits_ok(repo, base, rev, rep):
    ok = True
    for name, c in (("base", base), ("revision", rev)):
        ok &= rep.check(bool(HEX40.match(c)), "%s is a full 40-hex commit id (a branch, tag or abbreviation could move)" % name)
    if not ok:
        return False
    for name, c in (("base", base), ("revision", rev)):
        rc, out, err = git(repo, "cat-file", "-t", c)
        ok &= rep.check(rc == 0 and out.strip() == "commit", "%s %s… is a commit in the repository%s" % (name, c[:10], "" if rc == 0 else " (git exit %d: %s)" % (rc, err.strip()[:80])))
    if not ok:
        return False
    rc, _o, _e = git(repo, "merge-base", "--is-ancestor", base, rev)
    return rep.check(rc == 0, "the revision descends from the base (git exit %d)" % rc)


def load_manifest(path, want_sha, repo, base, rev, rep):
    real, root = os.path.realpath(path), os.path.realpath(repo)
    rc, top, _e = git(repo, "rev-parse", "--show-toplevel")
    if rc == 0 and top.strip():
        root = os.path.realpath(top.strip())
    rep.check(not (real == root or real.startswith(root + os.sep)), "the manifest is outside the repository under test (a manifest the checkout carries could be changed with it)")
    if real == root or real.startswith(root + os.sep):
        return None
    try:
        with open(real, "rb") as f:
            raw = f.read()
    except OSError as e:
        rep.check(False, "the manifest could be read (%s)" % type(e).__name__)
        return None
    if not rep.check(bool(re.match(r"^[0-9a-f]{64}$", want_sha or "")) and sha256(raw) == want_sha, "the manifest's SHA-256 is the one the reviewer stated"):
        return None
    try:
        doc = json.loads(raw)
        assert doc["format"] == FORMAT and doc["format_version"] == 1
        entries = {}
        for e in doc["entries"]:
            assert e["path"] not in entries and e["status"] in ("A", "M", "D") and e["mode"] in MODES
            assert (e["status"] == "D") == (e.get("sha256") is None)
            entries[e["path"]] = (e["status"], e["mode"], e.get("sha256"))
    except (ValueError, KeyError, TypeError, AssertionError) as e:
        rep.check(False, "the manifest has the dfl-launch-delta shape (%s)" % type(e).__name__)
        return None
    rep.check(doc.get("base") == base and doc.get("revision") == rev, "the manifest names exactly this base and this revision")
    if doc.get("base") != base or doc.get("revision") != rev:
        return None
    return entries


def verify(a):
    rep = Report()
    if not commits_ok(a.repo, a.base, a.revision, rep):
        return rep
    entries = load_manifest(a.manifest, a.manifest_sha256, a.repo, a.base, a.revision, rep)
    if entries is None:
        return rep
    delta = read_delta(a.repo, a.base, a.revision, rep)
    if delta is None:
        return rep
    unlisted = sorted(p for p in delta if p not in entries)
    phantom = sorted(p for p in entries if p not in delta)
    differ = sorted(p for p in delta if p in entries and delta[p] != entries[p])
    rep.check(not unlisted, "no changed path the manifest does not list%s" % ("" if not unlisted else " (%d, e.g. %s)" % (len(unlisted), unlisted[:3])))
    rep.check(not phantom, "no listed path that did not change%s" % ("" if not phantom else " (%d, e.g. %s)" % (len(phantom), phantom[:3])))
    rep.check(not differ, "every listed path has the status, mode and SHA-256 the manifest states (%d)%s" % (len(delta) - len(unlisted), "" if not differ else "; DIFFERENT: %s" % differ[:3]))
    forbid = a.forbid if a.forbid is not None else FORBID_DEFAULT
    hit = sorted(p for p in delta if any(p.startswith(f) for f in forbid))
    rep.check(not hit, "nothing under %s changed%s" % (forbid, "" if not hit else " (%s)" % hit[:3]))
    if a.checkout:
        rc, head, _e = git(a.repo, "rev-parse", "HEAD")
        rep.check(rc == 0 and head.strip() == a.revision, "the checkout's HEAD is the revision")
        rc, st, err = git(a.repo, "status", "--porcelain", "--untracked-files=all")
        rep.check(rc == 0 and not st.strip(), "the working tree is clean (no change, no untracked file)%s" % ("" if rc == 0 else ": git exit %d" % rc))
    rep.lines.append("INFO %d changed paths against base %s" % (len(delta), a.base[:10]))
    return rep


def propose(a):
    rep = Report()
    if not commits_ok(a.repo, a.base, a.revision, rep):
        return rep, None
    delta = read_delta(a.repo, a.base, a.revision, rep)
    if delta is None:
        return rep, None
    doc = {"format": FORMAT, "format_version": 1, "base": a.base, "revision": a.revision,
           "entries": [{"path": p, "status": s, "mode": m, "sha256": d} for p, (s, m, d) in sorted(delta.items())]}
    return rep, doc


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    v = sub.add_parser("verify")
    p = sub.add_parser("propose")
    for s in (v, p):
        s.add_argument("--repo", required=True); s.add_argument("--base", required=True); s.add_argument("--revision", required=True)
    v.add_argument("--manifest", required=True); v.add_argument("--manifest-sha256", required=True); v.add_argument("--checkout", action="store_true")
    v.add_argument("--forbid", action="append")
    p.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.mode == "verify":
        rep = verify(a)
    else:
        rep, doc = propose(a)
        if doc is not None:
            with open(a.out, "w") as f:
                json.dump(doc, f, indent=1, sort_keys=True); f.write("\n")
            rep.lines.append("INFO draft manifest written (%d entries); sha256 %s. A draft is not evidence: a reviewer states its digest to `verify`." % (len(doc["entries"]), sha256(open(a.out, "rb").read())))
    print("\n".join(rep.lines))
    print("RESULT: %s (%d failed)" % ("PASSED" if not rep.failed else "FAILED", rep.failed))
    return 0 if not rep.failed else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Record the identity of an integration revision before a rehearsal: what is being rehearsed, as hashes, so a later claim "this is what was tested" can be checked.

  release_identity.py --candidate SHA [--harness SHA] [--out FILE]

Writes (and prints) one JSON object: the integration revision (git HEAD and whether the tree is clean), the pinned candidate and harness SHAs as given, whether the engine and data are
byte-identical to the candidate (a git diff of src/dfl and data between the candidate and HEAD), a content hash of each tree that is served or run (src/, site/, data/, tools/, tests/,
docs/contract documents), the Python version, and the format/version constants the public documents declare. Nothing is read from the league and nothing is written but --out.
"""
import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TREES = ("src", "site", "data", "tools", "tests")
CONTRACT_DOCS = ("docs/PUBLIC_FEED_FORMAT.md", "docs/PUBLIC_PLAYBACK_FORMAT.md", "docs/PUBLIC_STATS_FORMAT.md", "docs/PUBLIC_TRANSACTIONS_FORMAT.md", "docs/PUBLIC_AWARDS_FORMAT.md", "docs/PUBLIC_JOURNAL.md",
                 "docs/PUBLIC_STORIES_FORMAT.md", "docs/BROADCAST_FRONTEND_CONTRACT.md")


def git(*args):
    r = subprocess.run(["git", *args], capture_output=True, text=True, cwd=ROOT)
    return r.returncode, r.stdout.strip()


def tree_hash(rel):
    h, n = hashlib.sha256(), 0
    base = os.path.join(ROOT, rel)
    for d, dirs, files in os.walk(base):
        dirs[:] = sorted(x for x in dirs if x not in ("__pycache__", ".git"))
        for f in sorted(files):
            if f.endswith((".pyc", ".pyo")):
                continue
            p = os.path.join(d, f)
            h.update(os.path.relpath(p, base).encode() + b"\0")
            with open(p, "rb") as fh:
                h.update(hashlib.sha256(fh.read()).digest())
            n += 1
    return {"files": n, "sha256": h.hexdigest()}


def file_hash(rel):
    p = os.path.join(ROOT, rel)
    if not os.path.exists(p):
        return None
    with open(p, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def declared_versions():
    """FORMAT / VERSION constants declared by the public document modules (src/dflsite)."""
    out = {}
    d = os.path.join(ROOT, "src", "dflsite")
    for f in sorted(os.listdir(d)):
        if not f.endswith(".py"):
            continue
        txt = open(os.path.join(d, f)).read()
        fm, vm = re.search(r'^FORMAT\s*=\s*"([^"]+)"', txt, re.M), re.search(r"^VERSION\s*=\s*(\d+)", txt, re.M)
        if fm and vm:
            out[f[:-3]] = {"format": fm.group(1), "version": int(vm.group(1))}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--candidate", required=True, help="the pinned candidate SHA (never modified)")
    ap.add_argument("--harness", help="the pinned validation harness SHA")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    _, head = git("rev-parse", "HEAD")
    _, branch = git("rev-parse", "--abbrev-ref", "HEAD")
    _, dirty = git("status", "--porcelain")
    code, _ = git("cat-file", "-e", a.candidate + "^{commit}")
    _, d_engine = git("diff", "--stat", a.candidate, "HEAD", "--", "src/dfl", "data")
    rep = {"integration": {"sha": head, "branch": branch, "tree_clean": dirty == ""},
           "candidate": {"sha": a.candidate, "present_in_repo": code == 0, "ancestor_of_integration": None},
           "harness": {"sha": a.harness},
           "engine_and_data_identical_to_candidate": code == 0 and d_engine == "",
           "trees": {t: tree_hash(t) for t in TREES if os.path.isdir(os.path.join(ROOT, t))},
           "contract_documents": {d: file_hash(d) for d in CONTRACT_DOCS},
           "declared_public_formats": declared_versions(),
           "python": platform.python_version()}
    rep["candidate"]["ancestor_of_integration"] = git("merge-base", "--is-ancestor", a.candidate, "HEAD")[0] == 0
    txt = json.dumps(rep, indent=1, sort_keys=True)
    print(txt)
    if a.out:
        with open(a.out, "w") as f:
            f.write(txt + "\n")
    return 0 if rep["engine_and_data_identical_to_candidate"] else 1                 # a dirty tree is reported, not hidden: a rehearsal must record tree_clean = true


if __name__ == "__main__":
    sys.exit(main())

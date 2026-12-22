#!/usr/bin/env python3
"""Offline pre-serve verification of a BUILT broadcast store (docs/PRESTAGE_VERIFY_2026-12-22.md). Read-only on the store; standard library plus the repository's own src/ (no numpy).

  prestage_check.py capture --root R --repo REPO --out MANIFEST.json [--public P]
        On the BUILD side, once the build is verified and before anything is staged or served. Refuses unless the store passes the existing
        store checks (tools/rehearsal_check.py preflight) and the story/transaction/game/honors dependency check below, and the store has never been broadcast.
        Writes MANIFEST.json (commit, plan and builds hashes, per-area digests, the named mutable exceptions) and MANIFEST.files.gz (one line per file: path, size, sha256).
        The manifest must live OUTSIDE the root.
  prestage_check.py verify  --root R --manifest MANIFEST.json --repo REPO [--phase prestart|running] [--public P]
        On the SERVING side, before the daemon starts (and again after any copy or move). Checks: the repository is at the manifest's exact commit with no tracked change;
        plan.json and builds.json are the manifest's bytes; every store file is exactly the manifest's (nothing missing, altered or extra, no symlink, no `.tmp-` debris);
        the builder-side state (identity/, journal/) is either absent or exactly the manifest's; no runtime file exists yet (prestart); the store checks and the dependency check pass again.
  prestage_check.py deps    --root R [--control]
        Only the dependency check. --control also withholds, in memory, each kind of prerequisite in turn (transactions, games, honors) and requires the check to FAIL for it,
        so a check that cannot fail is noticed (a kind with nothing depending on it in this store is reported SKIP, not PASS).

NAMED MUTABLE EXCEPTIONS (everything else under the store is immutable and hashed):
  runtime files the daemon, the monitor and the owner page make: clock.json, clock_log.jsonl, PAUSE, daemon.lock, guard_binding.json, guard_binding_history.jsonl, owner_control/.
      prestart: none may exist.  running: ignored.
  CANARY.txt: the private canary some rehearsals stage; allowed, never hashed, never part of the identity.
  identity/ and journal/: the builder's own state. Hashed at capture; on the serving side absent or identical.
A scheduled reveal is NOT proof of publication: the dependency check never asks whether the daemon has published anything, only whether every prerequisite a story waits for
EXISTS in the store and COVERS the story's journal step, as committed in builds.json.
Exit status 0 only if nothing FAILED."""
import argparse
import gzip
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from dflsite import broadcast as B  # noqa: E402
from dflsite import journal as J  # noqa: E402
from dflsite import season as S  # noqa: E402
from dflsite import stories as ST  # noqa: E402
from dflnews import release as R  # noqa: E402

FORMAT = "dfl-prestage-manifest"
VERSION = 1
RUNTIME_FILES = ("clock.json", "clock_log.jsonl", S.PAUSE, "daemon.lock", "guard_binding.json", "guard_binding_history.jsonl")
RUNTIME_DIRS = ("owner_control",)
STAGED_OPTIONAL = ("CANARY.txt",)
BUILDER_STATE = ("identity", "journal")
MUTABLE_EXCEPTIONS = {"runtime_files": list(RUNTIME_FILES), "runtime_dirs": list(RUNTIME_DIRS), "staged_optional": list(STAGED_OPTIONAL), "builder_state": list(BUILDER_STATE)}
SIDECAR = ".files.gz"
CHUNK = 1 << 20


class Report:
    def __init__(self):
        self.rows = []

    def check(self, ok, what):
        self.rows.append(("PASS" if ok else "FAIL", what))
        return bool(ok)

    def note(self, tag, what):
        self.rows.append((tag, what))

    @property
    def failed(self):
        return any(t == "FAIL" for t, _ in self.rows)

    def print(self, out=None):
        out = out or sys.stdout
        for t, w in self.rows:
            print("%s  %s" % (t, w), file=out)


# ---------------------------------------------------------------------------------------------------------------------------------- hashing the store
def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(CHUNK)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def classify(rel):
    """-> "runtime" | "staged" | "builder" | "immutable" for a store-relative posix path."""
    top = rel.split("/", 1)[0]
    if rel in RUNTIME_FILES or top in RUNTIME_DIRS:
        return "runtime"
    if rel in STAGED_OPTIONAL:
        return "staged"
    if top in BUILDER_STATE:
        return "builder"
    return "immutable"


def scan(store):
    """Walk the store without following links. -> {"immutable": [line], "builder": [line], "runtime": [rel], "staged": [rel], "bad": [(rel, why)]}; a line is 'path<TAB>size<TAB>sha256'."""
    out = {"immutable": [], "builder": [], "runtime": [], "staged": [], "bad": []}
    stack = [""]
    while stack:
        rel_dir = stack.pop()
        d = os.path.join(store, rel_dir) if rel_dir else store
        try:
            entries = sorted(os.scandir(d), key=lambda e: e.name)
        except OSError as e:
            out["bad"].append((rel_dir or ".", "unreadable folder (%s)" % e.strerror))
            continue
        for e in entries:
            rel = (rel_dir + "/" + e.name) if rel_dir else e.name
            if e.is_symlink():
                out["bad"].append((rel, "symbolic link"))
            elif e.is_dir(follow_symlinks=False):
                stack.append(rel)
            elif e.is_file(follow_symlinks=False):
                kind = classify(rel)
                if ".tmp-" in e.name:
                    out["bad"].append((rel, "temporary file left behind"))
                    continue
                if kind in ("runtime", "staged"):
                    out[kind].append(rel)
                    continue
                st = e.stat(follow_symlinks=False)
                out[kind].append("%s\t%d\t%s" % (rel, st.st_size, sha256_file(e.path)))
            else:
                out["bad"].append((rel, "not a regular file"))
    return out


def digest_lines(lines):
    return hashlib.sha256("\n".join(sorted(lines)).encode("utf-8")).hexdigest()


def area_digests(lines):
    by = {}
    for ln in lines:
        rel, size, _sha = ln.split("\t")
        by.setdefault(rel.split("/", 1)[0] if "/" in rel else "(root)", []).append(ln)
    return {a: {"files": len(v), "bytes": sum(int(x.split("\t")[1]) for x in v), "sha256": digest_lines(v)} for a, v in sorted(by.items())}


def write_sidecar(path, lines):
    with gzip.GzipFile(path, "wb", mtime=0) as f:
        f.write(("\n".join(sorted(lines)) + "\n").encode("utf-8"))


def read_sidecar(path):
    with gzip.open(path, "rb") as f:
        return {ln.split("\t")[0]: ln for ln in f.read().decode("utf-8").split("\n") if ln}


# ---------------------------------------------------------------------------------------------------------------------------------- the repository
def git(repo, *args):
    p = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)
    if p.returncode != 0:
        raise SystemExit("git %s failed: %s" % (" ".join(args), (p.stderr or p.stdout).strip()[-300:]))
    return p.stdout.strip()


def repo_state(repo):
    """-> (full commit sha, number of tracked files changed or staged). Untracked files are not counted: they cannot change what a commit says."""
    sha = git(repo, "rev-parse", "HEAD")
    dirty = [ln for ln in git(repo, "status", "--porcelain", "--untracked-files=no").splitlines() if ln.strip()]
    return sha, len(dirty)


# ---------------------------------------------------------------------------------------------------------------------------------- the dependency check
def bdirs(store):
    """The folders holding a plan and builds: the store root (season 1) and store/seasons/sNNN/."""
    out = [store] if os.path.exists(os.path.join(store, S.PLAN)) else []
    d = os.path.join(store, S.SEASONS)
    if os.path.isdir(d):
        for name in sorted(os.listdir(d)):
            if len(name) == 4 and name[0] == "s" and name[1:].isdigit() and os.path.exists(os.path.join(d, name, S.PLAN)):
                out.append(os.path.join(d, name))
    return out


def scheduled_games(plan, builds):
    """The ids of the games that sit in a broadcast window (the same view the daemon uses)."""
    view = S.materialize(plan, builds)
    gids = set()
    for w in view.windows:
        for g in w["games"]:
            gids.add(g["gid"] if isinstance(g, dict) else g)
    return gids


def tx_release_problems(store, name, horizon, count):
    """A committed transactions release is a folder whose name ends in the digest of its own files, whose index names the committed horizon and whose item counts add up."""
    rdir = os.path.join(store, "transactions", "releases", name)
    if not os.path.isdir(rdir):
        return ["release folder is missing"]
    files = {}
    for dirpath, _dirs, names in os.walk(rdir):
        for n in names:
            full = os.path.join(dirpath, n)
            with open(full, "rb") as f:
                files[os.path.relpath(full, rdir).replace(os.sep, "/")] = f.read()
    bad = []
    digest = hashlib.sha256(b"".join(k.encode() + files[k] for k in sorted(files))).hexdigest()[:10]
    if not name.endswith("-" + digest):
        bad.append("its files do not match the digest in its name")
    try:
        idx = json.loads(files["transactions/index.json"])
    except (KeyError, ValueError):
        return bad + ["index.json is missing or unreadable"]
    if idx.get("horizon") != horizon:
        bad.append("its index covers a different horizon than builds.json records")
    if sum(int(v) for v in (idx.get("counts") or {}).values()) != int(count):
        bad.append("its index counts do not add up to the committed transaction count")
    return bad


def check_dependencies(store, withhold=None, fs_exists=os.path.exists, scheduled=None):
    """Every prerequisite a story waits for (src/dflsite/season.py _reveal_stories), checked against the COMMITTED store, not against a reveal schedule.
    -> [finding dict {"kind", "ref", "why"}]; empty means every story's prerequisites exist and cover it. `withhold` ("transactions" | "games" | "honors") removes that kind in memory (the control)."""
    finds = []

    def find(kind, ref, why):
        finds.append({"kind": kind, "ref": ref, "why": why})

    for bd in bdirs(store):
        label = "" if bd == store else os.path.basename(bd) + ": "
        plan, builds = B.get(os.path.join(bd, S.PLAN)), B.get(os.path.join(bd, S.BUILDS))
        events = {int(k): v for k, v in builds["events"].items()}
        games = builds["games"]
        sched = scheduled if scheduled is not None else scheduled_games(plan, builds)
        if withhold == "games":
            sched = set()
        step_of, stories = {}, []
        for seq in sorted(events):
            rec = events[seq]
            st = rec.get("stories") or {}
            step_of.update(st.get("game_steps") or {})
            stories += [(seq, e) for e in st.get("new") or []]
        # games: every game with a recorded journal step is built and sits in a window; every built game has a step
        blocked_from = None
        for gid, step in sorted(step_of.items(), key=lambda kv: (kv[1], kv[0])):
            J.check_step(step)
            if gid not in games:
                find("games", label + gid, "a story step is recorded for a game builds.json does not hold")
                blocked_from = min(blocked_from, step) if blocked_from else step
            elif gid not in sched:
                find("games", label + gid, "built but in no broadcast window, so no story after its step can ever be shown")
                blocked_from = min(blocked_from, step) if blocked_from else step
        if stories:
            for gid in sorted(set(games) - set(step_of)):
                find("games", label + gid, "a built game with no journal step recorded: stories cannot be ordered against it")
        # transactions: every committed release is complete and consistent
        tx = {}
        for seq in sorted(events):
            t = events[seq].get("transactions")
            if t:
                tx[seq] = t
        if withhold != "transactions":
            for name in sorted({t["release"] for t in tx.values()}):
                t = next(x for x in tx.values() if x["release"] == name)
                for why in tx_release_problems(store, name, t["horizon"], t["transactions"]):
                    find("transactions", label + name, why)
        covers = sorted(((h["horizon"], seq) for seq, h in tx.items()), key=lambda x: (x[0], x[1])) if withhold != "transactions" else []
        # stories
        for seq, e in stories:
            ref = label + e["id"]
            step = e["step"]
            J.check_step(step)
            if seq not in events:
                find("story", ref, "the event that made it (%d) is not built" % seq)
                continue
            closed_below = (events[seq].get("journal") or {}).get("closed_below")
            if closed_below and step >= closed_below:
                find("story", ref, "its step is at or above its own event's closure (%s)" % closed_below)
            path = os.path.join(store, "stories", "items", e["id"] + ".json")
            if not fs_exists(path):
                find("story", ref, "its story file is missing")
            else:
                try:
                    with open(path, "rb") as f:
                        raw = f.read()
                    doc = json.loads(raw)
                    ST.check_public(doc)
                    if doc["id"] != e["id"] or int(doc["season"]) != int(e["season"]) or int(doc["week"]) != int(e["week"]):
                        find("story", ref, "its file names another id, season or week than builds.json")
                    elif raw != ST.canonical(doc):
                        find("story", ref, "its file is not in canonical form")
                except (ValueError, ST.StoryError, KeyError) as ex:
                    find("story", ref, "its file does not parse as a public story (%s)" % str(ex)[:80])
            if blocked_from and step >= blocked_from:
                find("games", ref, "a game at or before its step (%s) can never be shown" % blocked_from)
            cover = next((c for c in covers if c[0] >= step), None)
            if cover is None:
                find("transactions", ref, "no committed transactions release covers its step %s" % step)
            elif cover[1] > seq:
                find("transactions", ref, "first covered by the release of event %d, later than its own event %d (late coverage)" % (cover[1], seq))
            season = int(e["season"])
            for part in S._honors_needs(season, step):
                rel = None if withhold == "honors" else (builds.get("honors") or {}).get(part)
                if not rel:
                    find("honors", ref, "needs the %s honors part of season %d, which is not built" % (part, season))
                elif not fs_exists(os.path.join(store, "honors", rel)):
                    find("honors", ref, "needs the %s honors part of season %d: its file is missing" % (part, season))
    return finds


def kinds_needed(store):
    """Which prerequisite kinds anything in this store depends on, for the control: {"transactions", "games", "honors"} intersected with what stories use."""
    need = set()
    for bd in bdirs(store):
        builds = B.get(os.path.join(bd, S.BUILDS))
        for rec in builds["events"].values():
            for e in (rec.get("stories") or {}).get("new") or []:
                need.add("transactions")
                if S._honors_needs(int(e["season"]), e["step"]):
                    need.add("honors")
        if any(((rec.get("stories") or {}).get("game_steps")) for rec in builds["events"].values()):
            need.add("games")
    return need


def run_deps(store, report, control=False, scheduled=None):
    try:
        finds = check_dependencies(store, scheduled=scheduled)
    except (OSError, ValueError, KeyError, S.SeasonError) as e:
        report.check(False, "story dependencies could be checked (%s: %s)" % (type(e).__name__, str(e)[:120]))
        return
    n_stories = sum(len((rec.get("stories") or {}).get("new") or []) for bd in bdirs(store) for rec in B.get(os.path.join(bd, S.BUILDS))["events"].values())
    report.check(not finds, "every story's prerequisites exist and cover it: %d stories checked against closed transactions, game windows and honors parts (%d problems%s)"
                 % (n_stories, len(finds), "; first: %s %s %s" % (finds[0]["kind"], finds[0]["ref"], finds[0]["why"]) if finds else ""))
    if control:
        need = kinds_needed(store)
        for kind in ("transactions", "games", "honors"):
            if kind not in need:
                report.note("SKIP", "control %s: nothing in this store depends on it, so the check cannot be shown to fail for it" % kind)
                continue
            got = [f for f in check_dependencies(store, withhold=kind, scheduled=scheduled) if f["kind"] == kind]
            report.check(bool(got), "control: with every %s prerequisite withheld, the check FAILS (%d problems found)" % (kind, len(got)))


# ---------------------------------------------------------------------------------------------------------------------------------- the existing store checks
def run_store_checks(root, public, report, min_free_gb=0.0):
    """tools/rehearsal_check.py preflight: the private store is complete and consistent with the plan. `public` need not exist."""
    import rehearsal_check as RC
    tmp = None
    if public is None:
        tmp = tempfile.mkdtemp(prefix="dfl-prestage-")
        public = os.path.join(tmp, "public")
    try:
        for ok, what in RC.preflight(root, public, min_free_gb=min_free_gb):
            report.check(ok, "store check: " + what)
    finally:
        if tmp:
            os.rmdir(tmp)


# ---------------------------------------------------------------------------------------------------------------------------------- capture
def realpath_outside(path, root):
    p, r = os.path.realpath(path), os.path.realpath(root)
    return p != r and not p.startswith(r + os.sep)


def cmd_capture(a):
    report = Report()
    root = os.path.realpath(a.root)
    store = os.path.join(root, "store")
    if not os.path.isdir(store):
        raise SystemExit("no store under %s" % root)
    if not realpath_outside(a.out, root):
        raise SystemExit("the manifest must be written outside the root (it would otherwise be part of what it describes)")
    sha, dirty = repo_state(a.repo)
    report.check(dirty == 0, "the repository has no tracked change (%d)" % dirty)
    run_store_checks(root, a.public, report)
    run_deps(store, report)
    sc = scan(store)
    report.check(not sc["bad"], "no symbolic link, special file or temporary debris in the store (%d: %s)" % (len(sc["bad"]), sc["bad"][:3]))
    report.check(not sc["runtime"], "no runtime file exists: this store has never been broadcast (%s)" % (sc["runtime"][:3] or "none"))
    if report.failed:
        report.print()
        print("refusing to capture: the store is not verified", file=sys.stderr)
        return 1
    plan_sha, builds_sha = sha256_file(os.path.join(store, S.PLAN)), sha256_file(os.path.join(store, S.BUILDS))
    plan, builds = B.get(os.path.join(store, S.PLAN)), B.get(os.path.join(store, S.BUILDS))
    side = a.out + SIDECAR
    write_sidecar(side, sc["immutable"])
    man = {"format": FORMAT, "format_version": VERSION, "commit": sha, "plan_sha256": plan_sha, "builds_sha256": builds_sha, "plan_events": len(plan.get("events", [])),
           "built_events": len(builds["events"]), "built_games": len(builds["games"]), "store_sha256": digest_lines(sc["immutable"]), "files": len(sc["immutable"]),
           "bytes": sum(int(x.split("\t")[1]) for x in sc["immutable"]), "areas": area_digests(sc["immutable"]),
           "builder_state": {"present": bool(sc["builder"]), "files": len(sc["builder"]), "sha256": digest_lines(sc["builder"]) if sc["builder"] else None},
           "staged_optional_present": sorted(sc["staged"]), "mutable_exceptions": MUTABLE_EXCEPTIONS,
           "sidecar": {"name": os.path.basename(side), "sha256": sha256_file(side)}, "captured_unix": int(time.time())}
    tmp = a.out + ".tmp-%d" % os.getpid()
    with open(tmp, "w") as f:
        json.dump(man, f, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(tmp, a.out)
    report.print()
    print("captured %s: commit %s, %d files, %.2f GB, store digest %s" % (a.out, sha, man["files"], man["bytes"] / 1e9, man["store_sha256"][:16]))
    return 0


# ---------------------------------------------------------------------------------------------------------------------------------- verify
def diff_against_sidecar(sc_lines, side):
    want = read_sidecar(side)
    have = {ln.split("\t")[0]: ln for ln in sc_lines}
    missing = sorted(set(want) - set(have))
    extra = sorted(set(have) - set(want))
    altered = sorted(p for p in set(want) & set(have) if want[p] != have[p])
    return missing, altered, extra


def cmd_verify(a):
    report = Report()
    root = os.path.realpath(a.root)
    store = os.path.join(root, "store")
    try:
        with open(a.manifest) as f:
            man = json.load(f)
    except (OSError, ValueError) as e:
        report.check(False, "the manifest is readable (%s)" % e)
        report.print()
        return 1
    report.check(man.get("format") == FORMAT and man.get("format_version") == VERSION, "the manifest has the expected format")
    side = a.manifest + SIDECAR
    side_ok = os.path.isfile(side) and sha256_file(side) == (man.get("sidecar") or {}).get("sha256")
    report.check(side_ok, "the manifest's file list is present and is the one the manifest names")
    report.check(os.path.isdir(store), "the store folder exists")
    if report.failed:
        report.print()
        return 1
    sha, dirty = repo_state(a.repo)
    report.check(sha == man["commit"], "the repository is at the manifest's commit (%s)" % sha[:12])
    report.check(dirty == 0, "the repository has no tracked change (%d)" % dirty)
    for name, key in ((S.PLAN, "plan_sha256"), (S.BUILDS, "builds_sha256")):
        p = os.path.join(store, name)
        report.check(os.path.isfile(p) and sha256_file(p) == man[key], "%s is the manifest's bytes (wrong plan or swapped store otherwise)" % name)
    sc = scan(store)
    report.check(not sc["bad"], "no symbolic link, special file or temporary debris in the store (%d: %s)" % (len(sc["bad"]), sc["bad"][:3]))
    same = digest_lines(sc["immutable"]) == man["store_sha256"]
    if same:
        report.check(True, "all %d store files are exactly the manifest's: nothing missing, altered or extra" % man["files"])
    else:
        missing, altered, extra = diff_against_sidecar(sc["immutable"], side)
        report.check(False, "the store differs from the manifest: %d missing %s, %d altered %s, %d unexpected %s" % (len(missing), missing[:3], len(altered), altered[:3], len(extra), extra[:3]))
    bs = man["builder_state"]
    if sc["builder"]:
        ok = bs["present"] and digest_lines(sc["builder"]) == bs["sha256"]
        report.check(ok, "the builder's own state (identity/, journal/) is exactly the manifest's" if ok else "the builder's own state differs from the manifest or was not there when captured")
    else:
        report.check(True, "the builder's own state (identity/, journal/) is absent: allowed on the serving side")
    if a.phase == "prestart":
        report.check(not sc["runtime"], "no runtime file exists before startup (%s)" % (sc["runtime"][:4] or "none"))
    else:
        report.note("INFO", "runtime files ignored in phase running: %s" % (sc["runtime"][:6] or "none"))
    unexpected_staged = [s for s in sc["staged"] if s not in STAGED_OPTIONAL]
    report.check(not unexpected_staged, "only the named optional staged files exist (%s)" % (sc["staged"] or "none"))
    run_store_checks(root, a.public, report, a.min_free_gb)
    run_deps(store, report)
    report.note("INFO", "named mutable exceptions: %s" % json.dumps(MUTABLE_EXCEPTIONS, sort_keys=True))
    report.print()
    if report.failed:
        print("NOT VERIFIED: do not start the daemon", file=sys.stderr)
        return 1
    print("VERIFIED: the store, the plan and the code are the ones captured")
    return 0


def cmd_deps(a):
    report = Report()
    run_deps(os.path.join(os.path.realpath(a.root), "store"), report, control=a.control)
    report.print()
    return 1 if report.failed else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("capture")
    c.add_argument("--root", required=True)
    c.add_argument("--repo", required=True)
    c.add_argument("--out", required=True)
    c.add_argument("--public")
    v = sub.add_parser("verify")
    v.add_argument("--root", required=True)
    v.add_argument("--manifest", required=True)
    v.add_argument("--repo", required=True)
    v.add_argument("--phase", choices=("prestart", "running"), default="prestart")
    v.add_argument("--public")
    v.add_argument("--min-free-gb", type=float, default=0.0)
    d = sub.add_parser("deps")
    d.add_argument("--root", required=True)
    d.add_argument("--control", action="store_true")
    a = ap.parse_args(argv)
    return {"capture": cmd_capture, "verify": cmd_verify, "deps": cmd_deps}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())

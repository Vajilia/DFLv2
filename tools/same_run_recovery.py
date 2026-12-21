#!/usr/bin/env python3
"""SAME-RUN RECOVERY REHEARSAL (local, disposable, no network beyond loopback). Private tooling: nothing here is deployed, scheduled or run against a league of the owner's.

Proves that the RUNNING installation of a disposable season (not another league) can be recovered from what is kept off the host, and nothing else:
  retained off-host   the package (digest), the league backup and the package's store manifest (tools/cut_assemble.py baseline)
  taken from the host the operator's pause, a cut of the mutable state (tools/host_cut.py), served by the read-only export route and pulled by the off-host job
Order of the run: install from the package (installed tools only) -> baseline manifest -> start paused -> resume -> cross a real release -> owner note 1 -> pause (freeze starts) ->
cut -> export and pull -> resume (freeze ends) -> cross the next real release -> owner note 2 -> the host is LOST (killed, then its whole folder removed; what it held is first
recorded as a reference) -> refusals on copies of the cut (mixed run, missing state, altered parts, running host, interrupted pull) -> assemble the set from the retained baseline and the pulled cut
(normal pre-flight, deep verification) -> guarded restore -> a CLEAN installation (the package unpacked again) runs the restored state paused -> reconcile position, public releases, note chain,
guard -> authorized resume -> the next release is published exactly once and is the release the lost host published -> a new note continues the chain.

  same_run_recovery.py --run RUN --package PKG.tar --baseline BASE [--commit SHA]

RUN is a folder made by the operator of this tool with a MANIFEST.txt in it (everything this tool makes lives inside it). Seed and league are the package's, never the viewing league. No result of any
team is read, kept or reported: only identities, positions, release names and digests.
"""
import argparse
import http.client
import io
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tarfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in ("src", "tools"):
    sys.path.insert(0, str(ROOT / p))
import host_cut as HC  # noqa: E402
import export_readonly as ER  # noqa: E402
from local_install_check import Host, Report, jload, http_json, sha256  # noqa: E402

RUN_LABEL = "same-run:1"
RAMROOT = None          # a RAM-backed folder for the hosts and the assembly's work area (disk is tight): set from --ram-dir


def tree_digest(base, skip=()):
    m = {}
    for d, dn, names in os.walk(base):
        for n in names:
            p = os.path.join(d, n)
            rel = os.path.relpath(p, base)
            if rel not in skip:
                m[rel] = [os.path.getsize(p), HC.sha_file(p)]
    return HC.manifest_digest(m), len(m)


def wait_for(fn, timeout, every=2.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        v = fn()
        if v:
            return v
        time.sleep(every)
    return fn()


def public_release(pub):
    try:
        return json.loads((Path(pub) / "latest.json").read_text()).get("release")
    except (OSError, ValueError):
        return None


def release_dirs(pub):
    return sorted(str(p.relative_to(pub)) for p in Path(pub).rglob("*") if p.is_dir() and re.match(r"^e\d{5}-[0-9a-f]+$", p.name))


def status(h, root):
    return jload(h.call("broadcast_run.py", ["status", "--root", root], timeout=90).stdout)


def playback_ids(pub):
    """The game ids (identities only) in the public playback index, in index order."""
    p = Path(pub) / "playback" / "index.json"
    try:
        return [g["gid"] for g in json.loads(p.read_text()).get("games", [])]
    except (OSError, ValueError):
        return []


class PublicationHistory(threading.Thread):
    """Polls a public folder and appends one JSON line whenever the release on air, the playback ids or the release directories change (names and counts only). The harness's own record of what was
    published and when, kept outside every recovery input."""

    def __init__(self, pub, out, label, pos_fn=None, every=1.0):
        super().__init__(daemon=True)
        self.pub, self.out, self.label, self.pos_fn, self.every = Path(pub), Path(out), label, pos_fn, every
        self.stop_ev = threading.Event()
        self.last = None

    def run(self):
        while not self.stop_ev.is_set():
            try:
                cur = {"release": public_release(self.pub), "playback": playback_ids(self.pub), "release_dirs": release_dirs(self.pub)}
                if cur != self.last:
                    rec = {"at": round(time.time(), 2), "label": self.label, **cur}
                    if self.pos_fn:
                        try:
                            rec["position"] = self.pos_fn()
                        except Exception:  # noqa: BLE001
                            pass
                    with open(self.out, "a") as f:
                        f.write(json.dumps(rec, sort_keys=True) + "\n")
                    self.last = cur
            except Exception:  # noqa: BLE001
                pass
            self.stop_ev.wait(self.every)

    def stop(self):
        self.stop_ev.set()


def history_facts(path):
    """-> list of records from a publication history file."""
    return [json.loads(l) for l in Path(path).read_text().splitlines() if l.strip()] if Path(path).exists() else []


def publication_problems(hist):
    """Exactly-once checks on a history: a release becomes the one on air at most once, a playback id appears once and never disappears, a release directory appears once."""
    bad = []
    seen_rel, prev_ids, seen_dirs, prev_dirs = [], [], set(), set()
    for r in hist:
        if r["release"] and (not seen_rel or seen_rel[-1] != r["release"]):
            if r["release"] in seen_rel:
                bad.append("release %s on air twice" % r["release"])
            seen_rel.append(r["release"])
        ids = r["playback"]
        if len(ids) != len(set(ids)):
            bad.append("duplicate playback ids at %s" % r["at"])
        if not set(prev_ids) <= set(ids):
            bad.append("playback ids disappeared at %s" % r["at"])
        prev_ids = ids
        d = set(r["release_dirs"])
        gone_then_back = (seen_dirs - d) & d
        for x in sorted((d - prev_dirs) & seen_dirs):
            bad.append("release directory %s appeared twice" % x)
        seen_dirs |= d
        prev_dirs = d
    return bad


def distinct_releases(rels):
    """Consecutive duplicates removed: the releases in the order they went on air."""
    return [r for i, r in enumerate(rels) if i == 0 or rels[i - 1] != r]


def package_release_sequence(package_tar):
    """The public releases in the order the plan puts them on air, read IN MEMORY from the package's own plan and build record (nothing is extracted to disk): the genesis release, then for each block of
    events the release of the block's LAST event (a block of several events publishes one release). -> list of release names. Names only; nothing else of the build record is read out."""
    with tarfile.open(package_tar) as t:
        m = [x for x in t.getmembers() if x.name.endswith("store.tar.gz")][0]
        inner = io.BytesIO(t.extractfile(m).read())
    with tarfile.open(fileobj=inner, mode="r:gz") as st:
        plan = json.load(st.extractfile("store/plan.json"))
        builds = json.load(st.extractfile("store/builds.json"))
    seq_of = {rec["key"]: int(seq) for seq, rec in builds["events"].items()}
    out = []
    gen = builds.get("genesis")
    if gen and gen.get("release"):
        out.append(gen["release"])
    for it in plan["items"]:
        if it["kind"] == "block" and it["events"]:
            out.append(builds["events"][str(seq_of[it["events"][-1]])]["release"])
    return out


def expected_next_from_sequence(seq, cut_release):
    """-> the release after cut_release in the package's sequence, or None when the cut release is not in it or is the last."""
    if cut_release not in seq or seq.index(cut_release) + 1 >= len(seq):
        return None
    return seq[seq.index(cut_release) + 1]


REL_RE = re.compile(r"^e(\d{5})-[0-9a-f]{10}$")


def release_order_problems(recs, cut_release, expected_next, original=False):
    """Diagnostics (empty list = good) for the order in which releases went on air in a publication history, anchored to the independently recorded cut release and the expected next release.
    The restored history must START at the cut release and go to the expected next release; the original's observed order must contain the cut release followed directly by the expected next one.
    Rejects missing, empty, unknown-named, reordered, regressed, repeated and late histories. Only what the polls saw: a release that went on air and was replaced between two polls is not observed."""
    bad = []
    if not isinstance(cut_release, str) or not REL_RE.match(cut_release):
        return ["the recorded cut release is missing or unknown: %r" % (cut_release,)]
    if not isinstance(expected_next, str) or not REL_RE.match(expected_next):
        return ["the expected next release is missing or unknown: %r" % (expected_next,)]
    rels = []
    for r in (recs or []):
        v = r.get("release") if isinstance(r, dict) else None
        if v:
            rels.append(v)
    if not rels:
        return ["the history observed no release at all"]
    seq = distinct_releases(rels)
    unknown = [x for x in seq if not isinstance(x, str) or not REL_RE.match(x)]
    if unknown:
        bad.append("unknown release names observed: %s" % unknown[:3])
        return bad
    nums = [int(REL_RE.match(x).group(1)) for x in seq]
    for i in range(1, len(seq)):
        if nums[i] <= nums[i - 1]:
            bad.append("release order regressed or repeated: %s then %s" % (seq[i - 1], seq[i]))
    if cut_release not in seq:
        bad.append("the cut release %s was never observed (first observed %s)" % (cut_release, seq[0]))
        return bad
    i = seq.index(cut_release)
    if not original and i != 0:
        bad.append("the history does not start at the cut release: starts at %s" % seq[0])
    if i + 1 >= len(seq):
        bad.append("the expected next release %s was never observed after the cut release" % expected_next)
    elif seq[i + 1] != expected_next:
        bad.append("the release after the cut is %s, expected %s" % (seq[i + 1], expected_next))
    return bad


def new_ids_in_order(hist):
    out = []
    for r in hist:
        for g in r["playback"]:
            if g not in out:
                out.append(g)
    return out


def plan_facts(store, cut_position):
    """From the installed plan: event times, window starts, and whether the chosen cut position has released playback behind it and unreleased games and an event ahead of it. Playback entries become public only
    with the event release that ends a block of games (season.py), so 'playback ahead' means the games of the windows between the last event release before the cut and the next one. Positions and counts only."""
    plan = json.loads((Path(store) / "plan.json").read_text())
    ev, win = [], []
    for it in plan["items"]:
        if it["kind"] == "block":
            ev += [it["start_s"] + it["events_at"]] * len(it["events"])
        else:
            win.append(it["start_s"])
    nxt = [t for t in ev if t > cut_position]
    prv = [t for t in ev if t <= cut_position]
    nxt_t = min(nxt) if nxt else None
    prv_t = max(prv) if prv else 0
    first_game = min(win) if win else None
    return {"events": len(ev), "windows": len(win), "windows_before_cut": sum(1 for t in win if t < cut_position),
            "windows_after_cut_before_next_event": sum(1 for t in win if cut_position < t < (nxt_t if nxt_t is not None else 1e18)),
            "last_event_release_before_cut": prv_t, "playback_released_before_cut": bool(first_game is not None and prv_t > first_game),
            "windows_unreleased_at_cut": sum(1 for t in win if prv_t < t < (nxt_t if nxt_t is not None else 1e18)),
            "next_event_position": nxt_t, "total_s": plan["total_s"]}


def alloc_tree(path):
    """Allocated bytes (st_blocks) and inode count of a tree, as the filesystem counts them. -> (bytes, inodes)"""
    b = n = 0
    for dp, dns, fns in os.walk(str(path)):
        for x in dns + fns:
            try:
                st = os.lstat(os.path.join(dp, x))
            except OSError:
                continue
            b += st.st_blocks * 512
            n += 1
    return b, n


class SpaceSampler(threading.Thread):
    """Samples free bytes and inodes of the run's filesystem and of the RAM-backed folder every few seconds; keeps the minimum of each (observed peak use)."""

    def __init__(self, run, ram, every=5.0):
        super().__init__(daemon=True)
        self.run_, self.ram, self.every = str(run), (str(ram) if ram else None), every
        self.min = {}
        self.stop_ = threading.Event()

    def sample(self):
        for tag, path in (("disk", self.run_), ("ram", self.ram)):
            if not path or not os.path.exists(path):
                continue
            v = os.statvfs(path)
            cur = self.min.setdefault(tag, {"free_bytes": 1 << 62, "free_inodes": 1 << 62})
            cur["free_bytes"] = min(cur["free_bytes"], v.f_bavail * v.f_frsize)
            cur["free_inodes"] = min(cur["free_inodes"], v.f_favail)

    def run(self):
        while not self.stop_.is_set():
            try:
                self.sample()
            except OSError:
                pass
            self.stop_.wait(self.every)


SAMPLER = None
STORE_B_, STORE_I_, PKG_B_ = 1.95e9, 271_000, 0.4e9


def space_recheck(rep, name, run, ram, disk_b, disk_i, ram_b, ram_i, actual):
    """A preflight with ACTUAL sizes at a phase boundary: allocated bytes and inodes needed against what the disk and the RAM-backed folder have now (hosts, partials and logs already there are counted by
    what is free now). -> ok. `actual` is recorded with the step."""
    d = os.statvfs(str(run))
    r = os.statvfs(str(ram)) if ram else None
    good = disk_b <= d.f_bavail * d.f_frsize and disk_i <= d.f_favail and (not ram_b or (r and ram_b <= r.f_bavail * r.f_frsize and ram_i <= r.f_favail))
    rep.step("SPACE RECHECK before %s (actual sizes): allocated bytes and inodes fit the disk and the RAM-backed folder now" % name, bool(good),
             json.dumps({"need": {"disk_bytes": int(disk_b), "disk_inodes": int(disk_i), "ram_bytes": int(ram_b), "ram_inodes": int(ram_i)}, "free_now": {"disk_bytes": d.f_bavail * d.f_frsize, "disk_inodes": d.f_favail,
                         "ram_bytes": (r.f_bavail * r.f_frsize if r else None), "ram_inodes": (r.f_favail if r else None)}, "actual": actual}))
    return bool(good)


def preflight_space(run, ram, est):
    """Allocated bytes and inodes per phase against what each filesystem has now. -> (ok, report). ram: the RAM-backed folder or None."""
    def fs(path):
        v = os.statvfs(path)
        return {"free_bytes": v.f_bavail * v.f_frsize, "free_inodes": v.f_favail}
    disk = fs(str(run))
    mem = fs(str(ram)) if ram else None
    rep = {"disk_now": disk, "ram_now": mem, "phases": []}
    ok = True
    for name, d_b, d_i, r_b, r_i in est:
        row = {"phase": name, "disk_bytes": d_b, "disk_inodes": d_i, "ram_bytes": r_b, "ram_inodes": r_i}
        good = d_b <= disk["free_bytes"] and d_i <= disk["free_inodes"] and (not r_b or (mem and r_b <= mem["free_bytes"] and r_i <= mem["free_inodes"]))
        row["fits"] = bool(good)
        ok = ok and good
        rep["phases"].append(row)
    return ok, rep


def audit_opens(logfile, allowed, forbidden):
    """Reads an strace log (openat/open/execve): every path the process tree opened that is inside RUN or the RAM folder must be under an ALLOWED prefix; none may be under a FORBIDDEN one. -> counts and
    the first offenders (paths only)."""
    pat = re.compile(r'(?:openat|open|execve)\((?:AT_FDCWD, )?"([^"]+)"')
    seen, unexpected, bad = set(), [], []
    watched = [str(x) for x in allowed["watch"]]
    for line in Path(logfile).read_text(errors="replace").splitlines():
        m = pat.search(line)
        if not m or line.rstrip().endswith("ENOENT (No such file or directory)"):
            continue
        path = m.group(1)
        if path in seen:
            continue
        seen.add(path)
        if any(path.startswith(f) for f in forbidden):
            bad.append(path)
        elif any(path.startswith(w) for w in watched) and not any(path.startswith(str(x)) for x in allowed["ok"]):
            unexpected.append(path)
    return {"distinct_paths_opened": len(seen), "forbidden": bad[:20], "unexpected_inside_run": unexpected[:20], "forbidden_count": len(bad), "unexpected_count": len(unexpected)}


def read_notes(srv):
    p = Path(srv) / "store" / "owner_control" / "review" / "notes.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []


def unpack_package(package, dest, rep, label):
    """Unpack a package into DEST/{pkg}; -> the code folder (repo). The package digest is checked first against its .sha256 file."""
    sums = Path(str(package) + ".sha256").read_text().split()[0]
    ok = sha256(package) == sums
    rep.step("%s: the package file is the one its digest file names" % label, ok, sums[:16])
    pk = Path(dest) / "pkg"
    pk.mkdir(parents=True)
    with tarfile.open(package) as tf:
        tf.extractall(pk, filter="data")
    top = next(pk.iterdir())
    return top


class Faulty(BaseHTTPRequestHandler):
    """A stand-in export route that serves the right manifest and then cuts a file's bytes short (the connection drops): an interrupted pull."""
    folder = None
    token = None

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.headers.get("Authorization") != "Bearer " + self.token:
            self.send_response(401)
            self.end_headers()
            return
        if self.path.startswith("/manifest"):
            files = ER.scan([self.folder])
            man = {rel: {"size": s, "sha256": ER.sha(p)} for rel, (p, s, _) in sorted(files.items())}
            body = json.dumps({"at": time.time(), "files": man}, sort_keys=True).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        rel = self.path.split("path=", 1)[-1]
        rel = __import__("urllib.parse", fromlist=["unquote"]).unquote(rel)
        path = ER.resolve([self.folder], rel)
        data = open(path, "rb").read()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data[: max(1, len(data) // 2)])
        self.wfile.flush()
        self.close_connection = True
        try:
            self.connection.shutdown(2)
        except OSError:
            pass


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", required=True, help="an existing folder with MANIFEST.txt; everything is made inside it")
    ap.add_argument("--package", required=True)
    ap.add_argument("--baseline", required=True)
    ap.add_argument("--phase-b-only", nargs=3, metavar=("SET", "REFERENCE_JSON", "CUT_JSON"), help="debugging: run only the restore / clean installation / reconcile / resume part on an existing set (its host is not needed)")
    ap.add_argument("--cut-position", type=float, default=0.0, help="take the cut when the plan clock reaches this position (needs real playback entries before it, more playback and an event after it); 0 = the earlier behaviour (right after the first release)")
    ap.add_argument("--settle-after", type=float, default=120.0, help="seconds the original keeps running after the next event release before it is lost")
    ap.add_argument("--ram-dir", help="a tmpfs folder: the lost host, the clean installation, the assembly's work area and the restored tree live there (disposable, made by this run); the set and the off-host copies stay on disk")
    ap.add_argument("--concurrent-note", action="store_true", help="post an owner note through the owner page while the cut is being taken")
    ap.add_argument("--keep-lost-host", action="store_true", help="do not remove the lost host's folder (debugging only; the reconstruction would no longer prove independence)")
    a = ap.parse_args(argv)
    run = Path(a.run).resolve()
    assert (run / "MANIFEST.txt").exists(), "RUN must hold a MANIFEST.txt written by the operator"
    package, base = Path(a.package).resolve(), Path(a.baseline).resolve()
    rep = Report()
    rep.facts.update({"python": sys.version.split()[0], "run_dir": str(run)})
    bl = json.loads((base / "BASELINE.json").read_text())
    rep.facts["baseline"] = {"package_id": bl["package"]["id"], "package_commit": bl["package"]["commit"], "package_sha256": bl["package"]["sha256"], "league_id": bl["league"]["league_id"],
                             "store_manifest_sha256": bl["store"]["manifest_sha256"]}
    harness_commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    rep.facts["harness_commit"] = harness_commit
    global RAMROOT
    if a.ram_dir:
        RAMROOT = Path(a.ram_dir).resolve() / ("%s_%s" % (run.parent.name, run.name))
        RAMROOT.mkdir(parents=True)
        (RAMROOT / "MANIFEST.txt").write_text("made by tools/same_run_recovery.py for the run %s; disposable, removed by that run\n" % run)
    hostA = (RAMROOT or run) / "hostA"
    off = run / "offhost"
    if a.phase_b_only:
        off.mkdir(exist_ok=True)
        sset_, ref_, cut_ = (Path(x) for x in a.phase_b_only)
        ref = json.loads(ref_.read_text())
        cd = json.loads(cut_.read_text())
        phase_b(rep, run, off, package, sset_, ref, cd, cd["freeze"]["position_before"], cd["state"]["public_latest_release"], ref["release_latest"], ref["position"], [])
        return finish(rep, run, a, None, None, None)
    hostA.mkdir(parents=True)
    off.mkdir()
    A = None
    B = None
    OFF = None
    t_wall = time.time()
    try:
        # ------------------------------------------------------------------ space: allocated bytes and inodes per phase, before anything is committed
        STORE_B, STORE_I, PUB_BOUND, PKG_B = 1.95e9, 271_000, 0.15e9, 0.4e9      # measured: the package store is 1.90 GB allocated, 268,598 files, 824 directories; a cut (public backup + delta) was 13 MB at 243 s and 65 MB at 7,909 s, so 0.15 GB per retained copy is about 2x the largest measured (disclosed change from 0.25 GB)
        STRACE_B = 1.5e9                                                       # the opened-file log of the traced assembly (measured: more than 1 GB, 801,037 distinct paths); kept in RAM
        if RAMROOT:
            est = [("install the host (RAM)", 0, 5_000, STORE_B + PKG_B + PUB_BOUND, STORE_I + 5_000),
                   ("cut, export, pull, one refused variant at a time (disk) and the cut's working copy (RAM)", 4 * PUB_BOUND + PKG_B, 4_000, 2 * PUB_BOUND, 2_000),
                   ("assembly: work area and the opened-file log (RAM) and the set (disk)", STORE_B + 2 * PUB_BOUND + 0.2e9 + 3 * PUB_BOUND, STORE_I + 20_000, STORE_B + PKG_B + STRACE_B, STORE_I + 5_000),
                   ("guarded host-only restore and clean installation (RAM), the set kept (disk)", STORE_B + 2 * PUB_BOUND + 0.2e9, STORE_I + 20_000, STORE_B + PKG_B + PUB_BOUND, STORE_I + 5_000)]
        else:
            est = [("install the host (disk)", STORE_B + PKG_B + PUB_BOUND, STORE_I + 5_000, 0, 0),
                   ("cut, export, pull (disk)", 4 * PUB_BOUND + PKG_B + STORE_B, STORE_I, 0, 0),
                   ("assembly: work area and the set (disk)", 2 * STORE_B + 2 * PUB_BOUND + 0.2e9, 2 * STORE_I, 0, 0),
                   ("guarded restore and clean installation (disk)", 2 * STORE_B + 3 * PUB_BOUND + PKG_B, 2 * STORE_I, 0, 0)]
        global SAMPLER
        SAMPLER = SpaceSampler(run, RAMROOT)
        SAMPLER.start()
        pf_ok, pf = preflight_space(run, RAMROOT, est)
        rep.facts["preflight"] = pf
        rep.step("PREFLIGHT: allocated bytes and inodes of every phase fit the free space now (disk %.2f GB, %d inodes%s)" % (pf["disk_now"]["free_bytes"] / 1e9, pf["disk_now"]["free_inodes"],
                 "; RAM-backed folder %.2f GB" % (pf["ram_now"]["free_bytes"] / 1e9) if pf["ram_now"] else ""), pf_ok, json.dumps([(r["phase"][:40], r["fits"]) for r in pf["phases"]]))
        if not pf_ok:
            return finish(rep, run, a, A, B, OFF)
        # ------------------------------------------------------------------ install the host from the package (installed tools only)
        top = unpack_package(package, hostA, rep, "host")
        opt, srv = hostA / "opt", hostA / "srv"
        opt.mkdir()
        srv.mkdir(mode=0o700)
        os.rename(top / "repo", opt / "repo")
        shutil.copyfile(top / "PACKAGE.json", hostA / "PACKAGE.json")
        with tarfile.open(top / "store.tar.gz") as tf:
            tf.extractall(srv, filter="data")
        os.unlink(top / "store.tar.gz")
        pub, guard, ev = hostA / "public", hostA / "guard", hostA / "evidence"
        for d in (pub, guard, ev):
            d.mkdir(mode=0o700)
        repoA = opt / "repo"
        A = Host(hostA, repoA)
        r = A.call("host_cut.py", ["baseline", "--root", srv, "--out", hostA / "store_baseline.json"], timeout=600)
        bj = jload(r.stdout)
        rep.step("the host's install-time store manifest equals the one computed independently from the package (off-host, streamed from the tar)", r.returncode == 0 and bj.get("manifest_sha256") == bl["store"]["manifest_sha256"],
                 "%s files, %s" % (bj.get("files"), str(bj.get("manifest_sha256"))[:16]))
        rep.facts["installed_files"] = bj.get("files")
        rep.step("the installed plan and builds are the package's", HC.sha_file(srv / "store" / "plan.json") == bl["store"]["plan_sha256"] and HC.sha_file(srv / "store" / "builds.json") == bl["store"]["builds_sha256"])
        A.call("owner_control.py", ["init", "--root", srv])
        token = (srv / "owner_control.token").read_text().strip()
        A.spawn("monitor", "rehearsal_check.py", ["watch", "--root", srv, "--public", pub, "--guard", guard, "--log", hostA / "watch.jsonl", "--evidence", ev, "--every", "3", "--full-every", "6", "--min-free-gb", "0.2"])
        wait_for(lambda: (guard / "heartbeat").exists(), 60, 0.5)
        A.call("broadcast_run.py", ["pause", "--root", srv])
        g = A.call("broadcast_run.py", ["gate", "--root", srv, "--public", pub, "--guard", guard, "--evidence", ev])
        A.spawn("daemon", "broadcast_run.py", ["run", "--root", srv, "--public", pub, "--deadline", str(time.time() + (a.cut_position + 7200 if a.cut_position else 80 * 60)), "--max-public-gb", "1", "--guard", guard])

        def status(h=None, root=None):
            return jload((h or A).call("broadcast_run.py", ["status", "--root", root or srv], timeout=90).stdout)
        st = wait_for(lambda: status().get("clock") and status(), 90)
        rep.step("host started paused (monitor alive, gate passed, clock held at the start)", g.returncode == 0 and bool(st.get("clock")) and st.get("paused_file"), "position %s" % st.get("position_now"))
        sched = json.loads((pub / "broadcast" / "schedule.json").read_text())
        gids = [gm["gid"] for w in sched.get("windows", []) for gm in w["games"]]
        rep.step("the public schedule lists the games; nothing beyond the opening release (e00000) is public yet", bool(gids) and (public_release(pub) is None or str(public_release(pub)).startswith("e00000-")), "%d games; release %s" % (len(gids), public_release(pub)))
        # a cut of a RUNNING host is refused (the freeze is the operator's pause)
        A.call("broadcast_run.py", ["resume", "--root", srv, "--guard", guard])
        time.sleep(3)
        rc = A.call("host_cut.py", ["cut", "--root", srv, "--public", pub, "--guard", guard, "--evidence", ev, "--package-json", hostA / "PACKAGE.json", "--baseline", hostA / "store_baseline.json", "--out", hostA / "cut_refused"], timeout=300)
        rj = jload(rc.stdout)
        rep.step("a cut of a RUNNING host is refused (not paused) and writes nothing", rc.returncode != 0 and "not paused" in json.dumps(rj) and not (hostA / "cut_refused").exists() and not (hostA / "cut_refused.partial").exists(), json.dumps(rj)[:160])
        # owner page
        A.spawn("owner", "owner_control.py", ["serve", "--root", srv, "--public", pub, "--guard", guard, "--viewer-url", "http://127.0.0.1:9/#/watch", "--run", RUN_LABEL])
        port = None
        for _ in range(60):
            m = re.search(r"listening on 127\.0\.0\.1:(\d+)", (hostA / "owner.log").read_text())
            if m:
                port = int(m.group(1))
                break
            time.sleep(0.5)
        rep.step("owner page listens on loopback", port is not None)

        # ------------------------------------------------------------------ cross a real release, note 1
        t_run0 = time.time()
        rel0 = wait_for(lambda: public_release(pub), 60, 1)
        rel1 = wait_for(lambda: (lambda r: r if r and r != rel0 else None)(public_release(pub)), 12 * 60, 3)
        rep.step("the host crossed a real release beyond the opening one (public latest.json names it)", bool(rel0) and bool(rel1), "%s then %s at position %s after %.0f s" % (rel0, rel1, status().get("position_now"), time.time() - t_run0))
        rep.facts["release_0"] = rel0
        rep.facts["release_1"] = rel1
        pf = None
        histA = run / "publication_history_original.jsonl"
        hA = PublicationHistory(pub, histA, "original", pos_fn=lambda: status().get("position_now"))
        hA.start()
        if a.cut_position:
            pfacts = plan_facts(srv / "store", a.cut_position)
            rep.facts["plan"] = pfacts
            rep.step("the plan has released playback behind the chosen cut position (%.0f s), games whose playback is not yet released, and an event release ahead of it" % a.cut_position, pfacts["windows_before_cut"] >= 1 and pfacts["playback_released_before_cut"] and pfacts["windows_unreleased_at_cut"] >= 1
                     and pfacts["next_event_position"] is not None and pfacts["next_event_position"] - a.cut_position >= 300, json.dumps(pfacts))
            wait_for(lambda: (status().get("position_now") or 0) >= a.cut_position, a.cut_position + 900, 20)
            ids_pre = playback_ids(pub)
            rep.step("at the cut position the public playback index is NOT empty (real entries exist) and the next event release is still ahead", len(ids_pre) >= 1 and (status().get("position_now") or 0) >= a.cut_position
                     and public_release(pub) is not None, "%d playback entries; position %s; release %s" % (len(ids_pre), status().get("position_now"), public_release(pub)))
            rel1 = public_release(pub)
        # the space recheck with the ACTUAL public size, before anything is copied (retry and partials counted: four retained copies on disk, two in RAM)
        P_b, P_n = alloc_tree(pub)
        est_copy = 1.5 * P_b + 0.1e9
        if not space_recheck(rep, "the cut", run, RAMROOT, 4 * est_copy + 0.1e9, 4 * (2 * P_n + 100) + 1_000, (2 * P_b) if RAMROOT else 0, (2 * P_n + 100) if RAMROOT else 0, {"public_allocated_bytes": P_b, "public_inodes": P_n}):
            return finish(rep, run, a, A, B, OFF)
        # the FREEZE: the operator's pause
        t_pause = time.time()
        A.call("broadcast_run.py", ["pause", "--root", srv])
        held = wait_for(lambda: (lambda s: s.get("paused_file") and (s.get("clock") or {}).get("state") != "running" and s)(status()), 60, 1)
        p_a = held.get("position_now")
        time.sleep(3)
        p_b = status().get("position_now")
        rep.step("operator pause: the clock stands still", abs((p_b or 0) - (p_a or -9)) < 0.05, "position %s -> %s" % (p_a, p_b))
        if a.cut_position:
            rel1 = public_release(pub)
            rep.facts["viewer_during_pause"] = {"clock_state": (json.loads((pub / "broadcast" / "clock.json").read_text()) if (pub / "broadcast" / "clock.json").exists() else {}).get("state")}
        pos_note = status().get("position_now") or 0.0
        acked = []
        mark = {"v": 1, "run": RUN_LABEL, "gid": gids[0], "play": 3, "pos": round(pos_note, 3), "mode": "held", "surface": "2d", "id": "sr" + secrets.token_hex(8)}
        n1, nb1 = http_json(port, "POST", "/api/notes", token, {"mark": mark, "category": "other", "text": "same-run rehearsal note 1 (before the cut)", "corrects": None})
        rep.step("owner note 1 is saved", n1 == 200 and nb1.get("result") == "saved" and nb1.get("seq") == 1, "%s %s" % (n1, nb1))
        if n1 == 200 and nb1.get("result") == "saved":
            acked.append((nb1.get("seq"), mark["id"], time.time()))
        # ------------------------------------------------------------------ the cut, export, pull (a note may be saved while it is taken; a refused cut is kept as evidence and retried under the same pause)
        (hostA / "export").mkdir()
        attempts, cutdir, rc, cj = [], None, None, {}
        t_cut0 = time.time()
        for attempt in range(1, 4):
            cutdir = hostA / "export" / ("cut1" if attempt == 1 else "cut1_retry%d" % (attempt - 1))
            holder = {}
            timer = None
            if a.concurrent_note and attempt == 1:
                def post_note():
                    mk = {"v": 1, "run": RUN_LABEL, "gid": gids[0], "play": 4, "pos": round(pos_note, 3), "mode": "held", "surface": "2d", "id": "sr" + secrets.token_hex(8)}
                    st_, bd_ = http_json(port, "POST", "/api/notes", token, {"mark": mk, "category": "other", "text": "same-run rehearsal note posted DURING the cut", "corrects": None})
                    holder.update(status=st_, body=bd_, id=mk["id"], at=time.time())
                timer = threading.Timer(4.0, post_note)
                timer.start()
            ta = time.time()
            rc = A.call("host_cut.py", ["cut", "--root", srv, "--public", pub, "--guard", guard, "--evidence", ev, "--package-json", hostA / "PACKAGE.json", "--baseline", hostA / "store_baseline.json", "--out", cutdir,
                                        "--note", "same-run rehearsal cut %d" % attempt], timeout=900)
            cj = jload(rc.stdout)
            if timer:
                timer.join(60)
                if holder.get("status") == 200 and holder.get("body", {}).get("result") == "saved":
                    acked.append((holder["body"].get("seq"), holder["id"], holder["at"]))
            cut_end = time.time()
            attempts.append({"attempt": attempt, "ok": rc.returncode == 0 and cj.get("ok") is True, "seconds": round(time.time() - ta, 1), "note_saved_during": bool(holder.get("status") == 200), "note_landed": ("inside the cut tool's run" if holder.get("at") and ta <= holder["at"] <= cut_end else "after it finished") if holder.get("status") == 200 else None,
                             "reason": None if rc.returncode == 0 else json.dumps(cj.get("problems", cj))[:200]})
            if rc.returncode == 0 and cj.get("ok") is True:
                break
        t_cut1 = time.time()
        rep.facts["cut_attempts"] = attempts
        rep.step("the host cut is taken under the operator's pause (installed tool); a refusal is kept and retried quietly under the same pause", rc.returncode == 0 and cj.get("ok") is True, json.dumps(attempts)[:400])
        if rc.returncode != 0:
            return finish(rep, run, a, A, B, OFF)
        cd = json.loads((cutdir / "CUT.json").read_text())
        rep.facts["cut_1"] = {"position": cd["freeze"]["position_before"], "release": cd["state"]["public_latest_release"], "notes": cd["state"]["owner_notes"]["count"], "store_files": cd["store"]["files"],
                              "store_changed_files": cd["store"]["changed"], "cut_tar_bytes": cd["tar"]["bytes"], "seconds_copying": cd["freeze"]["seconds_copying"], "tool_wall_seconds": round(t_cut1 - t_cut0, 1)}
        cut_notes_text = ""
        with tarfile.open(cutdir / "cut.tar") as tf_:
            try:
                cut_notes_text = tf_.extractfile("store_delta/owner_control/review/notes.jsonl").read().decode()
            except (KeyError, AttributeError):
                pass
        in_cut = [seq for seq, mid, _ in acked if mid in cut_notes_text]
        out_cut = [seq for seq, mid, _ in acked if mid not in cut_notes_text]
        out_before_end = [seq for seq, mid, at in acked if mid not in cut_notes_text and at < cut_end]
        late = cd["state"].get("owner_notes_after_capture")
        n_cut = cd["state"]["owner_notes"]["count"]
        rep.facts["notes_at_cut"] = {"acknowledged": [x[0] for x in acked], "in_the_cut": in_cut, "not_in_the_cut": out_cut, "owner_notes_after_capture": late, "cut_count": n_cut}
        rep.step("ACKNOWLEDGED NOTES RECONCILE with the successful cut: every acknowledged note is in the cut or reported as saved after the capture; the cut holds nothing that was not acknowledged; the chain is contiguous",
                 n_cut == len(in_cut) and in_cut == list(range(1, n_cut + 1)) and cd["state"]["owner_notes"]["contiguous"] and all(x > n_cut for x in out_cut) and (not out_before_end or (late and late["last_seq"] >= max(out_before_end))),
                 json.dumps(rep.facts["notes_at_cut"]))
        rep.step("the cut names the pause's position and the public release; the store delta is small", cd["state"]["public_latest_release"] == rel1 and cd["store"]["changed"] < 60 and cd["tar"]["bytes"] < 200_000_000,
                 "changed %s of %s files; tar %s bytes; release %s" % (cd["store"]["changed"], cd["store"]["files"], cd["tar"]["bytes"], cd["state"]["public_latest_release"]))
        pb_cut = playback_ids(pub)
        rdirs_cut = release_dirs(pub)
        rep.facts["playback_at_cut"] = {"entries": len(pb_cut)}
        if a.cut_position:
            rep.step("the cut holds a NONEMPTY public playback index (%d entries)" % len(pb_cut), len(pb_cut) >= 1, "")
        # ------------------------------------------------------------------ the freeze ends as soon as the cut is on disk (the export and the pull below run with the clock running)
        A.call("broadcast_run.py", ["resume", "--root", srv, "--guard", guard])
        t_resume = time.time()
        rep.facts["freeze"] = {"total_viewer_pause_seconds_pause_to_resume": round(t_resume - t_pause, 1), "attempts": len(attempts), "attempt_seconds": [x["seconds"] for x in attempts],
                               "successful_copy_seconds": cd["freeze"]["seconds_copying"], "cut_tool_wall_seconds_all_attempts": round(t_cut1 - t_cut0, 1)}
        pos_cut = cd["freeze"]["position_before"]
        time.sleep(4)
        rep.step("operator resume: the clock runs again from the cut position", (status().get("position_now") or 0) - pos_cut > 2, "cut %.2f now %s" % (pos_cut, status().get("position_now")))
        etoken = run / "export.token"
        etoken.write_text(secrets.token_hex(32) + "\n")
        os.chmod(etoken, 0o600)
        A.spawn("export", "export_readonly.py", ["serve", "--folder", cutdir, "--token-file", etoken, "--port", "0"])
        eport = None
        for _ in range(60):
            m = re.search(r"127\.0\.0\.1:(\d+)", (hostA / "export.log").read_text())
            if m:
                eport = int(m.group(1))
                break
            time.sleep(0.5)
        OFF = Host(off, ROOT)
        t_pull0 = time.time()
        into = off / "into"
        pl = OFF.call("export_readonly.py", ["pull", "--url", "http://127.0.0.1:%s" % eport, "--token-file", etoken, "--into", into], timeout=900)
        pj = jload(pl.stdout)
        t_pull1 = time.time()
        rep.step("the off-host job pulls the cut over the read-only route: a new generation, manifest-exact, promoted", pl.returncode == 0 and pj.get("ok") is True, json.dumps(pj)[:200] + pl.stderr[-100:])
        cur = (into / "CURRENT").read_text().strip()
        gen1 = into / "generations" / cur
        rep.step("the pulled cut verifies by itself against the baseline's PACKAGE.json", HC.verify(str(gen1 / cutdir.name), str(base / "PACKAGE.json"))["ok"], str(gen1))
        # an interrupted pull must not replace the last good copy
        newer = off / "pull_target" / cutdir.name                    # a cut whose cut.tar differs from the pulled one, so the puller must fetch it (an identical file is linked, not fetched)
        shutil.copytree(cutdir, newer)
        with open(newer / "cut.tar", "ab") as f:
            f.write(b"\0" * 4096)
        FaultyH = type("FaultyH", (Faulty,), {"folder": str(newer), "token": etoken.read_text().strip()})
        fs = ThreadingHTTPServer(("127.0.0.1", 0), FaultyH)
        threading.Thread(target=fs.serve_forever, daemon=True).start()
        fp = OFF.call("export_readonly.py", ["pull", "--url", "http://127.0.0.1:%d" % fs.server_address[1], "--token-file", etoken, "--into", into], timeout=300)
        fs.shutdown()
        cur2 = (into / "CURRENT").read_text().strip()
        gens = sorted(p.name for p in (into / "generations").iterdir())
        rep.step("INTERRUPTED PULL (the connection drops mid-file): the pull fails, CURRENT still names the last good generation, which is untouched, and the failed one is kept aside as .staging or .rejected",
                 fp.returncode != 0 and cur2 == cur and HC.verify(str(gen1 / cutdir.name), str(base / "PACKAGE.json"))["ok"] and any(g.endswith((".staging", ".rejected")) for g in gens), "exit %s; CURRENT %s; %s" % (fp.returncode, cur2 == cur, gens))
        A.stop("export")
        rep.facts["freeze"].update({"pull_seconds_after_resume": round(t_pull1 - t_pull0, 1)})
        # ------------------------------------------------------------------ a distinct post-cut note (lost with the host: the rollback stays observable), then the next real release
        mark2 = {"v": 1, "run": RUN_LABEL, "gid": gids[1] if len(gids) > 1 else gids[0], "play": 2, "pos": round(status().get("position_now") or 0.0, 3), "mode": "held", "surface": "2d", "id": "sr" + secrets.token_hex(8)}
        want_seq = len(read_notes(srv)) + 1
        n2, nb2 = http_json(port, "POST", "/api/notes", token, {"mark": mark2, "category": "other", "text": "same-run rehearsal POST-CUT note (taken after the cut; lost with the host)", "corrects": None})
        rep.step("a distinct post-cut owner note is saved after the resume (it will be lost with the host: the rollback)", n2 == 200 and nb2.get("result") == "saved" and nb2.get("seq") == want_seq, "%s %s" % (n2, nb2))
        post_seq = nb2.get("seq")
        wait_next = (pfacts["next_event_position"] - a.cut_position + 900) if a.cut_position else 12 * 60
        rel2 = wait_for(lambda: (lambda r: r if r and r != rel1 else None)(public_release(pub)), wait_next, 5)
        rep.step("the host crossed the NEXT real release after the cut", bool(rel2), "%s at position %s" % (rel2, status().get("position_now")))
        rep.facts["release_2"] = rel2
        if a.cut_position:
            wait_for(lambda: (status().get("position_now") or 0) >= pfacts["next_event_position"] + a.settle_after, 900, 10)
        time.sleep(3)
        # the reference: what the host held at the moment it is lost (digests, names and counts only), saved OUTSIDE every recovery input
        st_loss = status()
        pos_loss = st_loss.get("position_now")
        hA.stop()
        time.sleep(1.5)
        ids_loss = playback_ids(pub)
        ref = {"position": pos_loss, "release_latest": public_release(pub), "release_dirs": release_dirs(pub), "notes": [n["seq"] for n in read_notes(srv)], "playback_ids": ids_loss, "playback_count": len(ids_loss),
               "playback_ids_at_cut": pb_cut, "notes_in_cut": n_cut, "post_cut_note_seq": post_seq, "release_dirs_at_cut": rdirs_cut, "kind": "same-host continuation control"}
        rdirs = [d for d in ref["release_dirs"] if rel2 in d]
        ref["release_2_digest"] = tree_digest(str(pub / rdirs[0]))[0] if rdirs else None
        ref["public_files_digest"], ref["public_files"] = tree_digest(str(pub), skip=("broadcast/status.json",))
        ref["playback_digest"], ref["playback_files"] = tree_digest(str(pub / "playback")) if (pub / "playback").exists() else (None, 0)
        ref["immutable_digests"] = {d: tree_digest(str(pub / d))[0] for d in ref["release_dirs"]}
        (run / "reference_of_the_lost_host.json").write_text(json.dumps(ref, indent=1, sort_keys=True))
        histA_recs = history_facts(histA)
        pubprob = publication_problems(histA_recs)
        rep.facts["original_publication_history"] = {"records": len(histA_recs), "problems": pubprob, "releases_on_air": [r["release"] for r in histA_recs if r["release"]][-6:]}
        rep.step("the ORIGINAL's own publication history is clean (each release on air once, each playback id once, no entry disappears)", not pubprob, json.dumps(pubprob)[:200])
        if a.cut_position:
            new_after_cut = [g for g in ids_loss if g not in pb_cut]
            rep.step("the original published ADDITIONAL playback entries after the cut and passed the next event release (so the restored host has something exact to reproduce)", len(pb_cut) >= 1 and len(new_after_cut) >= 1 and rel2 != rel1,
                     "%d at the cut, %d at the loss, %d new; release %s -> %s" % (len(pb_cut), len(ids_loss), len(new_after_cut), rel1, rel2))
        rep.facts["rollback"] = {"position_cut": pos_cut, "position_at_loss": pos_loss, "seconds_of_broadcast_lost": round((pos_loss or 0) - pos_cut, 1), "releases_lost": len(set(ref["release_dirs"]) - set(rdirs_cut)),
                                 "notes_lost": len(ref["notes"]) - n_cut, "playback_entries_lost": len(ids_loss) - len(pb_cut)}
        # ------------------------------------------------------------------ the host is lost
        evid = run / "evidence_of_host_A"
        evid.mkdir()
        for name in ("watch.jsonl", "owner.log", "daemon.log", "monitor.log", "export.log"):
            if (hostA / name).exists():
                shutil.copyfile(hostA / name, evid / name)
        A.stop("owner", signal.SIGKILL)
        A.stop("daemon", signal.SIGKILL)
        A.stop("monitor", signal.SIGKILL)
        A.stop_all()
        shutil.rmtree(hostA)                                    # the host's whole folder, made by this tool inside RUN: it is gone, nothing below can read it
        rep.step("THE HOST IS LOST: its processes are killed and its folder removed (a reference of what it held is kept: names and digests)", not hostA.exists(), "position at loss %s" % pos_loss)
        # ------------------------------------------------------------------ refusals on copies of the cut (the last good copy and the set stay intact)
        offpkg = ROOT / "tools" / "cut_assemble.py"
        workroot = RAMROOT or off                                # the assembly's work area (a rebuilt store): RAM-backed when disk is tight

        def assemble(cutpath, name, expect_ok=False):
            p = subprocess.run([sys.executable, "-I", "-B", str(offpkg), "assemble", "--baseline", str(base), "--package", str(package), "--cut", str(cutpath), "--work", str(workroot / ("work_" + name)),
                                "--out", str(off / ("set_" + name))], capture_output=True, text=True, cwd=str(ROOT), timeout=1800)
            return p.returncode, jload(p.stdout), (off / ("set_" + name))
        good_cut = gen1 / cutdir.name
        variants = off / "variants"
        variants.mkdir()

        def variant(name, mutate_json=None, retar=None):
            d = variants / name
            shutil.copytree(good_cut, d)
            if retar:
                tmp = d / "cut.tar.new"
                with tarfile.open(d / "cut.tar") as src, tarfile.open(tmp, "w", format=tarfile.PAX_FORMAT) as dst:
                    for m in src.getmembers():
                        f = src.extractfile(m) if m.isfile() else None
                        res = retar(m, f.read() if f else None)
                        if res is None:
                            continue
                        m2, data = res
                        m2.size = len(data) if data is not None else 0
                        dst.addfile(m2, __import__("io").BytesIO(data) if data is not None else None)
                os.replace(tmp, d / "cut.tar")
                cj = json.loads((d / "CUT.json").read_text())
                cj["tar"] = {"name": "cut.tar", "bytes": os.path.getsize(d / "cut.tar"), "sha256": HC.sha_file(d / "cut.tar")}
                (d / "CUT.json").write_text(json.dumps(cj, indent=1, sort_keys=True))
            if mutate_json:
                cj = json.loads((d / "CUT.json").read_text())
                mutate_json(cj)
                (d / "CUT.json").write_text(json.dumps(cj, indent=1, sort_keys=True))
            return d
        notes_member = "store_delta/owner_control/review/notes.jsonl"
        cases = [
            ("mixed_league", dict(mutate_json=lambda c: c["run"].update(league_id="0" * 32)), "MIXED RUN"),
            ("mixed_package", dict(mutate_json=lambda c: c["run"].update(package_id="dfl-rehearsal-other")), "MIXED RUN"),
            ("mixed_plan", dict(mutate_json=lambda c: c["run"].update(plan_sha256="0" * 64)), "MIXED RUN"),
            ("mixed_baseline_manifest", dict(mutate_json=lambda c: c["store"].update(baseline_manifest_sha256="0" * 64)), "MIXED RUN"),
            ("freeze_moved", dict(mutate_json=lambda c: c["freeze"].update(position_after=c["freeze"]["position_before"] + 5)), "freeze did not hold"),
            ("tar_flipped", dict(), "not the file CUT.json recorded"),
            ("missing_notes", dict(retar=lambda m, d: None if m.name == notes_member else (m, d)), "MISSING STATE"),
            ("altered_delta_file", dict(retar=lambda m, d: (m, d + b" ") if m.name == notes_member else (m, d)), "not the file its manifest recorded"),
            ("public_part_altered", dict(retar=lambda m, d: (m, d + b" ") if (m.name.startswith("public/files/") and m.name.endswith("latest.json")) else (m, d)), "public backup"),
            ("no_cut_json", dict(), "no CUT.json"),
        ]
        for name, kw, expect in cases:
            d = variant(name, **kw)
            if name == "tar_flipped":
                b = bytearray((d / "cut.tar").read_bytes())
                b[len(b) // 2] ^= 0xFF
                (d / "cut.tar").write_bytes(bytes(b))
            if name == "no_cut_json":
                os.unlink(d / "CUT.json")
            rc_, jj, setp = assemble(d, name)
            rep.step("REFUSED (%s): %s" % (name, expect), rc_ != 0 and expect in json.dumps(jj) and not setp.exists() and not Path(str(setp) + ".partial").exists() and not (workroot / ("work_" + name)).exists(),
                     (json.dumps(jj.get("problems", jj))[:240]))
            shutil.rmtree(d)                                        # this run's own copy of the cut, made above; one variant on disk at a time
        # a baseline that is not this package's
        wrong_pkg = variants / "wrong_package.tar"
        shutil.copyfile(package, wrong_pkg)
        with open(wrong_pkg, "r+b") as f:
            f.seek(100_000)
            b0 = f.read(1)
            f.seek(100_000)
            f.write(bytes([b0[0] ^ 0xFF]))
        p = subprocess.run([sys.executable, "-I", "-B", str(offpkg), "assemble", "--baseline", str(base), "--package", str(wrong_pkg), "--cut", str(good_cut), "--work", str(workroot / "work_wp"), "--out", str(off / "set_wp")],
                           capture_output=True, text=True, cwd=str(ROOT))
        os.unlink(wrong_pkg)
        rep.step("REFUSED (a package file that is not the baseline's)", p.returncode != 0 and "digest differs" in p.stdout and not (off / "set_wp").exists(), p.stdout[-200:])
        C_b, C_n = alloc_tree(gen1)
        if not space_recheck(rep, "the assembly", run, RAMROOT, (STORE_B + 5 * C_b + 0.2e9) if RAMROOT else 2 * STORE_B + 2 * C_b + 0.2e9, (STORE_I + 20_000) if RAMROOT else 2 * STORE_I,
                             (STORE_B + PKG_B + STRACE_B) if RAMROOT else 0, (STORE_I + 5_000) if RAMROOT else 0, {"pulled_cut_allocated_bytes": C_b, "pulled_cut_inodes": C_n, "hosts_and_logs_present_are_counted_by_free_now": True}):
            return finish(rep, run, a, A, B, OFF)
        # ------------------------------------------------------------------ the real assembly: normal pre-flight, deep verification
        t_as0 = time.time()
        strace_log = (RAMROOT or run) / "assembly_opens.strace"      # in RAM when the disk is tight (the log is large)
        tracer = ["strace", "-f", "-qq", "-e", "trace=openat,open,execve", "-o", str(strace_log)] if shutil.which("strace") else []
        p = subprocess.run(tracer + [sys.executable, "-I", "-B", str(offpkg), "assemble", "--baseline", str(base), "--package", str(package), "--cut", str(good_cut), "--work", str(workroot / "work"), "--out", str(off / "set")],
                           capture_output=True, text=True, cwd=str(ROOT), timeout=7200)
        aj = jload(p.stdout)
        rep.facts["assembly"] = {"seconds": round(time.time() - t_as0, 1), "traced": bool(tracer), "preflight_run": (aj.get("create") or {}).get("preflight_run"), "store": aj.get("store"), "deep_verify": aj.get("deep_verify")}
        rep.step("the set is assembled from the retained baseline and the pulled cut ALONE: store rebuilt to the host's exact manifest, normal pre-flight, create, deep verification", p.returncode == 0 and aj.get("ok") is True
                 and aj.get("deep_verify") is True and (aj.get("create") or {}).get("preflight_run") is True, (json.dumps(aj)[:300] if p.returncode == 0 else json.dumps(aj.get("problems", p.stderr))[:500]))
        if p.returncode != 0:
            return finish(rep, run, a, A, B, OFF)
        if tracer:
            aud = audit_opens(strace_log, {"watch": [run, RAMROOT] if RAMROOT else [run], "ok": [off, package, base, workroot, strace_log]},
                              [str(hostA), str(run / "reference_of_the_lost_host.json"), str(run / "publication_history_original.jsonl"), str(run / "evidence_of_host_A"), str(run / "export.token"), str(RAMROOT / "hostA") if RAMROOT else str(hostA)])
            rep.facts["assembly_opened_files_audit"] = aud
            rep.step("OPENED-FILE AUDIT of the assembly (strace, every process): it opened nothing of the lost host, nothing of the reference or the history, and nothing inside this run or the RAM folder except its own inputs, work area and output",
                     aud["forbidden_count"] == 0 and aud["unexpected_count"] == 0 and aud["distinct_paths_opened"] > 1000, json.dumps(aud)[:400])
            strace_log.unlink()                                      # large; the audit result is in the report
        sset = off / "set"
        set_before = tree_digest(str(sset))
        mixed = variant("mixed_league_again", mutate_json=lambda c: c["run"].update(league_id="0" * 32))
        pr1 = subprocess.run([sys.executable, "-I", "-B", str(offpkg), "assemble", "--baseline", str(base), "--package", str(package), "--cut", str(mixed), "--work", str(workroot / "work_again1"), "--out", str(sset)],
                             capture_output=True, text=True, cwd=str(ROOT))
        pr2 = subprocess.run([sys.executable, "-I", "-B", str(offpkg), "assemble", "--baseline", str(base), "--package", str(package), "--cut", str(good_cut), "--work", str(workroot / "work_again2"), "--out", str(sset)],
                             capture_output=True, text=True, cwd=str(ROOT))
        shutil.rmtree(mixed)
        set_after = tree_digest(str(sset))
        rep.step("NO OVERWRITE, set already exists: a refused assembly (mixed run) and a good one aimed at the existing set are both refused and the set's whole tree (every byte) is unchanged",
                 pr1.returncode != 0 and pr2.returncode != 0 and set_before == set_after and not (workroot / "work_again1").exists() and not (workroot / "work_again2").exists(), "%s files; refusals exit %s, %s" % (set_after[1], pr1.returncode, pr2.returncode))
        rep.step("the existing set still verifies (deep)", subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/recovery_set.py"), "verify", str(sset), "--deep"], capture_output=True).returncode == 0)
        B = phase_b(rep, run, off, package, sset, ref, cd, pos_cut, rel1, rel2, pos_loss, gids)
        rep.facts["wall_seconds"] = round(time.time() - t_wall)
    finally:
        for h in (A, B, OFF):
            try:
                if h:
                    h.stop_all()
            except Exception:  # noqa: BLE001
                pass
        if RAMROOT and (RAMROOT / "MANIFEST.txt").exists() and "tools/same_run_recovery.py" in (RAMROOT / "MANIFEST.txt").read_text():
            shutil.rmtree(RAMROOT, ignore_errors=True)          # the RAM-backed folder this run made (its evidence was copied into RUN first)
    return finish(rep, run, a, A, B, OFF)


def phase_b(rep, run, off, package, sset, ref, cd, pos_cut, rel1, rel2, pos_loss, gids):
    """Guarded restore of the set, a CLEAN installation on the restored state, reconciliation, authorized resume, a new note. -> the Host (already stopped) or None."""
    B = None
    try:
        # ------------------------------------------------------------------ guarded restore and the CLEAN installation
        S_b, S_n = alloc_tree(sset)
        if not space_recheck(rep, "the guarded restore and the clean installation", run, RAMROOT, 0.3e9, 20_000, (STORE_B_ + PKG_B_ + 0.3e9) if RAMROOT else 0, (STORE_I_ + 5_000) if RAMROOT else 0, {"set_allocated_bytes": S_b, "set_inodes": S_n}):
            return None
        guard2 = run / "hostB_guard"
        guard2.mkdir(mode=0o700)
        dest = (RAMROOT or off) / "restored"
        t_gr0 = time.time()
        gr = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/guarded_restore.py"), "restore", "--set", str(sset), "--dest", str(dest), "--guard", str(guard2), "--review-reason",
                             "same-run rehearsal: disposable set reviewed", "--host-only"] + (["--allow-ram"] if RAMROOT else []), capture_output=True, text=True, cwd=str(ROOT), timeout=3600)
        gj = jload(gr.stdout)
        rep.facts["guarded_restore_seconds"] = round(time.time() - t_gr0, 1)
        rec_ = json.loads((dest / "RESTORE_RECORD.json").read_text()) if (dest / "RESTORE_RECORD.json").exists() else {}
        rep.step("guarded HOST-ONLY restore: deep-verified (league backup checked), restored PAUSED, bound to the new monitor folder, review reason recorded, and NO league written", gr.returncode == 0 and gj.get("ok") is True
                 and (dest / "root" / "store" / "PAUSE").exists() and not (dest / "root" / "league").exists() and rec_.get("host_only") is True and rec_.get("deep_verified") is True and bool(rec_.get("review_reason")),
                 json.dumps(gj)[:200] + gr.stderr[-100:])
        if gr.returncode != 0:
            return B
        hostB = (RAMROOT or run) / "hostB"
        hostB.mkdir()
        topB = unpack_package(package, hostB, rep, "clean installation")
        repoB = hostB / "opt" / "repo"
        (hostB / "opt").mkdir()
        os.rename(topB / "repo", repoB)
        os.unlink(topB / "store.tar.gz")                        # unpacked with the package; the clean installation's store is the RESTORED one
        # the league stays OFF the host: only the store and the public folder move to the clean installation (the daemon is told why the binding changed)
        srvB, pubB = hostB / "srv", hostB / "public"
        srvB.mkdir(mode=0o700)
        os.rename(dest / "root" / "store", srvB / "store")
        os.rename(dest / "public", pubB)
        evB = hostB / "evidence"
        evB.mkdir(mode=0o700)
        B = Host(hostB, repoB)
        B.call("owner_control.py", ["init", "--root", srvB])
        tokenB = (srvB / "owner_control.token").read_text().strip()
        B.spawn("monitor", "rehearsal_check.py", ["watch", "--root", srvB, "--public", pubB, "--guard", guard2, "--log", hostB / "watch.jsonl", "--evidence", evB, "--every", "3", "--full-every", "6", "--min-free-gb", "0.2"])
        wait_for(lambda: (guard2 / "heartbeat").exists(), 60, 0.5)
        gB = B.call("broadcast_run.py", ["gate", "--root", srvB, "--public", pubB, "--guard", guard2, "--evidence", evB])
        B.spawn("daemon", "broadcast_run.py", ["run", "--root", srvB, "--public", pubB, "--deadline", str(time.time() + 3 * 3600), "--max-public-gb", "1", "--guard", guard2, "--rebind-reason",
                                               "same-run rehearsal: the restored store was moved to the clean installation (league stays off-host); reviewed"])
        stB = wait_for(lambda: (lambda s: s if s.get("clock") else None)(status(B, srvB)), 90)
        time.sleep(5)
        stB2 = status(B, srvB)
        rep.step("the CLEAN installation (the package unpacked again; no league on it) runs the restored state PAUSED and does not move", gB.returncode == 0 and bool(stB.get("clock")) and stB2.get("paused_file")
                 and abs((stB2.get("position_now") or 0) - (stB.get("position_now") or -9)) < 0.05, "position %s -> %s" % (stB.get("position_now"), stB2.get("position_now")))
        rep.step("no league file is on the clean installation", not list(hostB.rglob("league.db*")), "")
        # ------------------------------------------------------------------ reconcile
        posB = stB2.get("position_now")
        rep.step("position reconciled: the restored clock stands at the cut's position, not at the lost host's", abs(posB - pos_cut) < 1.5 and pos_loss - posB > 20, "cut %.2f restored %.2f lost host had %.2f" % (pos_cut, posB, pos_loss))
        rep.step("public releases reconciled: the restored public folder is at release 1 and has no trace of release 2", public_release(pubB) == rel1 and not [d for d in release_dirs(pubB) if rel2 in d], "%s; dirs %s" % (public_release(pubB), release_dirs(pubB)[-2:]))
        n_cut = ref.get("notes_in_cut", 1)
        pb_cut = ref.get("playback_ids_at_cut", [])
        rep.step("playback reconciled: the restored public folder holds exactly the playback entries of the cut (nonempty when the original's were) and none of the later ones", playback_ids(pubB) == pb_cut and (len(pb_cut) >= 1 or not ref.get("playback_ids")), "%d entries; the original later had %d" % (len(playback_ids(pubB)), len(ref.get("playback_ids", []))))
        if ref.get("release_dirs_at_cut"):
            rep.step("release directories reconciled: exactly those the original had at the cut", release_dirs(pubB) == ref["release_dirs_at_cut"], "%d directories" % len(release_dirs(pubB)))
        nb = read_notes(srvB)
        rep.step("note chain reconciled: the notes of the cut are there, contiguous, byte-identical to the cut's; the post-cut note (taken after the cut) is gone", [n["seq"] for n in nb] == list(range(1, n_cut + 1)) and HC.notes_facts(str(srvB / "store")) == cd["state"]["owner_notes"], "%s" % [n["seq"] for n in nb])
        trip = (guard2 / "TRIPPED").exists()
        rep.step("guard reconciled: the new monitor folder is the restored run's own (heartbeat, run marker opened by the gate, no latch carried over); the host's guard state is not inherited", (guard2 / "heartbeat").exists() and not trip and not cd["state"]["guard_tripped"], "latch at cut: %s" % cd["state"]["guard_tripped"])
        # ------------------------------------------------------------------ authorized resume: the next release exactly once
        B.spawn("owner", "owner_control.py", ["serve", "--root", srvB, "--public", pubB, "--guard", guard2, "--viewer-url", "http://127.0.0.1:9/#/watch", "--run", RUN_LABEL])
        portB = None
        for _ in range(60):
            m = re.search(r"listening on 127\.0\.0\.1:(\d+)", (hostB / "owner.log").read_text())
            if m:
                portB = int(m.group(1))
                break
            time.sleep(0.5)
        s_, body_ = http_json(portB, "GET", "/api/status", tokenB)
        s403, _ = http_json(portB, "POST", "/api/resume", tokenB, {"after_seq": body_.get("seq")})
        rep.step("the owner page cannot lift the restored (operator) pause", s403 == 403, s403)
        histB = run / "publication_history_restored.jsonl"
        hB = PublicationHistory(pubB, histB, "restored", pos_fn=lambda: status(B, srvB).get("position_now"))
        hB.start()
        time.sleep(2)
        B.call("broadcast_run.py", ["resume", "--root", srvB, "--guard", guard2])
        t_res = time.time()
        got2 = wait_for(lambda: (lambda r: r if r and r != rel1 else None)(public_release(pubB)), int(pos_loss - pos_cut) + 900, 3)
        rep.step("AUTHORIZED RESUME: the next release is published, and it is the release the lost host published", got2 == rel2, "%s vs lost host %s after %.0f s" % (got2, rel2, time.time() - t_res))
        wait_for(lambda: (status(B, srvB).get("position_now") or 0) >= pos_loss - 1.0, 900, 10)        # to the position the original had when it was lost
        time.sleep(3)
        rep.facts["restored_catch_up_seconds"] = round(time.time() - t_res, 1)
        hB.stop()
        time.sleep(1.5)
        dirsB = [d for d in release_dirs(pubB) if rel2 in d]
        d_eq = bool(dirsB) and tree_digest(str(pubB / dirsB[0]))[0] == ref["release_2_digest"]
        rep.step("the next release is on air once, its directory is unique, latest.json names it, and its tree is byte-identical to the original's", len(dirsB) == 1 and public_release(pubB) == rel2 and d_eq, "%s; digest equal: %s" % (dirsB, d_eq))
        # same-host continuation control: the original's own record at matching positions, plus independent checks against the package's build record
        ids_B = playback_ids(pubB)
        ids_ref = ref.get("playback_ids", [])
        rep.step("PLAYBACK ids and count equal the original's at the matching position (same-host continuation control)", ids_B == ids_ref and len(ids_ref) >= 1, "%d entries (original %d)" % (len(ids_B), len(ids_ref)))
        pd_B = tree_digest(str(pubB / "playback"))[0] if (pubB / "playback").exists() else None
        rep.step("the playback folder is byte-identical to the original's (entries and replay files)", pd_B is not None and pd_B == ref.get("playback_digest"), "")
        imm_B = {d: tree_digest(str(pubB / d))[0] for d in release_dirs(pubB)}
        rep.step("every release directory is byte-identical to the original's, and the set of directories is the same", imm_B == ref.get("immutable_digests"), "%d directories" % len(imm_B))
        bld = json.loads((srvB / "store" / "builds.json").read_text())
        idx_B = {g["gid"]: g for g in json.loads((pubB / "playback" / "index.json").read_text()).get("games", [])}
        rel_ok = all(bld["events"][str(int(d.split("/")[-1][1:6]))]["release"] == d.split("/")[-1] for d in release_dirs(pubB) if d.startswith("releases/") and str(int(d.split("/")[-1][1:6])) in bld["events"])
        ent_ok = all(bld["games"].get(g, {}).get("entry") == e for g, e in idx_B.items())
        rep.step("INDEPENDENT CHECK against the package's build record (not the original): every playback entry equals the entry the build recorded for that game, and every release directory carries the name the build recorded", rel_ok and ent_ok and bool(idx_B),
                 "%d entries equal: %s; releases equal: %s" % (len(idx_B), ent_ok, rel_ok))
        cut_release_rec = rel1                                   # the release the cut recorded (CUT.json), not read from either history
        expected_next_rec = expected_next_from_sequence(package_release_sequence(package), cut_release_rec)    # the package's plan and build record (multi-event blocks included), read in memory
        histB_recs = history_facts(histB)
        histA_recs = history_facts(run / "publication_history_original.jsonl")
        probB = publication_problems(histB_recs)
        rep.facts["restored_publication_history"] = {"records": len(histB_recs), "problems": probB}
        newA = [g for g in new_ids_in_order(histA_recs) if g not in pb_cut]
        newB = [g for g in new_ids_in_order(histB_recs) if g not in pb_cut]
        relsA = [r["release"] for r in histA_recs if r["release"]]
        relsB = [r["release"] for r in histB_recs if r["release"]]
        rep.step("PUBLICATION HISTORY of the restored host: every release on air once, every playback id once and never withdrawn, each release directory created once; the new entries and releases after the cut are exactly the original's, in the same order",
                 not probB and newA == newB and len(newB) == len(set(newB)) and not release_order_problems(histB_recs, cut_release_rec, expected_next_rec) and not release_order_problems(histA_recs, cut_release_rec, expected_next_rec, original=True) and distinct_releases(relsB) == distinct_releases(relsA)[distinct_releases(relsA).index(cut_release_rec):],
                 "%d new entries; problems %s" % (len(newB), probB[:3]))
        B.call("broadcast_run.py", ["pause", "--root", srvB])
        time.sleep(3)
        gids = [gm["gid"] for w in json.loads((pubB / "broadcast" / "schedule.json").read_text()).get("windows", []) for gm in w["games"]]
        mark3 = {"v": 1, "run": RUN_LABEL, "gid": gids[0], "play": 1, "pos": round(status(B, srvB).get("position_now") or 0.0, 3), "mode": "held", "surface": "2d", "id": "sr" + secrets.token_hex(8)}
        n3, nb3 = http_json(portB, "POST", "/api/notes", tokenB, {"mark": mark3, "category": "other", "text": "same-run rehearsal note 3 (after the restore)", "corrects": None})
        rep.step("a new note continues the restored chain (sequence %d, contiguous), distinct from the lost post-cut note's id" % (n_cut + 1), n3 == 200 and nb3.get("seq") == n_cut + 1 and HC.notes_facts(str(srvB / "store"))["contiguous"], "%s %s" % (n3, nb3))
        wl = [json.loads(l) for l in (hostB / "watch.jsonl").read_text().splitlines() if l.strip().startswith("{")]
        viol = sorted({w["violation"] for w in wl if "violation" in w})
        rep.step("the new monitor ran throughout with heartbeats and no violation", sum(1 for w in wl if "heartbeat" in w) >= 3 and not viol, "violations %s" % viol)
        evB2 = run / "evidence_of_host_B"
        evB2.mkdir(exist_ok=True)
        for name in ("watch.jsonl", "owner.log", "daemon.log", "monitor.log"):
            if (hostB / name).exists():
                shutil.copyfile(hostB / name, evB2 / name)
        B.stop_all()

    finally:
        if B:
            B.stop_all()
    return B


def finish(rep, run, a, A, B, OFF):
    if SAMPLER:
        SAMPLER.sample()
        rep.facts["observed_minimum_free_space"] = SAMPLER.min
    ok = all(s["ok"] for s in rep.steps)
    doc = {"ok": ok, "facts": rep.facts, "steps": rep.steps, "finished": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    Path(run, "report.json").write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    print("\n%s: %d of %d steps passed; report %s" % ("ALL PASS" if ok else "NOT ALL PASSED", sum(s["ok"] for s in rep.steps), len(rep.steps), Path(run) / "report.json"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

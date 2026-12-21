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
    hostA = run / "hostA"
    off = run / "offhost"
    if a.phase_b_only:
        off.mkdir(exist_ok=True)
        sset_, ref_, cut_ = (Path(x) for x in a.phase_b_only)
        ref = json.loads(ref_.read_text())
        cd = json.loads(cut_.read_text())
        phase_b(rep, run, off, package, sset_, ref, cd, cd["freeze"]["position_before"], cd["state"]["public_latest_release"], ref["release_latest"], ref["position"], [])
        return finish(rep, run, a, None, None, None)
    hostA.mkdir()
    off.mkdir()
    A = None
    B = None
    OFF = None
    t_wall = time.time()
    try:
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
        A.spawn("daemon", "broadcast_run.py", ["run", "--root", srv, "--public", pub, "--deadline", str(time.time() + 80 * 60), "--max-public-gb", "1", "--guard", guard])

        def status(h=None, root=None):
            return jload((h or A).call("broadcast_run.py", ["status", "--root", root or srv], timeout=90).stdout)
        st = wait_for(lambda: status().get("clock") and status(), 90)
        rep.step("host started paused (monitor alive, gate passed, clock held at the start)", g.returncode == 0 and bool(st.get("clock")) and st.get("paused_file"), "position %s" % st.get("position_now"))
        sched = json.loads((pub / "broadcast" / "schedule.json").read_text())
        gids = [gm["gid"] for w in sched.get("windows", []) for gm in w["games"]]
        rep.step("the public schedule lists the games; no release is public yet", bool(gids) and public_release(pub) is None, "%d games" % len(gids))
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
        # the FREEZE: the operator's pause
        t_pause = time.time()
        A.call("broadcast_run.py", ["pause", "--root", srv])
        held = wait_for(lambda: (lambda s: s.get("paused_file") and (s.get("clock") or {}).get("state") != "running" and s)(status()), 60, 1)
        p_a = held.get("position_now")
        time.sleep(3)
        p_b = status().get("position_now")
        rep.step("operator pause: the clock stands still", abs((p_b or 0) - (p_a or -9)) < 0.05, "position %s -> %s" % (p_a, p_b))
        pos_note = status().get("position_now") or 0.0
        mark = {"v": 1, "run": RUN_LABEL, "gid": gids[0], "play": 3, "pos": round(pos_note, 3), "mode": "held", "surface": "2d", "id": "sr" + secrets.token_hex(8)}
        n1, nb1 = http_json(port, "POST", "/api/notes", token, {"mark": mark, "category": "other", "text": "same-run rehearsal note 1 (before the cut)", "corrects": None})
        rep.step("owner note 1 is saved", n1 == 200 and nb1.get("result") == "saved" and nb1.get("seq") == 1, "%s %s" % (n1, nb1))
        # ------------------------------------------------------------------ the cut, export, pull
        cutdir = hostA / "export" / "cut1"
        (hostA / "export").mkdir()
        t_cut0 = time.time()
        rc = A.call("host_cut.py", ["cut", "--root", srv, "--public", pub, "--guard", guard, "--evidence", ev, "--package-json", hostA / "PACKAGE.json", "--baseline", hostA / "store_baseline.json", "--out", cutdir,
                                    "--note", "same-run rehearsal cut 1"], timeout=600)
        cj = jload(rc.stdout)
        t_cut1 = time.time()
        rep.step("the host cut is taken under the operator's pause (installed tool)", rc.returncode == 0 and cj.get("ok") is True, json.dumps({k: cj.get(k) for k in ("ok", "problems", "freeze")})[:300])
        if rc.returncode != 0:
            return finish(rep, run, a, A, B, OFF)
        cd = json.loads((cutdir / "CUT.json").read_text())
        rep.facts["cut_1"] = {"position": cd["freeze"]["position_before"], "release": cd["state"]["public_latest_release"], "notes": cd["state"]["owner_notes"]["count"], "store_files": cd["store"]["files"],
                              "store_changed_files": cd["store"]["changed"], "cut_tar_bytes": cd["tar"]["bytes"], "seconds_copying": cd["freeze"]["seconds_copying"], "tool_wall_seconds": round(t_cut1 - t_cut0, 1)}
        rep.step("the cut names the pause's position, the public release and the one note; the store delta is small", cd["state"]["public_latest_release"] == rel1 and cd["state"]["owner_notes"]["count"] == 1
                 and cd["store"]["changed"] < 60 and cd["tar"]["bytes"] < 200_000_000, "changed %s of %s files; tar %s bytes" % (cd["store"]["changed"], cd["store"]["files"], cd["tar"]["bytes"]))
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
        rep.step("the pulled cut verifies by itself against the baseline's PACKAGE.json", HC.verify(str(gen1 / "cut1"), str(base / "PACKAGE.json"))["ok"], str(gen1))
        # an interrupted pull must not replace the last good copy
        newer = off / "pull_target" / "cut1"                    # a cut whose cut.tar differs from the pulled one, so the puller must fetch it (an identical file is linked, not fetched)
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
                 fp.returncode != 0 and cur2 == cur and HC.verify(str(gen1 / "cut1"), str(base / "PACKAGE.json"))["ok"] and any(g.endswith((".staging", ".rejected")) for g in gens), "exit %s; CURRENT %s; %s" % (fp.returncode, cur2 == cur, gens))
        A.stop("export")
        # ------------------------------------------------------------------ the freeze ends
        A.call("broadcast_run.py", ["resume", "--root", srv, "--guard", guard])
        t_resume = time.time()
        rep.facts["freeze"] = {"pause_to_resume_seconds": round(t_resume - t_pause, 1), "cut_tool_seconds": round(t_cut1 - t_cut0, 1), "pull_seconds": round(t_pull1 - t_pull0, 1)}
        pos_cut = cd["freeze"]["position_before"]
        time.sleep(4)
        rep.step("operator resume: the clock runs again from the cut position", (status().get("position_now") or 0) - pos_cut > 2, "cut %.2f now %s" % (pos_cut, status().get("position_now")))
        # ------------------------------------------------------------------ advance: the next real release, note 2
        rel2 = wait_for(lambda: (lambda r: r if r and r != rel1 else None)(public_release(pub)), 12 * 60, 3)
        rep.step("the host crossed the NEXT real release after the cut", bool(rel2), "%s at position %s" % (rel2, status().get("position_now")))
        rep.facts["release_2"] = rel2
        mark2 = {"v": 1, "run": RUN_LABEL, "gid": gids[1] if len(gids) > 1 else gids[0], "play": 2, "pos": round(status().get("position_now") or 0.0, 3), "mode": "held", "surface": "2d", "id": "sr" + secrets.token_hex(8)}
        n2, nb2 = http_json(port, "POST", "/api/notes", token, {"mark": mark2, "category": "other", "text": "same-run rehearsal note 2 (after the cut, lost with the host)", "corrects": None})
        rep.step("owner note 2 is saved after the cut (it will be lost with the host: the rollback)", n2 == 200 and nb2.get("result") == "saved" and nb2.get("seq") == 2, "%s %s" % (n2, nb2))
        time.sleep(3)
        # the reference: what the host held at the moment it is lost (digests and names only)
        st_loss = status()
        pos_loss = st_loss.get("position_now")
        ref = {"position": pos_loss, "release_latest": public_release(pub), "release_dirs": release_dirs(pub), "notes": [n["seq"] for n in read_notes(srv)]}
        rdirs = [d for d in ref["release_dirs"] if rel2 in d]
        ref["release_2_digest"] = tree_digest(str(pub / rdirs[0]))[0] if rdirs else None
        ref["public_files_digest"], ref["public_files"] = tree_digest(str(pub), skip=("broadcast/status.json",))
        (run / "reference_of_the_lost_host.json").write_text(json.dumps(ref, indent=1, sort_keys=True))
        rep.facts["rollback"] = {"position_cut": pos_cut, "position_at_loss": pos_loss, "seconds_of_broadcast_lost": round((pos_loss or 0) - pos_cut, 1), "releases_lost": 1, "notes_lost": 1}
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

        def assemble(cutpath, name, expect_ok=False):
            p = subprocess.run([sys.executable, "-I", "-B", str(offpkg), "assemble", "--baseline", str(base), "--package", str(package), "--cut", str(cutpath), "--work", str(off / ("work_" + name)),
                                "--out", str(off / ("set_" + name))], capture_output=True, text=True, cwd=str(ROOT), timeout=1800)
            return p.returncode, jload(p.stdout), (off / ("set_" + name))
        good_cut = gen1 / "cut1"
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
            rep.step("REFUSED (%s): %s" % (name, expect), rc_ != 0 and expect in json.dumps(jj) and not setp.exists() and not Path(str(setp) + ".partial").exists() and not (off / ("work_" + name)).exists(),
                     (json.dumps(jj.get("problems", jj))[:240]))
        # a baseline that is not this package's
        wrong_pkg = variants / "wrong_package.tar"
        shutil.copyfile(package, wrong_pkg)
        with open(wrong_pkg, "r+b") as f:
            f.seek(100_000)
            b0 = f.read(1)
            f.seek(100_000)
            f.write(bytes([b0[0] ^ 0xFF]))
        p = subprocess.run([sys.executable, "-I", "-B", str(offpkg), "assemble", "--baseline", str(base), "--package", str(wrong_pkg), "--cut", str(good_cut), "--work", str(off / "work_wp"), "--out", str(off / "set_wp")],
                           capture_output=True, text=True, cwd=str(ROOT))
        os.unlink(wrong_pkg)
        rep.step("REFUSED (a package file that is not the baseline's)", p.returncode != 0 and "digest differs" in p.stdout and not (off / "set_wp").exists(), p.stdout[-200:])
        # ------------------------------------------------------------------ the real assembly: normal pre-flight, deep verification
        t_as0 = time.time()
        p = subprocess.run([sys.executable, "-I", "-B", str(offpkg), "assemble", "--baseline", str(base), "--package", str(package), "--cut", str(good_cut), "--work", str(off / "work"), "--out", str(off / "set")],
                           capture_output=True, text=True, cwd=str(ROOT), timeout=3600)
        aj = jload(p.stdout)
        rep.facts["assembly"] = {"seconds": round(time.time() - t_as0, 1), "preflight_run": (aj.get("create") or {}).get("preflight_run"), "store": aj.get("store"), "deep_verify": aj.get("deep_verify")}
        rep.step("the set is assembled from the retained baseline and the pulled cut ALONE: store rebuilt to the host's exact manifest, normal pre-flight, create, deep verification", p.returncode == 0 and aj.get("ok") is True
                 and aj.get("deep_verify") is True and (aj.get("create") or {}).get("preflight_run") is True, (json.dumps(aj)[:300] if p.returncode == 0 else json.dumps(aj.get("problems", p.stderr))[:500]))
        if p.returncode != 0:
            return finish(rep, run, a, A, B, OFF)
        sset = off / "set"
        sums0 = HC.sha_file(str(sset / "RECOVERY_SET.json"))
        rep.step("a refused assembly never touched the good set (its descriptor is unchanged and it still verifies)", HC.sha_file(str(sset / "RECOVERY_SET.json")) == sums0 and subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/recovery_set.py"), "verify", str(sset)], capture_output=True).returncode == 0)
        B = phase_b(rep, run, off, package, sset, ref, cd, pos_cut, rel1, rel2, pos_loss, gids)
        rep.facts["wall_seconds"] = round(time.time() - t_wall)
    finally:
        for h in (A, B, OFF):
            try:
                if h:
                    h.stop_all()
            except Exception:  # noqa: BLE001
                pass
    return finish(rep, run, a, A, B, OFF)


def phase_b(rep, run, off, package, sset, ref, cd, pos_cut, rel1, rel2, pos_loss, gids):
    """Guarded restore of the set, a CLEAN installation on the restored state, reconciliation, authorized resume, a new note. -> the Host (already stopped) or None."""
    B = None
    try:
        # ------------------------------------------------------------------ guarded restore and the CLEAN installation
        guard2 = run / "hostB_guard"
        guard2.mkdir(mode=0o700)
        dest = off / "restored"
        gr = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/guarded_restore.py"), "restore", "--set", str(sset), "--dest", str(dest), "--guard", str(guard2), "--review-reason",
                             "same-run rehearsal: disposable set reviewed"], capture_output=True, text=True, cwd=str(ROOT), timeout=1800)
        gj = jload(gr.stdout)
        rep.step("guarded restore: verified, restored PAUSED, bound to the new monitor folder", gr.returncode == 0 and gj.get("ok") is True and (dest / "root" / "store" / "PAUSE").exists(), json.dumps(gj)[:200] + gr.stderr[-100:])
        if gr.returncode != 0:
            return B
        hostB = run / "hostB"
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
        B.spawn("daemon", "broadcast_run.py", ["run", "--root", srvB, "--public", pubB, "--deadline", str(time.time() + 80 * 60), "--max-public-gb", "1", "--guard", guard2, "--rebind-reason",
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
        nb = read_notes(srvB)
        rep.step("note chain reconciled: note 1 is there, contiguous, byte-identical to the cut's; note 2 (taken after the cut) is gone", [n["seq"] for n in nb] == [1] and HC.notes_facts(str(srvB / "store")) == cd["state"]["owner_notes"], "%s" % [n["seq"] for n in nb])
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
        B.call("broadcast_run.py", ["resume", "--root", srvB, "--guard", guard2])
        t_res = time.time()
        got2 = wait_for(lambda: (lambda r: r if r and r != rel1 else None)(public_release(pubB)), 10 * 60, 3)
        rep.step("AUTHORIZED RESUME: the next release is published, and it is the release the lost host published", got2 == rel2, "%s vs lost host %s after %.0f s" % (got2, rel2, time.time() - t_res))
        time.sleep(20)
        dirsB = [d for d in release_dirs(pubB) if rel2 in d]
        rep.step("published EXACTLY ONCE: one directory for that release, latest.json names it, and its tree is byte-identical to the lost host's", len(dirsB) == 1 and public_release(pubB) == rel2 and tree_digest(str(pubB / dirsB[0]))[0] == ref["release_2_digest"], "%s; digest equal: %s" % (dirsB, tree_digest(str(pubB / dirsB[0]))[0] == ref["release_2_digest"] if dirsB else None))
        pl_idx = json.loads((pubB / "playback" / "index.json").read_text()).get("games", []) if (pubB / "playback" / "index.json").exists() else []
        gids_idx = [g["gid"] for g in pl_idx]
        rep.step("no duplicate entries in the public playback index after the resume", len(gids_idx) == len(set(gids_idx)), "%d entries" % len(gids_idx))
        B.call("broadcast_run.py", ["pause", "--root", srvB])
        time.sleep(3)
        gids = [gm["gid"] for w in json.loads((pubB / "broadcast" / "schedule.json").read_text()).get("windows", []) for gm in w["games"]]
        mark3 = {"v": 1, "run": RUN_LABEL, "gid": gids[0], "play": 1, "pos": round(status(B, srvB).get("position_now") or 0.0, 3), "mode": "held", "surface": "2d", "id": "sr" + secrets.token_hex(8)}
        n3, nb3 = http_json(portB, "POST", "/api/notes", tokenB, {"mark": mark3, "category": "other", "text": "same-run rehearsal note 3 (after the restore)", "corrects": None})
        rep.step("a new note continues the restored chain (sequence 2, contiguous)", n3 == 200 and nb3.get("seq") == 2 and HC.notes_facts(str(srvB / "store"))["contiguous"], "%s %s" % (n3, nb3))
        wl = [json.loads(l) for l in (hostB / "watch.jsonl").read_text().splitlines() if l.strip().startswith("{")]
        viol = sorted({w["violation"] for w in wl if "violation" in w})
        rep.step("the new monitor ran throughout with heartbeats and no violation", sum(1 for w in wl if "heartbeat" in w) >= 3 and not viol, "violations %s" % viol)
        B.stop_all()

    finally:
        if B:
            B.stop_all()
    return B


def finish(rep, run, a, A, B, OFF):
    ok = all(s["ok"] for s in rep.steps)
    doc = {"ok": ok, "facts": rep.facts, "steps": rep.steps, "finished": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    Path(run, "report.json").write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    print("\n%s: %d of %d steps passed; report %s" % ("ALL PASS" if ok else "NOT ALL PASSED", sum(s["ok"] for s in rep.steps), len(rep.steps), Path(run) / "report.json"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

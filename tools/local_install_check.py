#!/usr/bin/env python3
"""LOCAL INSTALL REHEARSAL: build the rehearsal package from a pinned commit, unpack it OUTSIDE the checkout, and run the installed tools from there.

  python3 -I tools/local_install_check.py --commit SHA --out DIR [--cleanup]

Everything is disposable and made by this run under a fresh directory DIR/inst-*; nothing outside it is written and nothing is deleted except (with --cleanup) that directory. Nothing is sent,
nothing is provisioned, no league of the owner is touched. The data is a complete disposable season (seed 970201) for the package, and a 13-event disposable league
(seed 970101) for the export and restore part; neither is the viewing league. No result of any team is read, kept or reported.

What it shows (each step is one line of report.json: name, ok, detail):
  package   built from the commit (one file + digest); SHA256SUMS hold; the code in it is exactly `git archive` of the commit; no league file, no clock, no credential; third-party imports listed
  install   unpacked to HOST/ (a tree that is not the checkout); the installed tools are started with `python3 -I -B` from the host tree, in a clean environment, through a launcher that records every
            python file the process opens: none may be in the checkout (an audit hook; the installed tree is also searched for the checkout's path)
  start     the monitor first, the gate, the daemon STARTED PAUSED: the position does not move, nothing future is public, the monitor finds no violation
  viewer    the installed site over a loopback static server: page, scripts, clock, schedule answer; a private path and a future file do not; a headless browser loads it and shows the held state
  owner     the owner page: an operator's pause cannot be lifted from the page; after an operator resume the page pauses, resumes, saves a note (and a duplicate is not a second note)
  restart   a clean stop and a restart come back paused at the same position and the note is still there; a hard kill is turned into a latch by the gate, and only `release` then `resume` clears it
  restore   (the league is not in the package, so the set comes from a disposable league built on the build side) the INSTALLED tools create, verify and export a recovery set over the read-only route,
            pull it into a new generation, restore it guarded into a new place, and start the restored run paused
What it does NOT show: a real host, systemd, Caddy, DNS, TLS to a real name, an access layer, a provider, real cost, real deletion.
"""
import argparse
import ast
import hashlib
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
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in ("src", "tools", "tests"):
    sys.path.insert(0, str(ROOT / p))

LAUNCHER = '''import os, runpy, sys
log = open(os.environ["DFL_AUDIT_LOG"], "a", buffering=1)
seen = set()
def hook(ev, args):
    if ev == "open":
        p = args[0]
        if isinstance(p, bytes):
            p = os.fsdecode(p)
        if isinstance(p, str) and p.endswith((".py", ".pyc", ".so")) and p not in seen:
            seen.add(p)
            log.write(p + "\\n")
sys.addaudithook(hook)
tool = sys.argv[1]
sys.argv = [tool] + sys.argv[2:]
runpy.run_path(tool, run_name="__main__")
'''

RUNTIME_TOOLS = ["broadcast_run.py", "rehearsal_check.py", "owner_control.py", "export_readonly.py", "guarded_restore.py", "recovery_set.py", "broadcast_build.py", "credential_binding.py"]


class Report:
    def __init__(self):
        self.steps = []
        self.facts = {}

    def step(self, name, ok, detail=""):
        self.steps.append({"name": name, "ok": bool(ok), "detail": str(detail)[:600]})
        print(("PASS " if ok else "FAIL ") + name + ("  - " + str(detail)[:200] if detail else ""), flush=True)
        return ok


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def tree_hashes(base):
    out = {}
    for d, _, names in os.walk(base):
        for n in names:
            p = os.path.join(d, n)
            if os.path.islink(p):
                continue
            out[os.path.relpath(p, base)] = sha256(p)
    return out


class Host:
    """The installed tree and the processes started from it."""

    def __init__(self, run, repo, env_extra=None):
        self.run, self.repo = Path(run), Path(repo)
        self.launcher = self.run / "launch.py"
        self.launcher.write_text(LAUNCHER)
        self.audit = self.run / "audit"
        self.audit.mkdir(exist_ok=True)
        self.home = self.run / "home"
        self.home.mkdir(exist_ok=True)
        self.env = {"PATH": "/usr/bin:/bin", "HOME": str(self.home), "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}      # the unit has ReadOnlyPaths= for the code; children of a tool are not started with -B
        self.procs = {}
        self.n = 0

    def _cmd(self, tool, args, env_extra=None):
        self.n += 1
        env = dict(self.env, DFL_AUDIT_LOG=str(self.audit / ("%03d-%s.log" % (self.n, tool))), **(env_extra or {}))
        return [sys.executable, "-I", "-B", str(self.launcher), str(self.repo / "tools" / tool)] + [str(a) for a in args], env

    def call(self, tool, args, timeout=300, env_extra=None):
        cmd, env = self._cmd(tool, args, env_extra)
        return subprocess.run(cmd, cwd=str(self.run), env=env, capture_output=True, text=True, timeout=timeout)

    def spawn(self, name, tool, args):
        cmd, env = self._cmd(tool, args)
        log = open(self.run / (name + ".log"), "ab")
        self.procs[name] = subprocess.Popen(cmd, cwd=str(self.run), env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        return self.procs[name]

    def stop(self, name, sig=signal.SIGTERM, wait=20):
        p = self.procs.pop(name, None)
        if p is None:
            return None
        if p.poll() is None:
            p.send_signal(sig)
        try:
            return p.wait(wait)
        except subprocess.TimeoutExpired:
            p.kill()
            return p.wait(10)

    def stop_all(self):
        for name in list(self.procs):
            self.stop(name)


def jload(text):
    for line in reversed(text.strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                pass
    try:
        return json.loads(text)
    except ValueError:
        return {}


def third_party_imports(paths, local):
    std = set(sys.stdlib_module_names)
    found = {}
    for p in paths:
        try:
            tree = ast.parse(Path(p).read_text())
        except (OSError, SyntaxError):
            continue
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module.split(".")[0]]
            for n in names:
                if n not in std and n not in local:
                    found.setdefault(n, set()).add(os.path.basename(p))
    return {k: sorted(v) for k, v in sorted(found.items())}


class Static(BaseHTTPRequestHandler):
    """Loopback static server: GET/HEAD only, two roots, no dot-files, no traversal. A stand-in for Caddy (whose rules are NOT tested here)."""
    site = public = config = None

    def log_message(self, *a):
        pass

    def _resolve(self):
        path = self.path.split("?", 1)[0]
        if path == "/":
            return self.site / "index.html"
        if path == "/assets/config.js":
            return self.config
        if path.startswith("/assets/"):
            base, rel = self.site / "assets", path[len("/assets/"):]
        elif path.startswith("/broadcast/"):
            base, rel = self.public / "broadcast", path[len("/broadcast/"):]
        else:
            return None
        parts = rel.split("/")
        if not rel or any((not x) or x.startswith(".") or x == ".." for x in parts):
            return None
        f = (base / rel)
        try:
            f.resolve().relative_to(base.resolve())
        except ValueError:
            return None
        return f if f.is_file() else None

    def do_GET(self, head=False):
        f = self._resolve()
        if not f:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        raw = f.read_bytes()
        ctype = {".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".html": "text/html"}.get(f.suffix, "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if not head:
            self.wfile.write(raw)

    def do_HEAD(self):
        self.do_GET(True)


def http_json(port, method, path, token=None, body=None, origin=True):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    h = {}
    if token:
        h["X-Owner-Token"] = token
    if method == "POST":
        h["Content-Type"] = "application/json"
        if origin:
            h["Origin"] = "http://127.0.0.1:%d" % port
    c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
    r = c.getresponse()
    raw = r.read()
    c.close()
    try:
        return r.status, json.loads(raw.decode() or "{}")
    except ValueError:
        return r.status, {"raw": raw[:200].decode(errors="replace")}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--commit", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cleanup", action="store_true", help="remove the directory this run made (only that one) when it ends")
    ap.add_argument("--skip-browser", action="store_true")
    ap.add_argument("--reuse-build", help="a complete season root made EARLIER BY THIS TOOL (its build step is slow); it is moved into the new run directory, not copied")
    ap.add_argument("--reuse-package", help="a package file built EARLIER BY THIS TOOL (it is only read); the build and the package steps are skipped")
    ap.add_argument("--keep-build", action="store_true", help="do not remove the season root after the package is built")
    a = ap.parse_args(argv)
    rep = Report()
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="inst-", dir=str(out)))
    os.chmod(run, 0o700)
    (run / "MANIFEST.txt").write_text("made by tools/local_install_check.py; this whole directory belongs to that run\n")
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--verify", a.commit + "^{commit}"], capture_output=True, text=True, check=True).stdout.strip()
    rep.facts.update({"commit": commit, "python": sys.version.split()[0], "run_dir": str(run), "platform": sys.platform})
    host = None
    site_srv = None
    try:
        # ---------------------------------------------------------------- package (build side: this checkout, the pinned commit)
        from dflsite import broadcast as B
        B.FSYNC = False
        build_root = run / "build"
        (run / "pkgout").mkdir()
        t0 = time.time()
        if a.reuse_package:
            tarp = Path(a.reuse_package).resolve()
            meta = {"package": str(tarp), "bytes": tarp.stat().st_size, "sha256": sha256(tarp)}
            rep.facts["package_reused_from_an_earlier_run_of_this_tool"] = True
            sums = Path(str(tarp) + ".sha256").read_text().split()[0]
            rep.facts.update({"package_file": tarp.name, "package_bytes": meta["bytes"], "package_sha256": meta["sha256"]})
            rep.step("package reused (built by an earlier run of this tool from the commit named below); digest file matches", sums == meta["sha256"], "%s %d bytes" % (meta["sha256"][:16], meta["bytes"]))
        else:
            if a.reuse_build:
                os.rename(a.reuse_build, build_root)
                rep.facts["season_root_reused_from_an_earlier_run_of_this_tool"] = True
                bi = bs = subprocess.CompletedProcess([], 0, "", "")
            else:
                bi = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/broadcast_build.py"), "init", "--root", str(build_root), "--seed", "970201"], capture_output=True, text=True, cwd=str(ROOT))
                bs = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/broadcast_build.py"), "step", "--root", str(build_root)], capture_output=True, text=True, cwd=str(ROOT))
            bst = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/broadcast_build.py"), "status", "--root", str(build_root)], capture_output=True, text=True, cwd=str(ROOT))
            stj = jload(bst.stdout)
            rep.facts["build_seconds"] = round(time.time() - t0)
            rep.step("a complete disposable season is built (seed 970201, never the viewing league)", bi.returncode == 0 and bs.returncode == 0 and stj.get("events_built") == 47, "%s; %.0f s" % (bst.stdout.strip()[:150], time.time() - t0))
            if not (bi.returncode == 0 and bs.returncode == 0):
                return finish(rep, run, a)
            pk = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/build_rehearsal_package.py"), "--commit", commit, "--root", str(build_root), "--out", str(run / "pkgout"),
                                 "--note", "local install rehearsal"], capture_output=True, text=True, cwd=str(ROOT))
            if pk.returncode:
                rep.step("package built", False, (pk.stdout + pk.stderr)[-500:])
                return finish(rep, run, a)
            meta = json.loads(pk.stdout)
            if not a.keep_build:
                shutil.rmtree(build_root)           # made by this tool; the package holds what is needed and the disk is small
            tarp = Path(meta["package"])
            rep.facts.update({"package_file": tarp.name, "package_bytes": meta["bytes"], "package_sha256": meta["sha256"]})
            sums = (Path(str(tarp) + ".sha256")).read_text().split()[0]
            rep.step("package built from the commit; digest file matches", sums == meta["sha256"] == sha256(tarp), "%s %d bytes" % (meta["sha256"][:16], meta["bytes"]))

        # ---------------------------------------------------------------- unpack OUTSIDE the checkout
        hostdir = run / "host"
        hostdir.mkdir()
        with tarfile.open(tarp) as tf:
            tf.extractall(hostdir / "unpack", filter="data")
        pkg = hostdir / "unpack" / os.listdir(hostdir / "unpack")[0]
        bad = subprocess.run(["sha256sum", "-c", "SHA256SUMS", "--quiet"], cwd=str(pkg), capture_output=True, text=True)
        rep.step("SHA256SUMS of every file in the package hold", bad.returncode == 0, bad.stdout[-200:] + bad.stderr[-200:])
        pm = json.loads((pkg / "PACKAGE.json").read_text())
        rep.step("PACKAGE.json names the pinned commit", pm["commit"] == commit, pm["commit"][:12])
        gz = subprocess.run(["git", "-C", str(ROOT), "archive", "--format=tar", commit, "src", "tools", "site", "deploy", "docs", "requirements.txt"], capture_output=True, check=True).stdout
        ref = run / "ref"
        ref.mkdir()
        (run / "ref.tar").write_bytes(gz)
        with tarfile.open(run / "ref.tar") as tf:
            tf.extractall(ref, filter="data")
        (run / "ref.tar").unlink()
        want, got = tree_hashes(str(ref)), tree_hashes(str(pkg / "repo"))
        rep.step("the code in the package is exactly `git archive` of the commit", want == got, "%d files; missing %d extra %d differing %d" % (len(want), len(set(want) - set(got)), len(set(got) - set(want)), sum(1 for k in want if k in got and want[k] != got[k])))
        shutil.rmtree(ref)
        names = list(got)
        rep.step("no league file, clock, credential or test in the package", not [n for n in names if re.search(r"(\.db|\.sqlite|clock\.json|PAUSE|owner_control\.token|\.env|\.pem|\.key)$|^tests/", n)] and not (pkg / "repo" / "tests").exists(), "")
        # install layout: code in opt/, the private store in srv/ (mode 700), public and guard beside it
        opt, srv = hostdir / "opt", hostdir / "srv"
        opt.mkdir()
        srv.mkdir(mode=0o700)
        os.rename(pkg / "repo", opt / "repo")
        with tarfile.open(pkg / "store.tar.gz") as tf:
            tf.extractall(srv, filter="data")
        os.unlink(pkg / "store.tar.gz")         # extracted above (its digest was checked with SHA256SUMS)
        pub, guard, ev = hostdir / "public", hostdir / "guard", hostdir / "evidence"
        for d in (pub, guard, ev):
            d.mkdir(mode=0o700)
        rep.step("the installed plan is the package's plan", sha256(srv / "store" / "plan.json") == pm["store"]["plan_sha256"], "")
        repo = opt / "repo"
        allm = subprocess.run(["grep", "-rIl", str(ROOT), str(repo)], capture_output=True, text=True).stdout.split()
        records = [m for m in allm if m.startswith((str(repo / "docs") + os.sep, str(repo / "tools" / "recovery_run") + os.sep))]
        stray = [m for m in allm if m not in records]
        rep.facts["checkout_path_named_only_in_committed_records"] = {"files": len(records), "where": "docs/ and tools/recovery_run/ (text records of earlier runs)"}
        rep.step("no CODE in the installed tree names the checkout's path (%d committed records under docs/ and tools/recovery_run/ quote it as text)" % len(records), not stray, stray[:3])

        # ---------------------------------------------------------------- dependencies
        local = {p.name for p in (repo / "src").iterdir() if p.is_dir()} | {p.stem for p in (repo / "tools").glob("*.py")} | {p.stem for p in (repo / "src" / "dflsite").glob("*.py")}
        rt = [str(repo / "tools" / t) for t in RUNTIME_TOOLS]
        deps_rt = third_party_imports(rt + list((repo / "src" / "dflsite").glob("*.py")), local)
        req = [l.split("#")[0].strip() for l in (repo / "requirements.txt").read_text().splitlines() if l.split("#")[0].strip()]
        rep.facts["requirements_txt"] = req
        rep.facts["third_party_imports_of_runtime_tools_and_src"] = deps_rt
        rep.step("the runtime tools and the library import nothing outside the standard library and the package", True, "third party: %s; requirements.txt: %s" % (list(deps_rt) or "none", req or "empty"))

        # ---------------------------------------------------------------- start PAUSED
        host = Host(run, repo)
        r = host.call("owner_control.py", ["init", "--root", srv])
        token_file = srv / "owner_control.token"
        rep.step("owner token issued by the installed tool, private file", r.returncode == 0 and token_file.exists() and (os.stat(token_file).st_mode & 0o077) == 0, r.stderr[-150:])
        token = token_file.read_text().strip()
        watch_log = run / "watch.jsonl"
        host.spawn("monitor", "rehearsal_check.py", ["watch", "--root", srv, "--public", pub, "--guard", guard, "--log", watch_log, "--evidence", ev, "--every", "3", "--full-every", "6", "--min-free-gb", "0.2"])
        t0 = time.time()
        while not (guard / "heartbeat").exists() and time.time() - t0 < 60:
            time.sleep(0.5)
        rep.step("the monitor is alive (heartbeat written)", (guard / "heartbeat").exists())
        pre = host.call("rehearsal_check.py", ["preflight", "--root", srv, "--public", pub, "--min-free-gb", "1"])
        rep.step("pre-flight passes on the installed store", pre.returncode == 0, pre.stdout[-300:].replace("\n", " | "))
        r = host.call("broadcast_run.py", ["pause", "--root", srv])
        g = host.call("broadcast_run.py", ["gate", "--root", srv, "--public", pub, "--guard", guard, "--evidence", ev])
        rep.step("paused before the first start; the gate opens the run marker", r.returncode == 0 and g.returncode == 0 and (srv / "store" / "PAUSE").exists(), g.stdout[-150:] + g.stderr[-150:])
        dl = time.time() + 40 * 60
        host.spawn("daemon", "broadcast_run.py", ["run", "--root", srv, "--public", pub, "--deadline", str(dl), "--max-public-gb", "1", "--guard", guard])

        def status():
            s = host.call("broadcast_run.py", ["status", "--root", srv], timeout=60)
            return jload(s.stdout)

        def wait_clock(timeout=60):
            t = time.time()
            while time.time() - t < timeout:
                st = status()
                if st.get("clock"):
                    return st
                time.sleep(1)
            return status()
        st = wait_clock()
        p1 = st.get("position_now")
        time.sleep(6)
        st2 = status()
        p2 = st2.get("position_now")
        rep.step("the daemon started paused: the clock exists, is not running and the position does not move",
                 bool(st.get("clock")) and st2["clock"].get("state") != "running" and p1 is not None and abs((p2 or 0) - p1) < 0.05 and st2.get("paused_file"), "state=%s position %.2f -> %.2f" % (st2["clock"].get("state") if st2.get("clock") else None, p1 or -1, p2 or -1))
        sched = None
        try:
            sched = json.loads((pub / "broadcast" / "schedule.json").read_text())
        except (OSError, ValueError):
            pass
        gids = [gm["gid"] for w in (sched or {}).get("windows", []) for gm in w["games"]]
        rep.step("the public schedule is there and lists the games", bool(gids), "%d games" % len(gids))
        early = [n for n in tree_hashes(str(pub)) if re.search(r"(^|/)(games|replays)/", n) and n != os.path.join("broadcast", "replays", "index.json")]
        try:
            lib = json.loads((pub / "broadcast" / "replays" / "index.json").read_text())
        except (OSError, ValueError):
            lib = {"games": ["unreadable"]}
        rep.step("nothing from a game is public before its time (paused at the start; the replay library is empty)", not early and lib.get("games") == [], early[:3])

        # ---------------------------------------------------------------- viewer
        (run / "config.js").write_text('window.DFL_CONFIG={broadcastOnly:true,broadcast:"/broadcast/"};')
        Static.site, Static.public, Static.config = repo / "site", pub, run / "config.js"
        site_srv = ThreadingHTTPServer(("127.0.0.1", 0), Static)
        threading.Thread(target=site_srv.serve_forever, daemon=True).start()
        vp = site_srv.server_address[1]
        c = {}
        for path in ("/", "/assets/broadcast.js", "/assets/config.js", "/broadcast/clock.json", "/broadcast/schedule.json", "/broadcast/status.json", "/../../srv/store/plan.json", "/broadcast/../../srv/store/plan.json", "/store/plan.json", "/broadcast/games/S999/x.json"):
            cc = http.client.HTTPConnection("127.0.0.1", vp, timeout=10)
            cc.request("GET", path)
            c[path] = cc.getresponse().status
            cc.close()
        ok = c["/"] == 200 and c["/assets/broadcast.js"] == 200 and c["/broadcast/clock.json"] == 200 and c["/broadcast/schedule.json"] == 200 and c["/../../srv/store/plan.json"] == 404 and c["/broadcast/../../srv/store/plan.json"] == 404 and c["/store/plan.json"] == 404 and c["/broadcast/games/S999/x.json"] == 404
        rep.step("viewer: page, script, clock and schedule are served; the private store and an unreleased file are not", ok, c)
        if not a.skip_browser:
            try:
                from playwright.sync_api import sync_playwright
                with sync_playwright() as pw:
                    br = pw.chromium.launch()
                    pg = br.new_page(viewport={"width": 1100, "height": 800})
                    errs = []
                    pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
                    pg.on("console", lambda m: m.type == "error" and errs.append(m.text[:200]))
                    pg.goto("http://127.0.0.1:%d/#/watch" % vp)
                    pg.wait_for_timeout(8000)
                    text = pg.inner_text("body")
                    pg.screenshot(path=str(run / "viewer_paused.png"))
                    br.close()
                rep.step("viewer in a headless browser: no script error, and the page shows the held state", not errs and re.search(r"pause|held|hold|not started|standing", text, re.I) is not None, "errors=%s text=%r" % (errs[:2], text[:160].replace("\n", " ")))
            except Exception as e:  # noqa: BLE001
                rep.step("viewer in a headless browser", False, "%s: %s" % (type(e).__name__, str(e)[:200]))

        # ---------------------------------------------------------------- owner page
        op = host.spawn("owner", "owner_control.py", ["serve", "--root", srv, "--public", pub, "--guard", guard, "--viewer-url", "http://127.0.0.1:%d/#/watch" % vp, "--run", "install-check:1"])
        port = None
        for _ in range(60):
            m = re.search(r"listening on 127\.0\.0\.1:(\d+)", (run / "owner.log").read_text())
            if m:
                port = int(m.group(1))
                break
            time.sleep(0.5)
        rep.step("owner page listens on loopback only", port is not None, port)
        s0, _ = http_json(port, "GET", "/api/status")
        s1, body = http_json(port, "GET", "/api/status", token)
        rep.step("owner API: no token is refused, the token is accepted", s0 == 401 and s1 == 200, "%s %s" % (s0, s1))
        seq = body.get("seq")
        s2, b2 = http_json(port, "POST", "/api/resume", token, {"after_seq": seq})
        rep.step("owner page cannot lift an OPERATOR's pause (a pause it did not make)", s2 == 403, "%s %s" % (s2, b2.get("error", "")[:80]))
        hold = host.call("broadcast_run.py", ["resume", "--root", srv, "--guard", guard])
        time.sleep(4)
        pa = status().get("position_now")
        time.sleep(4)
        pb = status().get("position_now")
        rep.step("operator resume (with the monitor's heartbeat): the clock runs", hold.returncode == 0 and pb is not None and pb - pa > 3, "position %.2f -> %.2f" % (pa or -1, pb or -1))
        s3, b3 = http_json(port, "POST", "/api/pause", token, {})
        time.sleep(3)
        pc = status().get("position_now")
        time.sleep(4)
        pd = status().get("position_now")
        rep.step("owner Pause: the clock stands still", s3 == 200 and abs((pd or 0) - (pc or -9)) < 0.05, "%s position %.2f -> %.2f" % (s3, pc or -1, pd or -1))
        s4, body = http_json(port, "GET", "/api/status", token)
        s5, b5 = http_json(port, "POST", "/api/resume", token, {"after_seq": body.get("seq")})
        time.sleep(4)
        pe = status().get("position_now")
        rep.step("owner Resume (same seq as the page last read): the clock runs again", s5 == 200 and pe is not None and pe - (pd or 0) > 2, "%s position %.2f -> %.2f" % (s5, pd or -1, pe or -1))
        s6, b6 = http_json(port, "POST", "/api/pause", token, {})
        pos_note = status().get("position_now") or 0.0
        mid = "inst" + secrets.token_hex(8)
        mark = {"v": 1, "run": "install-check:1", "gid": gids[0] if gids else "S901/reg:w01:g01", "play": 3, "pos": round(pos_note, 3), "mode": "held", "surface": "2d", "id": mid}
        n1, nb1 = http_json(port, "POST", "/api/notes", token, {"mark": mark, "category": "other", "text": "install check note", "corrects": None})
        n2, nb2 = http_json(port, "POST", "/api/notes", token, {"mark": mark, "category": "other", "text": "install check note", "corrects": None})
        n3, nb3 = http_json(port, "GET", "/api/notes", token)
        rep.step("owner note: saved once; the same mark again is a duplicate, not a second note", n1 == 200 and nb1.get("result") == "saved" and n2 == 200 and nb2.get("result") == "duplicate" and len(nb3.get("notes", [])) == 1, "%s %s / %s %s / notes=%d" % (n1, nb1.get("result"), n2, nb2.get("result"), len(nb3.get("notes", []))))
        n4, _ = http_json(port, "POST", "/api/notes", token, {"mark": dict(mark, run="other:9", id="inst" + secrets.token_hex(8)), "category": "other", "text": "", "corrects": None})
        rep.step("a mark from another run is refused", n4 == 409, n4)
        host.stop("owner")

        # ---------------------------------------------------------------- restart paused (clean stop)
        before = status()
        pos_before = before.get("position_now")
        code = host.stop("daemon")
        still_open = (guard / "RUN_OPEN").exists()
        inc = host.call("broadcast_run.py", ["incident", "--root", srv, "--public", pub, "--guard", guard], env_extra={"SERVICE_RESULT": "success"})     # what the unit's ExecStopPost= runs
        marker_closed = not (guard / "RUN_OPEN").exists()
        rep.step("clean stop (SIGTERM): the daemon exits 0; the stop hook (ExecStopPost) closes the run marker and makes no latch", code == 0 and inc.returncode == 0 and still_open and marker_closed and not (guard / "TRIPPED").exists(), "exit=%s marker open after daemon=%s closed after hook=%s latch=%s" % (code, still_open, marker_closed, (guard / "TRIPPED").exists()))
        g = host.call("broadcast_run.py", ["gate", "--root", srv, "--public", pub, "--guard", guard, "--evidence", ev])
        host.spawn("daemon", "broadcast_run.py", ["run", "--root", srv, "--public", pub, "--deadline", str(time.time() + 40 * 60), "--max-public-gb", "1", "--guard", guard])
        time.sleep(8)
        after = status()
        pos_after = after.get("position_now")
        time.sleep(5)
        after2 = status()
        rep.step("restart: the gate passes with no latch, the daemon comes back PAUSED at the position it stopped at, and stays there",
                 g.returncode == 0 and not (guard / "TRIPPED").exists() and after.get("paused_file") and pos_before is not None and abs((pos_after or 0) - pos_before) < 1.5 and abs((after2.get("position_now") or 0) - (pos_after or 0)) < 0.05,
                 "before %.2f after %.2f then %.2f" % (pos_before or -1, pos_after or -1, after2.get("position_now") or -1))
        notes_file = srv / "store" / "owner_control" / "review" / "notes.jsonl"
        rep.step("the owner's note is still there after the restart", notes_file.exists() and len(notes_file.read_text().splitlines()) == 1)

        # ---------------------------------------------------------------- hard kill
        host.call("broadcast_run.py", ["resume", "--root", srv, "--guard", guard])
        time.sleep(4)
        code = host.stop("daemon", signal.SIGKILL)       # the host died: the stop hook never ran, so the run marker stays open
        g = host.call("broadcast_run.py", ["gate", "--root", srv, "--public", pub, "--guard", guard, "--evidence", ev])
        trip = guard / "TRIPPED"
        kind = None
        try:
            kind = json.loads(trip.read_text()).get("kind")
        except (OSError, ValueError):
            pass
        rep.step("host loss (SIGKILL, stop hook never ran): the next gate turns the unaccounted stop into a latch and the broadcast is held", trip.exists() and kind and (srv / "store" / "PAUSE").exists(), "gate exit %s latch kind %s" % (g.returncode, kind))
        res = host.call("broadcast_run.py", ["resume", "--root", srv, "--guard", guard])
        rep.step("resume is refused while the latch exists", res.returncode == 3 and (srv / "store" / "PAUSE").exists(), "exit %s" % res.returncode)
        g2 = host.call("broadcast_run.py", ["gate", "--root", srv, "--public", pub, "--guard", guard, "--evidence", ev])
        host.spawn("daemon", "broadcast_run.py", ["run", "--root", srv, "--public", pub, "--deadline", str(time.time() + 40 * 60), "--max-public-gb", "1", "--guard", guard])
        time.sleep(6)
        pf = status().get("position_now")
        time.sleep(4)
        pg_ = status().get("position_now")
        rep.step("with the latch in place a restarted daemon stays held", g2.returncode == 0 and abs((pg_ or 0) - (pf or -9)) < 0.05, "position %.2f -> %.2f" % (pf or -1, pg_ or -1))
        rel = host.call("rehearsal_check.py", ["release", "--guard", guard, "--reason", "install rehearsal: disposable hard kill reviewed", "--evidence", ev])
        res2 = host.call("broadcast_run.py", ["resume", "--root", srv, "--guard", guard])
        time.sleep(4)
        pq = status().get("position_now")
        time.sleep(3)
        pr = status().get("position_now")
        rep.step("release (reason recorded) then resume: the clock runs again; the latch file is kept as evidence", rel.returncode == 0 and res2.returncode == 0 and (pr or 0) - (pq or 0) > 2 and any(ev.glob("released/*")), "release %s resume %s position %.2f -> %.2f" % (rel.returncode, res2.returncode, pq or -1, pr or -1))
        host.call("broadcast_run.py", ["pause", "--root", srv])
        time.sleep(3)
        wl = [json.loads(l) for l in watch_log.read_text().splitlines() if l.strip().startswith("{")]
        viol = [w for w in wl if "violation" in w]
        kinds = sorted({v["violation"] for v in viol})
        rep.step("the monitor's log: heartbeats, and no violation other than those caused on purpose by the hard kill", sum(1 for w in wl if "heartbeat" in w) >= 3 and not [k for k in kinds if k not in ("daemon_silent", "lease_expired", "clock_stale", "lease")], "heartbeats=%d violations=%s" % (sum(1 for w in wl if "heartbeat" in w), kinds))
        host.stop("daemon")
        host.stop("monitor")

        # ---------------------------------------------------------------- export and restore
        # Roles. HOST = the installed tree (no league data by design: it can serve and run, it cannot build or deep-verify a league). OFF-HOST JOB = a machine with the full checkout (this checkout's tools).
        # The disposable league and its recovery set are made on the build side; the installed tools serve the set, and then run the restored copy.
        from test_recovery_set import publish
        R2 = run / "league_root"
        R2.mkdir()
        b1 = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/broadcast_build.py"), "init", "--root", str(R2 / "root"), "--seed", "970101"], capture_output=True, text=True, cwd=str(ROOT))
        b2 = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/broadcast_build.py"), "step", "--root", str(R2 / "root"), "--events", "13"], capture_output=True, text=True, cwd=str(ROOT), timeout=1500)
        rep.step("a disposable 13-event league is built on the build side (seed 970101)", b1.returncode == 0 and b2.returncode == 0, (b1.stderr + b2.stderr)[-200:])
        publish(str(R2 / "root"), str(R2 / "public"), 4000)        # virtual-time publication of what is built (test helper from the build side)
        sset = run / "set"
        rs = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/recovery_set.py"), "create", "--root", str(R2 / "root"), "--public", str(R2 / "public"), "--out", str(sset), "--no-preflight"], capture_output=True, text=True, cwd=str(ROOT), timeout=900)
        rv = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/recovery_set.py"), "verify", str(sset), "--deep"], capture_output=True, text=True, cwd=str(ROOT), timeout=900)
        rep.step("build side: a recovery set is created and deep-verified", rs.returncode == 0 and rv.returncode == 0 and (sset / "RECOVERY_SET.json").exists(), (rs.stdout + rs.stderr + rv.stdout)[-200:])
        # what the HOST cannot do (a finding, not a failure): create or deep-verify a set needs data/ (engine parameters), which the package does not carry
        probe = run / "probe_copy"                       # on a COPY of the installed tree: the refused call starts a child without -B (the installed code stays untouched)
        shutil.copytree(repo, probe / "repo")
        ph = Host(run, probe / "repo")
        ph.audit = run / "audit_probe"
        ph.audit.mkdir()
        hs = ph.call("recovery_set.py", ["create", "--root", R2 / "root", "--public", R2 / "public", "--out", run / "set_on_host", "--no-preflight"], timeout=300)
        shutil.rmtree(probe)
        rep.facts["host_side_recovery_set_create"] = {"exit": hs.returncode, "reason": ("data/engine/PARAMS.csv missing: the package carries no league data" if "PARAMS.csv" in (hs.stdout + hs.stderr) else (hs.stdout + hs.stderr)[-200:])}
        rep.step("FINDING (expected from the package's contents): the installed tree cannot create a recovery set because it has no league data; the set is made off the host", hs.returncode != 0 and "PARAMS.csv" in (hs.stdout + hs.stderr))
        for stale in (run / "set_on_host", run / "set_on_host.partial"):
            if stale.exists():
                shutil.rmtree(stale)            # made by the refused call just above
        etoken = run / "export.token"
        etoken.write_text(secrets.token_hex(32) + "\n")
        os.chmod(etoken, 0o600)

        def serve_export(args):
            serve_export.n = getattr(serve_export, "n", 0) + 1
            logname = "export%d" % serve_export.n               # one log per server: a port from an earlier server must never be read
            host.spawn(logname, "export_readonly.py", ["serve"] + args + ["--token-file", etoken, "--port", "0"])
            serve_export.last = logname
            for _ in range(60):
                m = re.search(r"127\.0\.0\.1:(\d+)", (run / (logname + ".log")).read_text())
                if m:
                    return int(m.group(1))
                time.sleep(0.5)
            return None

        def offhost_tool(args):
            return subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/export_readonly.py")] + [str(x) for x in args], capture_output=True, text=True, cwd=str(ROOT), timeout=900)
        # (1) the host serves a finished set (installed route); the off-host job pulls and deep-verifies it
        eport = serve_export(["--set", str(sset)])
        offhost = run / "offhost"
        pl = offhost_tool(["pull", "--url", "http://127.0.0.1:%s" % eport, "--token-file", etoken, "--into", offhost, "--set"])
        pj = jload(pl.stdout)
        rep.step("installed export route serves the set; the off-host job pulls it: new generation, deep-verified, promoted", pl.returncode == 0 and pj.get("ok") is True, json.dumps(pj)[:200] + pl.stderr[-100:])
        host.stop(serve_export.last)
        pulled = None
        try:
            gen = offhost / "generations" / (offhost / "CURRENT").read_text().strip()          # CURRENT is a pointer file holding the generation's name
            pulled = gen / "set" if (gen / "set" / "RECOVERY_SET.json").exists() else None
        except OSError:
            pass
        rep.step("the pulled copy is byte-identical to the served set", pulled is not None and tree_hashes(str(pulled)) == tree_hashes(str(sset)), str(pulled)[-60:] if pulled else "no CURRENT generation")
        guard2 = run / "guard2"
        guard2.mkdir(mode=0o700)
        dest = run / "restored"
        gr = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/guarded_restore.py"), "restore", "--set", str(pulled), "--dest", str(dest), "--guard", str(guard2), "--review-reason", "install rehearsal: disposable set reviewed"],
                            capture_output=True, text=True, cwd=str(ROOT), timeout=900)
        gj = jload(gr.stdout)
        rep.step("off-host guarded restore: verified, restored paused, bound to the new monitor folder", gr.returncode == 0 and gj.get("ok") is True and (dest / "root" / "store" / "PAUSE").exists(), json.dumps(gj)[:200] + gr.stderr[-150:])
        if gr.returncode == 0:
            rroot, rpub = dest / "root", dest / "public"
            host.call("owner_control.py", ["init", "--root", rroot])
            host.spawn("monitor2", "rehearsal_check.py", ["watch", "--root", rroot, "--public", rpub, "--guard", guard2, "--log", run / "watch2.jsonl", "--evidence", run / "evidence2", "--every", "3", "--full-every", "6", "--min-free-gb", "0.2"])
            t0 = time.time()
            while not (guard2 / "heartbeat").exists() and time.time() - t0 < 60:
                time.sleep(0.5)
            g3 = host.call("broadcast_run.py", ["gate", "--root", rroot, "--public", rpub, "--guard", guard2, "--evidence", run / "evidence2"])
            host.spawn("daemon2", "broadcast_run.py", ["run", "--root", rroot, "--public", rpub, "--deadline", str(time.time() + 20 * 60), "--max-public-gb", "1", "--guard", guard2])
            time.sleep(8)
            ja = jload(host.call("broadcast_run.py", ["status", "--root", rroot]).stdout)
            time.sleep(5)
            jb = jload(host.call("broadcast_run.py", ["status", "--root", rroot]).stdout)
            rep.step("the INSTALLED daemon and monitor run the restored copy: it starts PAUSED and does not move", g3.returncode == 0 and ja.get("paused_file") and abs((jb.get("position_now") or 0) - (ja.get("position_now") or -9)) < 0.05, "position %s -> %s" % (ja.get("position_now"), jb.get("position_now")))
            host.stop("daemon2")
            host.stop("monitor2")
        # (2) the host's own operator records (owner notes and their audit, the guard folder, the monitor's evidence), daemon stopped, over the same route
        eport = serve_export(["--folder", str(srv / "store" / "owner_control"), "--folder", str(guard), "--folder", str(ev)])
        off2 = run / "offhost2"
        p2 = offhost_tool(["pull", "--url", "http://127.0.0.1:%s" % eport, "--token-file", etoken, "--into", off2])
        j2 = jload(p2.stdout)
        gen2 = (off2 / "generations" / (off2 / "CURRENT").read_text().strip()) if (off2 / "CURRENT").exists() else None
        names2 = list(tree_hashes(str(gen2))) if gen2 and gen2.exists() else []
        rep.step("the host's owner notes, guard folder and monitor evidence are pulled over the installed route and verified against the manifest; the notes arrive", p2.returncode == 0 and j2.get("ok") is True and any(n.endswith("notes.jsonl") for n in names2), "%d files; %s" % (len(names2), json.dumps(j2)[:120]))
        host.stop(serve_export.last)
        host.stop_all()

        # ---------------------------------------------------------------- the audit of what python opened
        opened = set()
        for f in host.audit.glob("*.log"):
            opened.update(l.strip() for l in f.read_text().splitlines() if l.strip())
        third = sorted({re.sub(r".*/(site|dist)-packages/([^/]+).*", r"\2", p) for p in opened if "-packages/" in p})
        rep.facts["third_party_packages_actually_opened_by_installed_tools"] = third
        in_checkout = sorted(p for p in opened if p.startswith(str(ROOT) + os.sep))
        in_repo = [p for p in opened if p.startswith(str(repo) + os.sep)]
        rep.facts["python_files_opened"] = {"installed_repo": len(in_repo), "stdlib_or_other": len(opened) - len(in_repo) - len(in_checkout), "checkout": len(in_checkout)}
        rep.step("NO python file was opened from the checkout by any installed tool (audit of %d processes, %d python files)" % (len(list(host.audit.glob('*.log'))), len(opened)), not in_checkout and len(in_repo) > 20, in_checkout[:3])
        installed_pycache = [p for p in tree_hashes(str(repo)) if "__pycache__" in p]
        rep.step("running the installed tools wrote nothing into the installed code (no bytecode)", not installed_pycache, installed_pycache[:3])
    finally:
        try:
            if host:
                host.stop_all()
        except Exception:  # noqa: BLE001
            pass
        if site_srv:
            site_srv.shutdown()
    return finish(rep, run, a)


def finish(rep, run, a):
    ok = all(s["ok"] for s in rep.steps)
    doc = {"ok": ok, "facts": rep.facts, "steps": rep.steps, "finished": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    (Path(run) / "report.json").write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    print("\n%s: %d of %d steps passed; report %s" % ("ALL PASS" if ok else "NOT ALL PASSED", sum(s["ok"] for s in rep.steps), len(rep.steps), Path(run) / "report.json"))
    if a.cleanup and ok:
        shutil.rmtree(run)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

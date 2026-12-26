"""A rehearsal of the website cutover and its ROLLBACK on a disposable local copy, with a REAL Caddy (real `validate`, real `reload` through its admin API, real requests), the real
deploy/website/cutover_production.sh and rollback_cutover.sh, and tools/verify_deployment.py with a saved baseline. SKIPPED when no Caddy binary is found: a skip is not a pass.

What is real: Caddy 2 (adapt/validate/reload/serve), the two shell scripts, verify_deployment's baseline, the HARDENED public block (deploy/public/Caddyfile.public.template) as the new site.
What is a stand-in (and therefore NOT proved): systemctl (a recorder that also performs the real Caddy reload), the old application (a tiny HTTP backend), the old site's real content, the real
server's certificates (plain HTTP on localhost here), DNS and cached DNS (nothing here changes DNS: the same-host plan in docs/PUBLIC_VIEWING_AND_CUTOVER_PLAN_2026-12-22.md has no DNS change).
The shipped deploy/website/Caddyfile.template is NOT used: it is the older preview template without the private-name rules (see docs/PUBLIC_LAUNCH_LOCAL_TESTS_2026-12-26.md); this rehearsal
installs the hardened public block as the scratch repo's template, which is what the cutover script would have to be given."""
import hashlib
import http.server
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEPLOY = ROOT / "deploy" / "website"
CADDY = os.environ.get("DFL_CADDY") or shutil.which("caddy")
OLD_PAGES = ("/", "/about.html", "/missing-page")
UNITS = ("dfl-live", "dfl-control", "dfl-chronicle")


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close()
    return p


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Path(path).write_text(text)
    if mode:
        os.chmod(path, mode)


def get(url, method="GET"):
    req = urllib.request.Request(url, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


@unittest.skipUnless(CADDY, "SKIPPED: no Caddy binary (DFL_CADDY or PATH): a skip is NOT a pass")
class RollbackRehearsal(unittest.TestCase):
    def setUp(self):
        self.d = d = tempfile.mkdtemp(prefix="dfl-rollback-")
        self.env0 = dict(os.environ, HOME=os.path.join(d, "home"), XDG_DATA_HOME=os.path.join(d, "xdata"), XDG_CONFIG_HOME=os.path.join(d, "xcfg"))
        os.makedirs(self.env0["HOME"])
        self.port, self.admin, self.backend = free_port(), free_port(), free_port()
        self.host = "http://localhost:%d" % self.port
        self.cd = os.path.join(d, "etc_caddy"); self.conf_d = os.path.join(self.cd, "conf.d")
        self.caddyfile = os.path.join(self.cd, "Caddyfile")
        self.base = os.path.join(d, "srv"); self.units = os.path.join(d, "units"); self.snaps = os.path.join(d, "rollback")
        self.state = os.path.join(d, "unitstate"); os.makedirs(self.state)
        self.log = os.path.join(d, "calls.log")
        self.web_old = os.path.join(d, "var_www_dfl")
        # ---- the OLD production site: static pages and an /api path to a stand-in backend
        write(os.path.join(self.web_old, "index.html"), "<html><body>OLD SITE HOME</body></html>")
        write(os.path.join(self.web_old, "about.html"), "<html><body>OLD SITE ABOUT</body></html>")
        pw = subprocess.run([CADDY, "hash-password", "--plaintext", "throwaway-" + hashlib.sha256(d.encode()).hexdigest()[:8]], capture_output=True, text=True, env=self.env0).stdout.strip()
        old_block = ("%s {\n\tencode gzip\n\thandle /api/* {\n\t\tbasic_auth {\n\t\t\tcontrol %s\n\t\t}\n\t\treverse_proxy 127.0.0.1:%d\n\t}\n\thandle {\n\t\troot * %s\n\t\tfile_server\n\t}\n}\n"
                     % (self.host, pw, self.backend, self.web_old))
        write(self.caddyfile, "{\n\tadmin localhost:%d\n\tauto_https off\n}\n\n%s\nimport %s/*.caddy\n" % (self.admin, old_block, self.conf_d))
        write(os.path.join(self.conf_d, "dflv2-preview.caddy"), "http://localhost:%d {\n\trespond \"preview\" 200\n}\n" % free_port())
        self.original = Path(self.caddyfile).read_text()
        for u in UNITS:
            write(os.path.join(self.units, u + ".service"), "[Service]\nExecStart=/usr/bin/true %s\n" % u)
        write(os.path.join(d, "opt_dfl", "app.py"), "print('old app')\n"); write(os.path.join(d, "etc_dfl", "c.env"), "SECRET=never-printed\n", 0o600)
        # ---- the NEW site: the hardened public block as the scratch repo's template (host left as __HOST__ for the script to fill), real roots in the scratch tree
        tpl = (ROOT / "deploy" / "public" / "Caddyfile.public.template").read_text()
        out = []
        for ln in tpl.splitlines(True):
            if not ln.lstrip().startswith("#"):
                ln = ln.replace("__TLS__", "# tls: plain http in this rehearsal").replace("__FEED_ROOT__", self.base + "/feed").replace("__SITE_ROOT__", self.base + "/site/current")
            out.append(ln)
        write(os.path.join(self.base, "repo", "deploy", "website", "Caddyfile.template"), "".join(out))
        write(os.path.join(self.base, "DEPLOYED_REVISION.json"), json.dumps({"commit": "b" * 40}))
        write(os.path.join(self.base, "site", "current", "index.html"), "<html><body>Development league NEW VIEWER</body></html>")
        write(os.path.join(self.base, "feed", "latest.json"), json.dumps({"format": "dfl-public-feed", "release": "e00001-abc"}))
        # a private file BESIDE the feed in the scratch tree: the new site must never serve it
        write(os.path.join(self.base, "private", "plan.json"), '{"format": "dfl-plan"}')
        # ---- stand-ins: systemctl records, flips unit state files, and does the REAL Caddy reload
        self.bin = os.path.join(d, "bin"); os.makedirs(self.bin)
        os.symlink(CADDY, os.path.join(self.bin, "caddy"))
        write(os.path.join(self.bin, "systemctl"),
              '#!/bin/sh\necho "systemctl $*" >> "%s"\n'
              'case "$1" in\n'
              '  reload) exec "%s" reload --config "%s" --adapter caddyfile --address localhost:%d ;;\n'
              '  is-enabled) [ -f "%s/$2.off" ] && echo disabled || echo enabled; exit 0 ;;\n'
              '  is-active) [ -f "%s/$2.off" ] && echo inactive || echo active; exit 0 ;;\n'
              '  disable) for a in "$@"; do case "$a" in --now|disable) ;; *) touch "%s/$a.off";; esac; done; exit 0 ;;\n'
              '  enable) for a in "$@"; do case "$a" in --now|enable) ;; *) rm -f "%s/$a.off";; esac; done; exit 0 ;;\n'
              'esac\nexit 0\n' % (self.log, CADDY, self.caddyfile, self.admin, self.state, self.state, self.state, self.state), 0o755)
        write(os.path.join(self.bin, "curl"), "#!/bin/sh\nexit 22\n", 0o755)
        # the old application's backend: answers 401-free JSON on any path (stand-in)
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(s):
                s.send_response(200); s.end_headers(); s.wfile.write(b'{"old": "backend"}')
            def log_message(s, *a):
                pass
        self.bsrv = http.server.ThreadingHTTPServer(("127.0.0.1", self.backend), H)
        threading.Thread(target=self.bsrv.serve_forever, daemon=True).start()
        self.proc = subprocess.Popen([CADDY, "run", "--config", self.caddyfile, "--adapter", "caddyfile"], env=self.env0, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        end = time.time() + 30
        while time.time() < end:
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=1).close(); break
            except OSError:
                time.sleep(0.3)
        else:
            raise AssertionError("the old site did not start: " + (self.proc.stderr.read() or "")[-800:])

    def tearDown(self):
        self.proc.terminate()
        try:
            self.proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.bsrv.shutdown(); self.bsrv.server_close()
        shutil.rmtree(self.d, True)

    def env(self, **extra):
        os.umask(0o022)
        e = dict(self.env0, PATH=self.bin + os.pathsep + os.environ["PATH"], BASE=self.base, CADDY_DIR=self.cd, SNAP_ROOT=self.snaps, UNIT_DIR=self.units, HOSTS=self.host,
                 OLD_DIRS="%s %s" % (os.path.join(self.d, "opt_dfl"), os.path.join(self.d, "etc_dfl")), WEB_ROOT=self.web_old, ALLOW_NON_ROOT="1", SKIP_LOCAL_CHECK="1")
        e.update(extra)
        return e

    def sh(self, script, *args, **extra):
        return subprocess.run(["sh", str(DEPLOY / script), *args], capture_output=True, text=True, env=self.env(**extra), timeout=180)

    def fingerprint(self):
        return {p: (lambda r: (r[0], hashlib.sha256(r[2]).hexdigest()))(get(self.host + p)) for p in OLD_PAGES}

    def verify(self, *args):
        return subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "verify_deployment.py"), *args], capture_output=True, text=True, env=self.env0, timeout=120)

    def test_full_rehearsal_cutover_then_rollback_restores_the_old_site_exactly(self):
        before = self.fingerprint()
        self.assertEqual(before["/"][0], 200); self.assertEqual(before["/missing-page"][0], 404)
        status, _, body = get(self.host + "/api/x"); self.assertEqual(status, 401, "the old /api path should demand credentials (stand-in for the old control path)")
        # ---- the baseline of the OLD site, before anything is changed
        basefile = os.path.join(self.d, "baseline.json")
        r = self.verify("--production", self.host + "/", "--save-baseline", basefile)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # ---- cutover (real validate and real reload)
        r = self.sh("cutover_production.sh")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        time.sleep(1)
        s, h, b = get(self.host + "/")
        self.assertEqual(s, 200); self.assertIn(b"NEW VIEWER", b); self.assertNotIn(b"OLD SITE", b)
        s, h, b = get(self.host + "/feed/latest.json"); self.assertEqual(s, 200); self.assertEqual(h.get("Cache-Control"), "no-store")
        for p in ("/private/plan.json", "/feed/plan.json", "/plan.json", "/api/x"):
            self.assertNotEqual(get(self.host + p)[0], 200, "after cutover " + p + " is served")
        self.assertEqual(get(self.host + "/", "POST")[0], 405)
        for u in UNITS:
            self.assertTrue(os.path.exists(os.path.join(self.state, u + ".off")), u + " was not stopped after the new site answered")
        snaps = os.listdir(self.snaps); self.assertEqual(len(snaps), 1)
        snap = os.path.join(self.snaps, snaps[0])
        # the old site is NOT as it was while the new one serves: the baseline check must say so
        r = self.verify("--production", self.host + "/", "--baseline", basefile)
        self.assertNotEqual(r.returncode, 0, "verify_deployment did not notice that the production site changed")
        # ---- rollback: dry run first (changes nothing), then for real
        cur = Path(self.caddyfile).read_text()
        r = self.sh("rollback_cutover.sh", snap, "--dry-run")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(Path(self.caddyfile).read_text(), cur, "the dry run changed the Caddyfile")
        r = self.sh("rollback_cutover.sh", snap)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        time.sleep(1)
        self.assertEqual(Path(self.caddyfile).read_text(), self.original, "the restored Caddyfile is not byte for byte the original")
        self.assertFalse(os.path.exists(os.path.join(self.conf_d, "dflv2-production.caddy")))
        self.assertEqual(Path(self.conf_d, "dflv2-preview.caddy").read_text().startswith("http://localhost"), True, "the preview drop-in was touched")
        for u in UNITS:
            self.assertFalse(os.path.exists(os.path.join(self.state, u + ".off")), u + " was not started again")
        after = self.fingerprint()
        self.assertEqual(after, before, "the old site's pages are not identical to before the cutover")
        self.assertEqual(get(self.host + "/api/x")[0], 401, "the old /api path is not back")
        r = self.verify("--production", self.host + "/", "--baseline", basefile)
        self.assertEqual(r.returncode, 0, "baseline check failed after rollback:\n" + r.stdout + r.stderr)
        # the league files and the feed are never removed by a rollback
        self.assertTrue(os.path.exists(os.path.join(self.base, "feed", "latest.json")))
        self.assertTrue(os.path.exists(os.path.join(self.base, "private", "plan.json")))

    def test_negative_controls_a_tampered_rollback_copy_and_a_failed_new_config_are_caught(self):
        r = self.sh("cutover_production.sh"); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        snap = os.path.join(self.snaps, os.listdir(self.snaps)[0])
        # (a) one byte changed in the saved Caddyfile: the rollback must refuse (checksums), and must change nothing
        saved = os.path.join(snap, "caddy", "Caddyfile")
        orig = Path(saved).read_text(); Path(saved).write_text(orig + "# tampered\n")
        cur = Path(self.caddyfile).read_text()
        r = self.sh("rollback_cutover.sh", snap)
        self.assertNotEqual(r.returncode, 0, "the rollback accepted a tampered copy")
        self.assertEqual(Path(self.caddyfile).read_text(), cur, "a refused rollback still changed the Caddyfile")
        Path(saved).write_text(orig)
        # (b) a hardened template with an error: the cutover must stop and leave the old site serving
        for u in UNITS:
            self.assertTrue(os.path.exists(os.path.join(self.state, u + ".off")))
        r = self.sh("rollback_cutover.sh", snap); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        time.sleep(1)
        bad = os.path.join(self.base, "repo", "deploy", "website", "Caddyfile.template")
        Path(bad).write_text(Path(bad).read_text().replace("encode gzip", "encode gzip\n\tnot_a_directive"))
        shutil.rmtree(self.snaps)
        r = self.sh("cutover_production.sh")
        self.assertNotEqual(r.returncode, 0, "the cutover went ahead with an invalid configuration")
        time.sleep(1)
        self.assertEqual(Path(self.caddyfile).read_text(), self.original, "a failed cutover did not leave the Caddyfile as it was")
        self.assertIn(b"OLD SITE HOME", get(self.host + "/")[2], "the old site stopped serving after a failed cutover")
        for u in UNITS:
            self.assertFalse(os.path.exists(os.path.join(self.state, u + ".off")), u + " was touched by a failed cutover")


if __name__ == "__main__":
    unittest.main()

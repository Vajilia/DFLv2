"""A REAL Caddy in front of the PROPOSED PUBLIC block (deploy/public/Caddyfile.public.template), in isolation: local TLS with an explicit test certificate and explicit trust (no bypass),
a throwaway folder tree, NO credentials at all (that is the point: the public site has no sign-in layer). SKIPPED when no Caddy binary is found (DFL_CADDY or PATH): a skip is not a pass.

Proved, with an anonymous client only:
  * the viewer and the released feed are served, with the cache table of docs/BROADCAST_FRONTEND_CONTRACT.md (the same `rehearsal_check.http_rules` that proved the private rehearsal);
  * nothing private or unreleased is reachable (private store, canary, plan/builds, dotfiles, owner paths, ~300 encoded traversal paths), by direct URL or by guessing;
  * every write method is 405 and changes nothing; an anonymous pause attempt cannot touch the broadcast clock;
  * the owner control (loopback only, not routed) still pauses and resumes the broadcast, and the public site shows it;
  * NEGATIVE CONTROLS: the same checks FAIL against (a) a server whose root wrongly contains the private folder and (b) a server with the 404 rules removed, so a pass means something.
NOT proved here (needs a browser or the real host): two browser contexts holding/rewinding while a third follows live; mobile layouts; the real certificate; behaviour under load."""
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for sub in ("tools", "tests", "src"):
    sys.path.insert(0, str(ROOT / sub))
import render_public_caddy as P
import render_rehearsal_caddy as R
import rehearsal_check as RC
import rehearsal_tls_gate as G
import rehearsal_tls_standin as S
import owner_control as OCT
from test_owner_control import FakeDaemon

CADDY = os.environ.get("DFL_CADDY") or shutil.which("caddy")
OPENSSL = shutil.which("openssl")
TOKEN = "public-test-owner-token-0123456789abcdef"


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Server:
    """One Caddy process over one Caddyfile."""
    def __init__(self, caddy, env, caddyfile, port):
        self.caddy, self.env, self.caddyfile, self.port, self.proc = caddy, env, caddyfile, port, None

    def start(self):
        self.proc = subprocess.Popen([self.caddy, "run", "--config", self.caddyfile, "--adapter", "caddyfile"], env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        end = time.time() + 30
        while time.time() < end:
            if self.proc.poll() is not None:
                raise AssertionError("caddy exited: " + (self.proc.stderr.read() or "")[-1500:])
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=1).close()
                return
            except OSError:
                time.sleep(0.3)
        raise AssertionError("caddy did not listen within 30 s")

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.proc.kill()


@unittest.skipUnless(CADDY and OPENSSL, "SKIPPED: no Caddy binary (DFL_CADDY or PATH) or no openssl: a skip is NOT a pass")
class PublicCaddy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = d = tempfile.mkdtemp(prefix="dfl-public-it-")
        cls.home = os.path.join(d, "home"); os.makedirs(cls.home)
        cls.env = dict(os.environ, HOME=cls.home, XDG_DATA_HOME=os.path.join(d, "data"), XDG_CONFIG_HOME=os.path.join(d, "cfg"))
        cls.version = subprocess.run([CADDY, "version"], capture_output=True, text=True, env=cls.env, timeout=30).stdout.strip().split("\n")[0]
        print("\n[public caddy] binary: %s  version: %s" % (CADDY, cls.version), file=sys.stderr)
        cls.reh = os.path.join(d, "srv", "dflv2")
        cls.feed, cls.site = os.path.join(cls.reh, "feed"), os.path.join(cls.reh, "site")
        shutil.copytree(ROOT / "site", cls.site)
        os.makedirs(os.path.join(cls.feed, "releases", "e00001"))
        os.makedirs(os.path.join(cls.feed, "broadcast"))
        cls.store = os.path.join(cls.reh, "private", "store")
        os.makedirs(cls.store); os.makedirs(os.path.join(cls.reh, "monitor")); os.makedirs(os.path.join(cls.reh, "guard"))
        mark = hashlib.sha256(d.encode()).hexdigest()[:24]
        cls.canary = os.path.join(cls.store, "CANARY.txt")
        Path(cls.canary).write_text("DFL-PUBLIC-CANARY-" + mark + "\n")
        cls.spoiler = "SPOILER-FUTURE-RESULT-" + mark
        # unreleased material exists ONLY in the private store: a release that is not due yet, its games, the plan
        os.makedirs(os.path.join(cls.store, "releases", "e00002"))
        Path(cls.store, "releases", "e00002", "manifest.json").write_text('{"future": "%s"}' % cls.spoiler)
        Path(cls.store, "plan.json").write_text('{"format": "dfl-plan", "x": "%s"}' % cls.spoiler)
        Path(cls.store, "builds.json").write_text('{"builds": "%s"}' % cls.spoiler)
        Path(cls.feed, "latest.json").write_text('{"release": "e00001"}')
        Path(cls.feed, "releases", "e00001", "manifest.json").write_text('{"ok": true}')
        Path(cls.feed, ".hidden").write_text("x")
        cls.cert, cls.key = S.make_cert(d)
        cls.port = free_port()
        cls.host = "localhost:%d" % cls.port
        cls.block = P.render(cls.host, "files", cls.feed, cls.site, cls.cert, cls.key)
        cls.caddyfile = cls._write(d, "Caddyfile", cls.block)
        cls.srv = Server(CADDY, cls.env, cls.caddyfile, cls.port)
        # owner control (loopback only), writing its clock into THIS feed so the public site can show a pause
        cls.guard = os.path.join(cls.reh, "guard")
        cls.daemon = FakeDaemon(cls.store, cls.feed)
        cls.daemon.start(time.time())
        cls.token_file = os.path.join(d, "token")
        fd = os.open(cls.token_file, os.O_WRONLY | os.O_CREAT, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(TOKEN + "\n")
        cls.beat()
        cls.owner, cls.oc = OCT.build_server(cls.store, cls.feed, cls.guard, cls.token_file, 0)
        cls.owner_port = cls.owner.server_address[1]
        threading.Thread(target=cls.owner.serve_forever, daemon=True).start()
        cls.srv.start()

    @classmethod
    def _write(cls, d, name, block):
        p = os.path.join(d, name)
        Path(p).write_text("{\n\tadmin off\n\thttp_port %d\n\thttps_port %d\n\tskip_install_trust\n\t%s\n}\n\n%s" % (free_port(), cls.port, R.GLOBAL_REDIRECTS_OFF, block))
        return p

    @classmethod
    def beat(cls):
        p = os.path.join(cls.guard, "heartbeat")
        open(p, "a").close(); os.utime(p, None)

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()
        cls.owner.shutdown(); cls.owner.server_close(); cls.daemon.die()
        shutil.rmtree(cls.d, True)

    def url(self, port=None):
        return "https://localhost:%d" % (port or self.port)

    def get(self, path, method="GET"):
        return G.fetch(self.url(), path, method, self.cert, None)       # anonymous: no credentials are ever sent

    def owner_call(self, method, path, body=None, token=TOKEN):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.owner_port, timeout=10)
        h = {"Host": "127.0.0.1:%d" % self.owner_port, "X-Owner-Token": token}
        if method == "POST":
            h["Origin"] = "http://127.0.0.1:%d" % self.owner_port; h["Content-Type"] = "application/json"
        c.request(method, path, json.dumps(body).encode() if body is not None else None, h)
        r = c.getresponse(); data = r.read(); c.close()
        return r.status, data

    # ------------------------------------------------------------------ the block itself
    def test_01_the_binary_validates_the_block_and_it_has_no_sign_in_layer(self):
        self.assertRegex(self.version, r"^v2\.")
        r = subprocess.run([CADDY, "validate", "--config", self.caddyfile, "--adapter", "caddyfile"], capture_output=True, text=True, env=self.env, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        j = subprocess.run([CADDY, "adapt", "--config", self.caddyfile, "--adapter", "caddyfile"], capture_output=True, text=True, env=self.env, timeout=60).stdout
        self.assertNotIn('"authentication"', j, "the public block must not carry an authentication handler (it would make the proposal not what is tested)")
        self.assertNotIn('"reverse_proxy"', j)
        self.assertIn("405", j)

    def test_02_the_lint_refuses_unsafe_variants(self):
        base = self.block
        for what, text in (("a proxy", base.replace("encode gzip", "encode gzip\n\treverse_proxy 127.0.0.1:9")),
                           ("an access log", base.replace("encode gzip", "encode gzip\n\tlog")),
                           ("a listing", base.replace("file_server {\n\t\t\t\t\troot", "file_server browse {\n\t\t\t\t\troot", 1)),
                           ("the 404 rule gone", base.replace("respond @private 404", "")),
                           ("a sign-in import", base.replace("route {", "route {\n\t\timport /x/y", 1))):
            self.assertTrue(P.lint(text), "the lint accepted: " + what)
        self.assertEqual(P.lint(base), [])

    # ------------------------------------------------------------------ what an anonymous visitor gets
    def test_03_viewer_and_released_feed_are_served_with_the_cache_table(self):
        st, h, body = self.get("/")
        self.assertEqual(st, 200); self.assertIn(b"<script", body)
        self.assertIn("default-src 'none'", h.get("content-security-policy", "")); self.assertEqual(h.get("x-content-type-options"), "nosniff")
        assets = sorted(p for p in os.listdir(os.path.join(self.site, "assets")) if p.endswith((".js", ".css")))
        self.assertTrue(assets)
        for name in assets:
            st, h, body = self.get("/assets/" + name)
            self.assertEqual(st, 200, name); self.assertTrue(body)
        st, h, _ = self.get("/feed/latest.json")
        self.assertEqual((st, h.get("cache-control")), (200, "no-store"))
        st, h, _ = self.get("/feed/releases/e00001/manifest.json")
        self.assertEqual(st, 200); self.assertIn("public", h.get("cache-control", "")); self.assertIn("immutable", h.get("cache-control", ""))
        st, h, _ = self.get("/feed/releases/e00002/manifest.json")                       # not released: only in the private store
        self.assertEqual(st, 404); self.assertNotIn("immutable", h.get("cache-control", ""))

    def test_04_the_same_http_rules_that_proved_the_private_rehearsal_hold_anonymously(self):
        old = dict(RC.CLIENT)
        RC.CLIENT.update(cafile=self.cert, basic=None)
        # before_start=True expects the daemon's files to be absent: set the pointer and the owner-control test's clock aside for this one check and put them back whatever happens
        # (same device as tests/test_caddy_integration.py test_04; no rule or threshold is changed)
        pointer = Path(self.feed, "latest.json"); kept = pointer.read_text(); pointer.unlink()
        aside = []
        for rel in ("clock.json", "schedule.json"):
            f = Path(self.feed, "broadcast", rel)
            if f.exists():
                aside.append((f, f.read_bytes())); f.unlink()
        try:
            res = RC.http_rules(self.url(), None, 20, True, self.canary)
        finally:
            pointer.write_text(kept); RC.CLIENT.update(old)
            for f, data in aside:
                f.write_bytes(data)
        bad = [w for ok, w in res if not ok]
        self.assertEqual(bad, [], "\n".join(bad))
        self.assertGreater(len(res), 40)
        print("[public caddy] %d anonymous http rules checked, 0 failed" % len(res), file=sys.stderr)

    def test_05_nothing_private_or_unreleased_is_reachable_by_url_or_by_guessing(self):
        paths = ["/private/store/CANARY.txt", "/feed/private/store/CANARY.txt", "/CANARY.txt", "/feed/CANARY.txt", "/private/store/plan.json", "/plan.json", "/builds.json",
                 "/feed/plan.json", "/feed/builds.json", "/store/plan.json", "/monitor/watch.log", "/guard/heartbeat", "/owner_control/", "/owner", "/owner/", "/feed/PAUSE", "/PAUSE",
                 "/feed/.hidden", "/.hidden", "/.git/config", "/feed/daemon.lock", "/feed/../private/store/plan.json", "/%2e%2e/private/store/plan.json", "/feed/..%2fprivate/store/plan.json",
                 "/feed/releases/e00002/manifest.json", "/feed/releases/e00002/", "/feed/releases", "/feed/releases/"]
        for p in paths:
            st, h, body = self.get(p)
            self.assertNotEqual(st, 200, "SERVED: " + p)
            self.assertNotIn(self.spoiler.encode(), body, "spoiler text reached: " + p)
            self.assertNotIn(b"DFL-PUBLIC-CANARY", body, "canary reached: " + p)
        old = dict(RC.CLIENT); RC.CLIENT.update(cafile=self.cert, basic=None)
        try:
            n = len(RC.traversal_paths(True))
            reached = RC.traversal_probe(self.url(), self.canary, True)
        finally:
            RC.CLIENT.update(old)
        self.assertEqual(reached, [], "private content reached: %s" % reached[:5])
        self.assertGreater(n, 250)
        print("[public caddy] %d encoded traversal paths tried anonymously: none reached private content" % n, file=sys.stderr)

    def test_06_every_write_method_is_refused_and_changes_nothing(self):
        before = json.dumps(sorted(str(p.relative_to(self.reh)) for p in Path(self.reh).rglob("*")))
        for m in ("POST", "PUT", "DELETE", "PATCH"):
            for p in ("/", "/feed/latest.json", "/owner", "/api/pause", "/feed/PAUSE", "/feed/broadcast/clock.json", "/pause"):
                st, _, _ = self.get(p, m)
                self.assertEqual(st, 405, "%s %s" % (m, p))
        self.assertEqual(before, json.dumps(sorted(str(p.relative_to(self.reh)) for p in Path(self.reh).rglob("*"))), "a refused write still changed the tree")
        self.assertFalse(os.path.exists(os.path.join(self.store, "PAUSE")))

    def test_07_the_owner_can_pause_and_resume_privately_and_the_public_site_shows_it(self):
        self.assertEqual(self.owner_call("GET", "/api/status", token="wrong")[0], 401)
        self.assertEqual(self.owner_call("GET", "/api/status", token="")[0], 401)
        st, body = self.owner_call("POST", "/api/pause", {})
        self.assertEqual(st, 200, body)
        self.assertTrue(os.path.exists(os.path.join(self.store, "PAUSE")))
        self.beat(); self.daemon.tick(time.time())
        st, _, clock = self.get("/feed/broadcast/clock.json")
        self.assertEqual(st, 200)
        c = json.loads(clock)
        self.assertTrue(c.get("paused") or c.get("state") == "paused" or "pause" in json.dumps(c).lower(), "the public clock does not show the pause: %s" % clock[:200])
        # an anonymous visitor cannot undo it through the public site (405) nor reach the owner port through it
        self.assertEqual(self.get("/api/resume", "POST")[0], 405)
        self.assertNotEqual(self.get("/api/status")[0], 200)
        s, b = self.owner_call("GET", "/api/status"); status = json.loads(b)
        s, b = self.owner_call("POST", "/api/resume", {"after_seq": status["seq"]})
        self.assertEqual(s, 200, b)
        self.beat(); self.daemon.tick(time.time())
        self.assertFalse(os.path.exists(os.path.join(self.store, "PAUSE")))

    def test_08_no_secret_looking_string_is_in_any_served_file(self):
        rx = re.compile(rb"(BEGIN [A-Z ]*PRIVATE KEY|X-Owner-Token|owner[_-]?token\s*[:=]|password\s*[:=]\s*['\"][^'\"]{4,}|seed\.txt|api[_-]?key\s*[:=])", re.I)
        hits = []
        for root in (self.site, self.feed):
            for dp, dn, fn in os.walk(root):
                for f in fn:
                    p = os.path.join(dp, f)
                    data = Path(p).read_bytes()
                    if rx.search(data):
                        hits.append(os.path.relpath(p, root))
        self.assertEqual(hits, [], "secret-looking strings in served files: %s" % hits)

    # ------------------------------------------------------------------ negative controls: the checks above must be able to fail
    def _bad_server(self, name, block):
        cf = self._write(self.d, name, block)
        port = int(re.search(r"https_port (\d+)", Path(cf).read_text()).group(1))
        s = Server(CADDY, self.env, cf, port)
        return s, port

    def test_09_negative_control_a_root_that_contains_the_private_folder_is_caught(self):
        tls = "tls %s %s" % (self.cert, self.key)
        block = "%s {\n\t%s\n\tfile_server {\n\t\troot %s\n\t}\n}\n" % (self.host, tls, self.reh)       # the whole tree, private/ included, with none of the rules
        s, port = self._bad_server("Caddyfile.bad1", block)
        # this Caddyfile reuses the class's port, so stop the good server for the duration
        self.srv.stop()
        try:
            s.start()
            st, h, body = G.fetch(self.url(), "/private/store/CANARY.txt", "GET", self.cert, None)
            self.assertEqual(st, 200, "the negative control did not leak: the control itself is broken")
            self.assertIn(b"DFL-PUBLIC-CANARY", body)
            old = dict(RC.CLIENT); RC.CLIENT.update(cafile=self.cert, basic=None)
            try:
                res = RC.http_rules(self.url(), None, 20, True, self.canary)
            finally:
                RC.CLIENT.update(old)
            self.assertTrue([w for ok, w in res if not ok], "the rule checker passed a server that serves the private folder")
        finally:
            s.stop()
            self.srv.start()

    def test_10_negative_control_without_the_404_and_405_rules_the_same_requests_succeed(self):
        stripped = (self.block.replace("respond @private 404", "").replace("respond @hidden 404", "").replace("respond @writes 405", ""))
        s, port = self._bad_server("Caddyfile.bad2", stripped)
        self.srv.stop()
        try:
            s.start()
            self.assertEqual(G.fetch(self.url(), "/feed/.hidden", "GET", self.cert, None)[0], 200, "the control did not leak a dotfile")
            # (Caddy's own file_server also answers 405 to a write, so the explicit 405 rule is a second layer, not the only one: finding recorded in docs/PUBLIC_LAUNCH_LOCAL_TESTS_2026-12-26.md)
            self.assertTrue(P.lint(stripped), "the lint accepted a block with its rules removed")
        finally:
            s.stop()
            self.srv.start()


@unittest.skipUnless(CADDY and OPENSSL, "SKIPPED: no Caddy binary (DFL_CADDY or PATH) or no openssl: a skip is NOT a pass")
class OlderTemplateIsAFailingControl(unittest.TestCase):
    """deploy/website/Caddyfile.template (no longer installed by any script) run through the SAME anonymous rules: it must keep failing them, so that the rules are known to detect what the hardened block prevents.
    Its roots are rewritten to a scratch tree and a test certificate is added; nothing else is changed."""
    def test_it_serves_a_private_named_file_inside_the_feed_folder_and_fails_the_rules(self):
        d = tempfile.mkdtemp(prefix="dfl-oldtpl-")
        try:
            base = os.path.join(d, "srv", "dflv2")
            for sub in ("feed/releases/e00001", "feed/broadcast", "private/store", "site/current"):
                os.makedirs(os.path.join(base, sub))
            shutil.copytree(ROOT / "site", os.path.join(base, "site", "current"), dirs_exist_ok=True)
            canary = os.path.join(base, "private", "store", "CANARY.txt")
            Path(canary).write_text("DFL-OLDTPL-CANARY-" + hashlib.sha256(d.encode()).hexdigest()[:16] + "\n")
            Path(base, "feed", "plan.json").write_text('{"format": "dfl-plan"}')            # a private-named file that ended up INSIDE the served feed folder
            Path(base, "feed", "releases", "e00001", "manifest.json").write_text("{}")
            cert, key = S.make_cert(d)
            port = free_port()
            tpl = (ROOT / "deploy" / "website" / "Caddyfile.template").read_text()
            tpl = tpl.replace("/srv/dflv2/site/current", "@@SITE@@").replace("/srv/dflv2", base).replace("@@SITE@@", base + "/site/current").replace("__HOST__", "localhost:%d" % port)   # one pass each: BASE itself contains /srv/dflv2
            tpl = tpl.replace("\tencode gzip", "\ttls %s %s\n\tencode gzip" % (cert, key), 1)
            cf = os.path.join(d, "Caddyfile")
            Path(cf).write_text("{\n\tadmin off\n\thttps_port %d\n\thttp_port %d\n\tskip_install_trust\n\tauto_https disable_redirects\n}\n\n%s" % (port, free_port(), tpl))
            home = os.path.join(d, "h"); os.makedirs(home)
            env = dict(os.environ, HOME=home, XDG_DATA_HOME=os.path.join(d, "x"), XDG_CONFIG_HOME=os.path.join(d, "c"))
            srv = Server(CADDY, env, cf, port)
            srv.start()
            try:
                url = "https://localhost:%d" % port
                st, h, body = G.fetch(url, "/feed/plan.json", "GET", cert, None)
                self.assertEqual(st, 200, "the older template no longer serves the misplaced private-named file: re-check whether this control is still needed")
                old = dict(RC.CLIENT); RC.CLIENT.update(cafile=cert, basic=None)
                try:
                    res = RC.http_rules(url, None, 20, True, canary)
                finally:
                    RC.CLIENT.update(old)
                failed = [w for ok, w in res if not ok]
                self.assertTrue(any("plan.json" in w for w in failed), "the rule checker did not flag the served plan.json: %s" % failed)
                self.assertFalse([w for w in failed if "site root" in w], "the root page must be served by the older template too (an earlier run of this control failed it because my fixture's path replacement mangled the site root, 2026-12-26): %s" % failed)
                print("[public caddy] older template (control): %d rules, %d failed: %s" % (len(res), len(failed), "; ".join(w[:70] for w in failed)), file=sys.stderr)
            finally:
                srv.stop()
        finally:
            shutil.rmtree(d, True)


if __name__ == "__main__":
    unittest.main()

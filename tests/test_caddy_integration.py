"""A REAL Caddy in front of the private rehearsal block, in isolation: local TLS with an explicit test certificate and explicit trust (no bypass anywhere), a throwaway folder tree, throwaway
credentials made by this test. SKIPPED when no Caddy binary is found (set DFL_CADDY to a binary, or put `caddy` on PATH). Stand-ins cannot pass it: the first test asks the binary for its version
and has it adapt the rendered block; the rest talk to the running server it started.

Set DFL_CADDY_EXPECT=2.11 (a version prefix) to require the version that the host will run; the version found is printed either way.
Where this is skipped, the FIRST GATE on the isolated host is `caddy validate` of the rendered block and then tools/rehearsal_tls_gate.py (docs/PRIVATE_ACCESS_REHEARSAL_2026-12-22.md), before anything is built or mounted."""
import hashlib
import http.client
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))
import render_rehearsal_caddy as R
import rehearsal_check as RC
import rehearsal_tls_gate as G
import rehearsal_tls_standin as S

CADDY = os.environ.get("DFL_CADDY") or shutil.which("caddy")
OPENSSL = shutil.which("openssl")


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@unittest.skipUnless(CADDY and OPENSSL, "SKIPPED: no Caddy binary (DFL_CADDY or PATH) or no openssl: this test needs a real Caddy; the host's first gate covers it")
class RealCaddy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(prefix="dfl-caddy-it-")
        d = cls.d
        cls.home = os.path.join(d, "home"); os.makedirs(cls.home)
        cls.env = dict(os.environ, HOME=cls.home, XDG_DATA_HOME=os.path.join(d, "data"), XDG_CONFIG_HOME=os.path.join(d, "cfg"))
        cls.env.pop("DFL_REHEARSAL_BASIC", None)
        v = subprocess.run([CADDY, "version"], capture_output=True, text=True, env=cls.env, timeout=30)
        cls.version = v.stdout.strip().split("\n")[0]
        print("\n[caddy integration] binary: %s  version: %s" % (CADDY, cls.version), file=sys.stderr)
        # a throwaway tree: viewer (the real site/), feed with a few files, private with a canary, monitor
        cls.reh = os.path.join(d, "srv", "dflv2-rehearsal")
        cls.feed, cls.site = os.path.join(cls.reh, "feed"), os.path.join(cls.reh, "site")
        shutil.copytree(ROOT / "site", cls.site)
        os.makedirs(os.path.join(cls.feed, "releases", "e00001"))
        os.makedirs(os.path.join(cls.reh, "private", "store")); os.makedirs(os.path.join(cls.reh, "monitor"))
        cls.canary = os.path.join(cls.reh, "private", "store", "CANARY.txt")
        Path(cls.canary).write_text("DFL-REHEARSAL-CANARY-" + hashlib.sha256(d.encode()).hexdigest()[:24] + "\n")
        Path(cls.reh, "private", "store", "plan.json").write_text('{"format": "dfl-plan"}')
        Path(cls.feed, "gate.json").write_text('{"gate": "%s"}' % G.MARKER)
        Path(cls.feed, "latest.json").write_text('{"release": "e00001"}')
        Path(cls.feed, "releases", "e00001", "manifest.json").write_text('{"ok": true}')
        Path(cls.feed, ".hidden").write_text("x")
        # credentials: a bcrypt hash made by THIS Caddy for a throwaway password
        cls.user, cls.pw = "viewer", "throwaway-" + hashlib.sha256(d.encode()).hexdigest()[:12]
        h = subprocess.run([CADDY, "hash-password", "--plaintext", cls.pw], capture_output=True, text=True, env=cls.env, timeout=60)
        cls.hash = h.stdout.strip()
        cls.auth = os.path.join(d, "auth.caddy")
        Path(cls.auth).write_text("basic_auth {\n\t%s %s\n}\n" % (cls.user, cls.hash)); os.chmod(cls.auth, 0o640)
        # a test certificate, trusted explicitly
        cls.cert, cls.key = S.make_cert(d)
        cls.https, cls.http = free_port(), free_port()
        cls.host = "localhost:%d" % cls.https
        block = R.render(cls.host, "files", cls.auth, cls.feed, cls.site, cls.cert, cls.key)
        # the plain-HTTP challenge block, with a webroot that holds one token AND, beside it, a file that must never be served
        cls.webroot = os.path.join(d, "var", "lib", "dfl-acme", "webroot")
        os.makedirs(os.path.join(cls.webroot, ".well-known", "acme-challenge"))
        Path(cls.webroot, ".well-known", "acme-challenge", "tok-abc123").write_text("tok-abc123.thumbprint-xyz")
        Path(cls.webroot, "beside.txt").write_text("not a challenge file")
        Path(cls.webroot, ".well-known", "other.txt").write_text("not in acme-challenge")
        Path(d, "outside.txt").write_text("outside the webroot")
        acme80 = R.render_acme80("localhost", cls.webroot, http_port=cls.http, https_port=cls.https)
        cls.caddyfile = os.path.join(d, "Caddyfile")
        Path(cls.caddyfile).write_text("{\n\tadmin off\n\thttp_port %d\n\thttps_port %d\n\tskip_install_trust\n}\n\n%s\n%s" % (cls.http, cls.https, block, acme80))
        cls.proc = None

    @classmethod
    def tearDownClass(cls):
        if cls.proc and cls.proc.poll() is None:
            cls.proc.terminate()
            try:
                cls.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                cls.proc.kill()
        shutil.rmtree(cls.d, True)

    def caddy(self, *args):
        return subprocess.run([CADDY, *args], capture_output=True, text=True, env=self.env, timeout=60)

    @classmethod
    def start(cls):
        if cls.proc:
            return
        cls.proc = subprocess.Popen([CADDY, "run", "--config", cls.caddyfile, "--adapter", "caddyfile"], env=cls.env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        end = time.time() + 30
        while time.time() < end:
            if cls.proc.poll() is not None:
                raise AssertionError("caddy exited: " + (cls.proc.stderr.read() or "")[-1500:])
            try:
                socket.create_connection(("127.0.0.1", cls.https), timeout=1).close()
                return
            except OSError:
                time.sleep(0.3)
        raise AssertionError("caddy did not listen within 30 s")

    def url(self):
        return "https://localhost:%d" % self.https

    def get(self, path, method="GET", basic=None):
        return G.fetch(self.url(), path, method, self.cert, basic)

    # ---- the config itself
    def test_01_the_binary_adapts_and_validates_the_rendered_block(self):
        self.assertRegex(self.version, r"^v2\.", "this is not a Caddy 2 binary: " + self.version)
        want = os.environ.get("DFL_CADDY_EXPECT")
        if want:
            self.assertTrue(self.version.lstrip("v").startswith(want), "expected Caddy %s, found %s" % (want, self.version))
        r = self.caddy("adapt", "--config", self.caddyfile, "--adapter", "caddyfile")
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        self.assertIn("basic_auth", r.stdout.replace("authentication", "basic_auth"), "the adapted JSON has no authentication handler at all")
        r = self.caddy("validate", "--config", self.caddyfile, "--adapter", "caddyfile")
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])

    def test_02_fail_closed_a_missing_credentials_file_is_a_config_error(self):
        gone = os.path.join(self.d, "Caddyfile.gone")
        Path(gone).write_text(Path(self.caddyfile).read_text().replace(self.auth, os.path.join(self.d, "no-such-file.caddy")))
        r = self.caddy("validate", "--config", gone, "--adapter", "caddyfile")
        self.assertNotEqual(r.returncode, 0, "Caddy accepted a rehearsal block whose credentials file does not exist: that would be an OPEN site")
        empty = os.path.join(self.d, "empty.caddy"); Path(empty).write_text("")
        Path(gone).write_text(Path(self.caddyfile).read_text().replace(self.auth, empty))
        r = self.caddy("validate", "--config", gone, "--adapter", "caddyfile")
        if r.returncode == 0:                                                        # an empty import is accepted by Caddy: the renderer must be what refuses it
            with self.assertRaises(R.Refused):
                R.render(self.host, "files", empty, self.feed, self.site, self.cert, self.key)

    # ---- the running server
    def test_03_anonymous_callers_are_refused_everywhere_over_trusted_https(self):
        self.start()
        res = G.run(self.url(), self.cert, authed=True, basic=self.user + ":" + self.pw, http_port=self.http)
        for ok, what in res:
            self.assertTrue(ok, what)
        self.assertGreaterEqual(len(res), 10)

    def test_04_the_full_server_rules_hold_for_a_caller_with_the_credentials(self):
        self.start()
        old = dict(RC.CLIENT)
        RC.CLIENT.update(cafile=self.cert, basic=self.user + ":" + self.pw)
        # before_start=True checks the state before the daemon has written its pointer files (they must be 404 and still never cached for long).
        # The shared fixture holds a latest.json for the other tests, so it is set aside for this one check and put back whatever happens
        # (harness correction 2026-12-22: the fixture contradicted the before_start flag; no rule or threshold was changed).
        pointer = Path(self.feed, "latest.json")
        kept = pointer.read_text()
        pointer.unlink()
        try:
            res = RC.http_rules(self.url(), None, 20, True, self.canary)
        finally:
            pointer.write_text(kept)
            RC.CLIENT.update(old)
        bad = [w for ok, w in res if not ok]
        self.assertEqual(bad, [], "\n".join(bad))
        self.assertGreater(len(res), 40)

    def test_05_the_same_rules_over_the_same_server_fail_without_the_credentials(self):
        self.start()
        old = dict(RC.CLIENT)
        RC.CLIENT.update(cafile=self.cert, basic=None)
        try:
            res = RC.http_rules(self.url(), None, 20, True, self.canary)
        finally:
            RC.CLIENT.update(old)
        self.assertTrue([w for ok, w in res if not ok], "the rule checks passed anonymously: the checker does not notice a closed server")

    def test_06_direct_assets_cache_rules_and_private_paths(self):
        self.start()
        b = self.user + ":" + self.pw
        st, h, body = self.get("/", basic=b)
        self.assertEqual(st, 200); self.assertIn(b"<script", body)
        self.assertIn("default-src 'none'", h.get("content-security-policy", "")); self.assertEqual(h.get("x-content-type-options"), "nosniff")
        self.assertIn("noindex", h.get("x-robots-tag", ""))
        assets = sorted(p for p in os.listdir(os.path.join(self.site, "assets")) if p.endswith((".js", ".css")))
        self.assertTrue(assets)
        for name in assets:
            st, h, body = self.get("/assets/" + name, basic=b)
            self.assertEqual(st, 200, name); self.assertTrue(body)
            self.assertEqual(self.get("/assets/" + name)[0], 401, name + " must need the credentials too")
        st, h, _ = self.get("/feed/latest.json", basic=b)
        self.assertEqual((st, h.get("cache-control")), (200, "no-store"))
        st, h, _ = self.get("/feed/releases/e00001/manifest.json", basic=b)
        self.assertEqual(st, 200); self.assertEqual(h.get("cache-control"), "private, max-age=31536000, immutable")
        st, h, _ = self.get("/feed/releases/e00002/manifest.json", basic=b)
        self.assertEqual(st, 404); self.assertEqual(h.get("cache-control"), "no-cache")
        for p in ("/feed/.hidden", "/feed/%2ehidden", "/private/store/CANARY.txt", "/private/", "/monitor/", "/feed/../private/store/plan.json", "/feed/plan.json", "/store/plan.json",
                  "/feed/%2e%2e/private/store/CANARY.txt", "/feed/..%2fprivate%2fstore%2fCANARY.txt", "/feed//..//private/store/CANARY.txt", "/owner", "/owner_control/"):
            st, h, body = self.get(p, basic=b)
            self.assertIn(st, (400, 403, 404), p)
            self.assertNotIn(b"DFL-REHEARSAL-CANARY", body, p); self.assertNotIn(b"dfl-plan", body, p)
        for m in ("POST", "PUT", "DELETE", "PATCH"):
            self.assertEqual(self.get("/feed/latest.json", m, b)[0], 405, m)
            self.assertEqual(self.get("/feed/latest.json", m)[0], 401, m + " anonymous")
        st, h, _ = self.get("/", "HEAD", b)
        self.assertEqual(st, 200)
        st, h, body = self.get("/feed/latest.json", basic=self.user + ":" + self.pw + "x")
        self.assertEqual(st, 401)
        self.assertIn("basic", h.get("www-authenticate", "").lower())

    def test_07_nothing_is_logged_with_credentials(self):
        self.start()
        self.get("/feed/latest.json", basic=self.user + ":" + self.pw)
        self.get("/feed/latest.json", basic=self.user + ":" + self.pw + "x")
        time.sleep(0.5)
        self.proc.poll()
        # stderr is read non-blockingly: whatever Caddy printed so far must not hold the password or its hash
        import select
        out = ""
        while select.select([self.proc.stderr], [], [], 0.2)[0]:
            line = self.proc.stderr.readline()
            if not line:
                break
            out += line
        self.assertNotIn(self.pw, out); self.assertNotIn(self.hash, out)
        self.assertNotIn("Authorization", out)


    # ---- the plain-HTTP challenge block (the only thing served without TLS)
    def plain(self, path, method="GET"):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.http, timeout=10)
        try:
            c.request(method, path, headers={"Host": "localhost:%d" % self.http})
            r = c.getresponse()
            return r.status, dict((k.lower(), v) for k, v in r.getheaders()), r.read()
        finally:
            c.close()

    def test_08_the_challenge_token_is_served_over_plain_http_and_only_it(self):
        self.start()
        st, hd, body = self.plain("/.well-known/acme-challenge/tok-abc123")
        self.assertEqual((st, body), (200, b"tok-abc123.thumbprint-xyz"))
        self.assertIn("no-store", hd.get("cache-control", ""))
        self.assertEqual(self.plain("/.well-known/acme-challenge/missing")[0], 404)
        for path in ("/.well-known/acme-challenge/", "/.well-known/acme-challenge"):
            st, hd, body = self.plain(path)
            self.assertNotIn(b"tok-abc123", body, path)                                # no listing of the challenge folder
            self.assertNotIn("<a href", body.decode("utf-8", "replace"), path)

    def test_09_everything_else_over_plain_http_is_a_redirect_to_the_fixed_https_host_with_no_content(self):
        self.start()
        for path in ("/", "/index.html", "/feed/gate.json", "/latest.json", "/beside.txt", "/.well-known/other.txt", "/private/store/CANARY.txt", "/x?y=1"):
            st, hd, body = self.plain(path)
            self.assertEqual(st, 308, path)
            self.assertEqual(hd.get("location"), "https://localhost:%d%s" % (self.https, path), path)
            self.assertNotIn(b"CANARY", body); self.assertNotIn(b"thumbprint", body)
            self.assertNotIn(b"gate", body)

    def test_10_the_challenge_block_cannot_be_walked_out_of(self):
        self.start()
        for path in ("/.well-known/acme-challenge/../../beside.txt", "/.well-known/acme-challenge/..%2f..%2fbeside.txt", "/.well-known/acme-challenge/%2e%2e/%2e%2e/outside.txt",
                     "/.well-known/acme-challenge/..%5c..%5cbeside.txt", "/.well-known/acme-challenge//..//..//outside.txt"):
            st, hd, body = self.plain(path)
            self.assertNotIn(b"not a challenge file", body, path)
            self.assertNotIn(b"outside the webroot", body, path)

    def test_11_a_wrong_host_header_still_redirects_to_the_fixed_host_never_to_the_header(self):
        import http.client
        self.start()
        c = http.client.HTTPConnection("127.0.0.1", self.http, timeout=10)
        c.request("GET", "/anything", headers={"Host": "evil.example"})
        r = c.getresponse(); r.read(); c.close()
        self.assertIn(r.status, (308, 404, 421))
        self.assertNotIn("evil.example", r.getheader("Location") or "")


if __name__ == "__main__":
    unittest.main()


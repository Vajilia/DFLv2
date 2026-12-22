"""tools/rehearsal_tls_gate.py against stand-in HTTPS servers (tests/rehearsal_tls_standin.py: not Caddy). The gate must pass a closed server and fail every kind of open or untrusted one."""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))
import rehearsal_tls_gate as G
import rehearsal_tls_standin as S

HAVE_OPENSSL = shutil.which("openssl") is not None


@unittest.skipUnless(HAVE_OPENSSL, "no openssl to make a test certificate")
class Gate(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.cert, self.key = S.make_cert(self.d)

    def serve(self, mode, cert=None, key=None):
        srv = S.start(mode, cert or self.cert, key or self.key)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return "https://localhost:%d" % srv.server_address[1]

    def run_gate(self, url, cafile="default", **kw):
        return G.run(url, self.cert if cafile == "default" else cafile, **kw)

    def failed(self, res):
        return [w for ok, w in res if not ok]

    def test_a_closed_server_with_a_trusted_certificate_passes(self):
        url = self.serve("closed")
        res = self.run_gate(url, authed=True, basic=S.USER + ":" + S.PW)
        self.assertEqual(self.failed(res), [])
        self.assertGreaterEqual(len(res), 8)

    def test_an_open_server_fails(self):
        res = self.run_gate(self.serve("open"))
        self.assertTrue(any("anonymous" in w for w in self.failed(res)), res)

    def test_a_401_without_a_challenge_fails_because_a_browser_would_never_ask(self):
        res = self.run_gate(self.serve("nochallenge"))
        self.assertTrue(any("anonymous" in w for w in self.failed(res)), res)

    def test_an_untrusted_certificate_stops_everything_and_there_is_no_bypass(self):
        res = self.run_gate(self.serve("closed"), cafile=None)                  # the system's trust does not know the test certificate
        self.assertEqual(len(res), 1)
        self.assertFalse(res[0][0])
        self.assertIn("no bypass", res[0][1])

    def test_a_certificate_for_another_name_stops_everything(self):
        c, k = S.make_cert(self.d, names="DNS:other.test", cn="other.test")
        url = self.serve("closed", c, k)
        res = G.run(url, c)
        self.assertEqual(len(res), 1)
        self.assertFalse(res[0][0])

    def test_a_certificate_close_to_expiry_fails(self):
        c, k = S.make_cert(self.d, days=1)
        url = self.serve("closed", c, k)
        res = G.run(url, c)
        self.assertTrue(any("hours left" in w for w in self.failed(res)), res)

    def test_a_plain_http_address_is_refused_outright(self):
        res = G.run("http://localhost:1/", None)
        self.assertFalse(res[0][0])

    def test_authed_checks_catch_a_server_that_accepts_the_wrong_password(self):
        url = self.serve("open")
        res = self.run_gate(url, authed=True, basic=S.USER + ":" + S.PW)
        self.assertTrue(any("wrong" in w for w in self.failed(res)), res)

    def test_credentials_are_never_printed(self):
        import io
        import contextlib
        url = self.serve("closed")
        os.environ["DFL_REHEARSAL_BASIC"] = S.USER + ":" + S.PW
        self.addCleanup(os.environ.pop, "DFL_REHEARSAL_BASIC", None)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = G.main(["check", "--url", url, "--cafile", self.cert, "--authed"])
        self.assertEqual(rc, 0, buf.getvalue())
        self.assertNotIn(S.PW, buf.getvalue())


if __name__ == "__main__":
    unittest.main()

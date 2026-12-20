"""The loopback owner page: access rules, what it serves and what a browser keeps."""
import http.client
import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'tests'))
import owner_control as TOOL  # noqa: E402
from test_owner_control import FakeDaemon  # noqa: E402

TOKEN = 'unit-test-token-0123456789abcdef'


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store, self.public, self.guard = [os.path.join(self.tmp.name, x) for x in ('store', 'public', 'guard')]
        for d in (self.store, os.path.join(self.public, 'broadcast'), self.guard):
            os.makedirs(d)
        self.t0 = time.time()
        self.daemon = FakeDaemon(self.store, self.public)
        self.daemon.start(self.t0)
        self.token_file = os.path.join(self.tmp.name, 'token')
        fd = os.open(self.token_file, os.O_WRONLY | os.O_CREAT, 0o600)
        with os.fdopen(fd, 'w') as f:
            f.write(TOKEN + '\n')
        self.beat()
        self.server, self.oc = TOOL.build_server(self.store, self.public, self.guard, self.token_file, 0)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.daemon.die(); self.tmp.cleanup()

    def beat(self):
        p = os.path.join(self.guard, 'heartbeat')
        open(p, 'a').close()
        os.utime(p, None)

    def tick(self):
        self.beat(); self.daemon.tick(time.time())

    def call(self, method, path, body=None, token=TOKEN, host=None, origin='same', headers=None):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        h = {'Host': host or '127.0.0.1:%d' % self.port}
        if token is not None:
            h['X-Owner-Token'] = token
        if origin == 'same' and method == 'POST':
            h['Origin'] = 'http://127.0.0.1:%d' % self.port
        elif origin not in ('same', None):
            h['Origin'] = origin
        h.update(headers or {})
        raw = json.dumps(body).encode() if body is not None else b''
        if method == 'POST':
            h['Content-Type'] = 'application/json'
        c.request(method, path, raw or None, h)
        r = c.getresponse(); data = r.read(); c.close()
        return r.status, dict(r.getheaders()), data


class OwnerHttp(Base):
    def test_it_listens_on_loopback_only(self):
        self.assertEqual(self.server.server_address[0], '127.0.0.1')

    def test_no_token_or_a_wrong_token_changes_nothing_and_never_locks_the_owner_out(self):
        for tok in (None, '', 'wrong', TOKEN[:-1], TOKEN + 'x'):
            self.assertEqual(self.call('POST', '/api/pause', {}, token=tok)[0], 401)
            self.assertEqual(self.call('GET', '/api/status', token=tok)[0], 401)
        self.assertFalse(os.path.exists(os.path.join(self.store, 'PAUSE')))
        s, _, b = self.call('POST', '/api/pause', {})
        self.assertEqual(s, 200)
        self.assertTrue(os.path.exists(os.path.join(self.store, 'PAUSE')))

    def test_another_host_or_origin_is_refused_even_with_the_token(self):
        self.assertEqual(self.call('GET', '/api/status', host='evil.example:%d' % self.port)[0], 403)
        self.assertEqual(self.call('GET', '/', host='evil.example')[0], 403)
        for origin in ('http://evil.example', 'null', None):
            self.assertEqual(self.call('POST', '/api/pause', {}, origin=origin)[0], 403)
        self.assertFalse(os.path.exists(os.path.join(self.store, 'PAUSE')))

    def test_the_resume_is_refused_when_stale_unsupervised_or_not_ours_and_says_why(self):
        self.call('POST', '/api/pause', {}); self.tick()
        s, _, b = self.call('GET', '/api/status'); st = json.loads(b)
        self.assertEqual((st['requested'], st['confirmed'], st['can_resume']), ('pause', 'paused', True))
        s, _, b = self.call('POST', '/api/resume', {'after_seq': st['seq'] - 1})
        self.assertEqual(s, 409); self.assertIn('stale', json.loads(b)['error'])
        open(os.path.join(self.guard, 'TRIPPED'), 'w').close()
        s, _, b = self.call('POST', '/api/resume', {'after_seq': st['seq']})
        self.assertEqual(s, 423)
        os.unlink(os.path.join(self.guard, 'TRIPPED')); self.beat()
        s, _, b = self.call('POST', '/api/resume', {'after_seq': st['seq']})
        self.assertEqual(s, 200); self.assertEqual(json.loads(b)['confirmed'], 'not yet')
        for bad in ({}, {'after_seq': 'x'}, [1]):
            self.assertIn(self.call('POST', '/api/resume', bad)[0], (400, 409))

    def test_what_the_page_serves_holds_no_secret_and_keeps_nothing_in_the_browser(self):
        for path in ('/', '/owner.js', '/owner.css'):
            s, h, b = self.call('GET', path, token=None)
            self.assertEqual(s, 200)
            self.assertNotIn(TOKEN.encode(), b)
            self.assertIn("default-src 'none'", h['Content-Security-Policy'])
            self.assertEqual(h['Cache-Control'], 'no-store')
        js = self.call('GET', '/owner.js', token=None)[2].decode()
        for banned in ('localStorage', 'sessionStorage', 'document.cookie', 'indexedDB', 'location.hash', 'location.search', 'history.'):
            self.assertNotIn(banned, js)
        self.assertIn("credentials: 'same-origin'", js)             # only this origin's own sign-in cookie (set by a sign-in layer in front, never by this page) can ride along; never another origin's
        self.assertNotIn("credentials: 'include'", js)
        self.assertNotIn("credentials: 'omit'", js)
        page = self.call('GET', '/', token=None)[2].decode()
        self.assertNotIn('site/assets', page); self.assertEqual(re.findall(r'(?:src|href)="([^"]+)"', page), ['/owner.css', '/owner.js'])
        self.assertIn('type="password"', page)
        # a token in the address is ignored, never used
        self.assertEqual(self.call('GET', '/api/status?token=' + TOKEN, token=None)[0], 401)

    def test_the_public_tree_and_the_site_bundle_hold_nothing_of_the_control(self):
        self.call('POST', '/api/pause', {})
        for base in (Path(self.public), ROOT / 'site'):
            for f in base.rglob('*'):
                if f.is_file() and f.suffix in ('.js', '.html', '.json', '.css'):
                    t = f.read_text(errors='replace')
                    self.assertNotIn('owner_control', t, f)
                    self.assertNotIn('X-Owner-Token', t, f)

    def test_the_token_is_in_no_record_the_control_writes(self):
        self.call('POST', '/api/pause', {}); self.call('GET', '/api/status', token='wrong-token-value')
        for f in Path(self.store).rglob('*'):
            if f.is_file():
                self.assertNotIn(TOKEN.encode(), f.read_bytes(), f)
                self.assertNotIn(b'wrong-token-value', f.read_bytes(), f)


try:
    from playwright.sync_api import sync_playwright
except ImportError:                                   # pragma: no cover
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, 'playwright is not installed')
class OwnerBrowser(Base):
    def test_the_page_pauses_and_resumes_and_keeps_no_token_in_the_browser(self):
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            ctx = b.new_context(); p = ctx.new_page()
            errors = []
            p.on('pageerror', lambda e: errors.append(str(e)))
            p.on('console', lambda m: m.type == 'error' and errors.append(m.text))
            url = 'http://127.0.0.1:%d/' % self.port
            def until(fn, what, timeout=8.0):
                end = time.time() + timeout
                while time.time() < end:
                    if fn():
                        return
                    time.sleep(0.1)
                self.fail('timed out waiting for ' + what)
            p.goto(url)
            p.fill('#token', 'not-the-token'); p.click('#auth button')
            until(lambda: 'not accepted' in p.inner_text('#msg'), 'the refusal')
            self.assertTrue(p.locator('#panel').is_hidden())
            p.fill('#token', TOKEN); p.click('#auth button')
            p.wait_for_selector('#panel:not([hidden])', timeout=8000)
            self.assertEqual(p.inner_text('#req'), 'Running')
            self.assertTrue(p.locator('#resume').is_disabled())
            p.click('#pause')
            until(lambda: p.inner_text('#req').startswith('Paused'), 'paused')
            self.assertEqual(p.inner_text('#conf'), 'not yet', 'requested is not confirmed until the broadcast says so')
            self.tick()
            until(lambda: p.inner_text('#conf') == 'paused', 'confirmed paused')
            self.assertEqual(p.inner_text('#pub'), 'yes')
            self.assertTrue(p.locator('#resume').is_enabled())
            p.click('#resume')
            until(lambda: p.inner_text('#req') == 'Running', 'running requested')
            self.tick()
            until(lambda: p.inner_text('#conf') == 'running', 'confirmed running')
            # nothing is kept
            self.assertEqual(p.evaluate('localStorage.length + sessionStorage.length + document.cookie.length'), 0)
            self.assertEqual(ctx.cookies(), [])
            self.assertNotIn(TOKEN, p.url)
            self.assertNotIn(TOKEN, p.content())
            self.assertEqual([e for e in errors if '401' not in e], [])          # the one wrong-token attempt logs its own 401
            b.close()


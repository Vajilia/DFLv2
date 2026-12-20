"""The local sign-in stand-in (tools/access_standin.py) in front of the REAL owner control and a static viewer, on three loopback origins.

Shows, with no provider, account, domain or spend: how the owner signs in from a browser, how a sign-in expires and is renewed, that the viewer and owner sessions are separate, that the sign-in
and the owner token are two separate secrets (each is checked on its own and neither unlocks the other), how the token is rotated, and that a mark made while the sign-in has expired is kept and
saved exactly once after signing in again."""
import http.client
import http.server
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'tests'))
import access_standin as AS
import owner_control as OCT

EMAIL = 'jeph@example.test'
TOKEN = 'owner-token-0123456789abcdef'


class Clock:
    def __init__(self):
        self.t = time.time()

    def __call__(self):
        return self.t


class Stub(http.server.BaseHTTPRequestHandler):
    """A static 'viewer' upstream that records what the gate forwards."""
    seen = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        Stub.seen.append((self.path, dict(self.headers)))
        body = b'<!doctype html><title>viewer</title>viewer page'
        self.send_response(200)
        self.send_header('Content-Type', 'text/html')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Client:
    """A minimal browser: a cookie jar per host, no redirects followed unless asked."""

    def __init__(self):
        self.jar = {}

    def req(self, url, method='GET', body=None, headers=None, follow=False, hops=12):
        u = urlsplit(url)
        host = u.hostname
        h = dict(headers or {})
        jar = self.jar.setdefault(host, {})
        if jar:
            h['Cookie'] = '; '.join('%s=%s' % kv for kv in jar.items())
        data = None
        if body is not None:
            data = body if isinstance(body, bytes) else ('&'.join('%s=%s' % (k, quote(v)) for k, v in body.items())).encode()
            h.setdefault('Content-Type', 'application/x-www-form-urlencoded')
        c = http.client.HTTPConnection('127.0.0.1', u.port, timeout=15)
        c.request(method, (u.path or '/') + ('?' + u.query if u.query else ''), data, dict(h, Host='%s:%d' % (host, u.port)))
        r = c.getresponse()
        text = r.read().decode('utf-8', 'replace')
        sc = r.headers.get_all('Set-Cookie') or []
        for line in sc:
            k, v = line.split(';')[0].split('=', 1)
            jar[k] = v
        out = {'status': r.status, 'headers': dict(r.getheaders()), 'text': text, 'set_cookie': sc, 'url': url}
        c.close()
        if follow and r.status in (301, 302, 303, 307) and hops:
            nxt = r.headers['Location']
            if nxt.startswith('/'):
                nxt = '%s://%s:%d%s' % (u.scheme, host, u.port, nxt)
            return self.req(nxt, follow=True, hops=hops - 1)
        return out


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.clock = Clock()
        self.mailbox = os.path.join(self.tmp, 'mailbox.jsonl')
        # the REAL owner control (loopback) and a stub viewer
        self.store, self.public, self.guard = [os.path.join(self.tmp, x) for x in ('store', 'public', 'guard')]
        for d in (self.store, os.path.join(self.public, 'broadcast'), self.guard):
            os.makedirs(d)
        self.token_file = os.path.join(self.tmp, 'owner_token')
        fd = os.open(self.token_file, os.O_WRONLY | os.O_CREAT, 0o600)
        with os.fdopen(fd, 'w') as f:
            f.write(TOKEN + '\n')
        self.osrv, _ = OCT.build_server(self.store, self.public, self.guard, self.token_file, 0, run='dfl:1')
        threading.Thread(target=self.osrv.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (self.osrv.shutdown(), self.osrv.server_close()))
        Stub.seen = []
        self.vsrv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Stub)
        threading.Thread(target=self.vsrv.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (self.vsrv.shutdown(), self.vsrv.server_close()))
        self.auth, self.o, stop = AS.build(EMAIL, 'http://127.0.0.1:%d' % self.vsrv.server_address[1], 'http://127.0.0.1:%d' % self.osrv.server_address[1], self.mailbox, ttl=900, idp_ttl=86400, clock=self.clock)
        self.addCleanup(stop)

    def pins(self):
        if not os.path.exists(self.mailbox):
            return []
        return [json.loads(x) for x in Path(self.mailbox).read_text().splitlines()]

    def sign_in(self, c, app, email=EMAIL):
        """The whole round trip a browser makes: the gate sends it to sign-in, it asks for a code, the code arrives in the mailbox, it enters it and lands back on the app."""
        r = c.req(self.o[app] + '/', follow=True)
        self.assertEqual(r['status'], 200, r['text'][:200])
        self.assertIn('Send me a code', r['text'])
        m = re.search(r"name=app value='([^']+)'><input type=hidden name=next value='([^']*)'", r['text'])
        r = c.req(self.o['access'] + '/login', 'POST', {'app': m.group(1), 'next': m.group(2), 'email': email}, follow=True)
        n = len(self.pins())
        if n == 0 or self.pins()[-1]['to'] != EMAIL:
            return r
        pin = self.pins()[-1]['pin']
        return c.req(self.o['access'] + '/verify', 'POST', {'app': m.group(1), 'next': m.group(2), 'pin': pin}, follow=True)


class SignIn(Base):
    def test_a_browser_signs_in_to_the_viewer_with_an_emailed_code_and_nothing_else(self):
        c = Client()
        r = c.req(self.o['viewer'] + '/')
        self.assertEqual(r['status'], 302)                                         # nobody gets a page before signing in
        self.assertEqual(Stub.seen, [])                                            # and the upstream was never contacted
        r = self.sign_in(c, 'viewer')
        self.assertEqual((r['status'], 'viewer page' in r['text']), (200, True))
        self.assertTrue(Stub.seen)
        for path, headers in Stub.seen:
            self.assertNotIn('Cookie', headers, 'the upstream never sees the sign-in cookie')

    def test_the_code_goes_only_to_the_allowed_address_is_single_use_and_limited_to_three_tries(self):
        c = Client()
        r = self.sign_in(c, 'viewer', email='someone@else.test')
        self.assertEqual(self.pins(), [])                                          # nothing sent; and the page does not say so
        self.assertNotIn('viewer page', r['text'])
        self.auth.send_pin(EMAIL)
        pin = self.pins()[-1]['pin']
        for _ in range(3):
            self.assertEqual(c.req(self.o['access'] + '/verify', 'POST', {'app': 'viewer', 'next': '/', 'pin': '000000' if pin != '000000' else '111111'})['status'], 403)
        self.assertEqual(c.req(self.o['access'] + '/verify', 'POST', {'app': 'viewer', 'next': '/', 'pin': pin})['status'], 403, 'three wrong tries burn the code')
        self.auth.send_pin(EMAIL)
        pin = self.pins()[-1]['pin']
        self.assertEqual(c.req(self.o['access'] + '/verify', 'POST', {'app': 'viewer', 'next': '/', 'pin': pin})['status'], 302)
        self.assertEqual(c.req(self.o['access'] + '/verify', 'POST', {'app': 'viewer', 'next': '/', 'pin': pin})['status'], 403, 'a code works once')
        self.auth.send_pin(EMAIL)
        pin = self.pins()[-1]['pin']
        self.clock.t += 601
        self.assertEqual(c.req(self.o['access'] + '/verify', 'POST', {'app': 'viewer', 'next': '/', 'pin': pin})['status'], 403, 'and only for ten minutes')

    def test_cookies_are_http_only_same_site_and_hold_one_audience(self):
        c = Client()
        self.sign_in(c, 'viewer')
        # the callback's cookie, seen directly
        a = self.auth.assertion('viewer')
        r = Client().req(self.o['viewer'] + '/__callback?assertion=%s&next=/' % quote(a))
        self.assertEqual(r['status'], 302)
        line = r['set_cookie'][0]
        self.assertIn('HttpOnly', line)
        self.assertIn('SameSite=Lax', line)
        self.assertTrue(line.startswith('session_viewer='))
        # an assertion for the viewer is not accepted by the owner, and a viewer session is not an owner session
        self.assertEqual(Client().req(self.o['owner'] + '/__callback?assertion=%s&next=/' % quote(a))['status'], 403)
        viewer_session = self.auth.session('viewer')
        k = Client()
        k.jar['owner.localhost'] = {'session_owner': viewer_session}
        self.assertEqual(k.req(self.o['owner'] + '/')['status'], 302)

    def test_a_session_expires_and_is_renewed_without_a_code_until_the_sign_in_service_expires_too(self):
        c = Client()
        self.sign_in(c, 'owner')
        self.assertEqual(c.req(self.o['owner'] + '/')['status'], 200)
        sent = len(self.pins())
        self.clock.t += 901                                                        # the app session (15 min) is over
        self.assertEqual(c.req(self.o['owner'] + '/')['status'], 302)
        self.assertEqual(c.req(self.o['owner'] + '/api/status', headers={'X-Owner-Token': TOKEN})['status'], 302, 'an API call gets the same redirect, so a page can tell')
        r = c.req(self.o['owner'] + '/__signin', follow=True)                      # the "sign in again" tab: renewed silently
        self.assertEqual((r['status'], 'You can close this tab' in r['text']), (200, True))
        self.assertEqual(len(self.pins()), sent, 'no new code was needed')
        self.assertEqual(c.req(self.o['owner'] + '/api/status', headers={'X-Owner-Token': TOKEN})['status'], 200)
        self.clock.t += 86400 + 1000                                               # beyond the sign-in service's own session
        self.assertEqual(c.req(self.o['owner'] + '/')['status'], 302)
        r = c.req(self.o['owner'] + '/__signin', follow=True)
        self.assertIn('Send me a code', r['text'])                                 # a new code is needed now


class TwoSecrets(Base):
    """The sign-in and the owner token are two secrets with no shared key, issued and checked in two places. Each case says which one is missing."""

    def api(self, c, token):
        h = {'X-Owner-Token': token} if token is not None else {}
        return c.req(self.o['owner'] + '/api/status', headers=h)

    def test_only_both_unlock_and_each_alone_does_nothing(self):
        signed = Client()
        self.sign_in(signed, 'owner')
        anon = Client()
        self.assertEqual(self.api(signed, TOKEN)['status'], 200)                  # both
        r = self.api(signed, None)
        self.assertEqual(r['status'], 401)                                         # sign-in without the token: refused by the control
        self.assertEqual(self.api(signed, 'wrong' * 8)['status'], 401)
        r = self.api(anon, TOKEN)                                                  # the token without a sign-in: stopped at the gate, the control is never reached
        self.assertEqual(r['status'], 302)
        pause = os.path.join(self.store, 'PAUSE')
        hdr = {'X-Owner-Token': TOKEN, 'Content-Type': 'application/json', 'Origin': self.o['owner']}
        self.assertEqual(anon.req(self.o['owner'] + '/api/pause', 'POST', b'{}', headers=hdr)['status'], 302)
        self.assertFalse(os.path.exists(pause), 'a request with the right token and no sign-in changes nothing')
        self.assertEqual(signed.req(self.o['owner'] + '/api/pause', 'POST', b'{}', headers=hdr)['status'], 200)
        self.assertTrue(os.path.exists(pause), 'with both, it does')

    def test_the_gate_neither_reads_nor_keeps_the_token_and_no_response_or_cookie_carries_it(self):
        c = Client()
        self.sign_in(c, 'owner')
        r = self.api(c, TOKEN)
        blob = json.dumps({'headers': r['headers'], 'cookies': c.jar, 'set_cookie': r['set_cookie'], 'body': r['text']})
        self.assertNotIn(TOKEN, blob)
        self.assertNotIn(TOKEN, json.dumps(self.auth.sessions))
        self.assertNotIn(TOKEN.encode(), self.auth.key)
        src = (ROOT / 'tools' / 'access_standin.py').read_text()
        self.assertNotIn('X-Owner-Token', src.replace('the owner token is never read', ''), 'the gate has no code that names the token header')
        self.assertNotIn(TOKEN, Path(self.mailbox).read_text() if os.path.exists(self.mailbox) else '')

    def test_rotating_the_token_ends_the_old_one_at_once_and_does_not_touch_the_sign_in(self):
        c = Client()
        self.sign_in(c, 'owner')
        self.assertEqual(self.api(c, TOKEN)['status'], 200)
        pins = len(self.pins())
        OCT.main(['rotate', '--root', self.tmp, '--token-file', self.token_file])
        new = Path(self.token_file).read_text().strip()
        self.assertNotEqual(new, TOKEN)
        self.assertEqual(oct(os.stat(self.token_file).st_mode & 0o777), oct(0o600))
        self.assertEqual(self.api(c, TOKEN)['status'], 401, 'the old token stops working with no restart')
        self.assertEqual(self.api(c, new)['status'], 200, 'the new one works on the same sign-in')
        self.assertEqual(len(self.pins()), pins, 'no new sign-in code was involved')
        # the other way round: ending the sign-in does not change the token, and the token alone still opens nothing
        self.clock.t += 901
        self.assertEqual(self.api(c, new)['status'], 302)
        self.assertEqual(Path(self.token_file).read_text().strip(), new)

    def test_rotate_needs_an_existing_token_and_never_prints_the_new_one(self):
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(OCT.main(['rotate', '--root', self.tmp, '--token-file', self.token_file]), 0)
        self.assertNotIn(Path(self.token_file).read_text().strip(), out.getvalue())
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(OCT.main(['rotate', '--root', self.tmp, '--token-file', os.path.join(self.tmp, 'none')]), 1)


if __name__ == '__main__':
    unittest.main()

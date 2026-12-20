#!/usr/bin/env python3
"""A LOCAL STAND-IN for a hosted sign-in layer (identity-aware access proxy) so the browser access design can be shown and tested without any provider, account, domain or spend.

  access_standin.py --email E --viewer-upstream URL --owner-upstream URL [--ttl S] [--idp-ttl S] [--mailbox FILE] [--ports A,V,O]

It listens on three LOOPBACK-ONLY names that a browser resolves to 127.0.0.1 without any setup (*.localhost), so they are three distinct origins:
  access.localhost:A   the sign-in page (stands in for the hosted sign-in service)
  viewer.localhost:V   a gate in front of the viewer (static site) upstream
  owner.localhost:O    a gate in front of the owner control upstream (loopback), a SEPARATE policy: its own audience and its own session cookie.
What it does, the way the hosted layer does:
  1. sign-in by emailed one-time PIN to ONE allowed address (the PIN goes to --mailbox, a file, where an email would go; never into a page or a log line);
  2. a signed, short-lived assertion for ONE application (audience), exchanged on that application's own name for a session cookie that holds only that audience;
  3. a viewer session is never accepted by the owner gate and the other way round;
  4. an expired session: a navigation is redirected to sign-in; an API call gets the same redirect (a browser fetch with redirect:'manual' sees an opaque redirect);
  5. the sign-in service's own session (--idp-ttl) lets a returning session be renewed without a new PIN until it too expires.
It adds NOTHING to what the upstream sees except the request itself: the owner token is never read, stored or forwarded by anything here, and the upstream, not this gate, decides whether a
token is right. Cookies are HttpOnly and SameSite=Lax; they are not Secure ONLY because this stand-in speaks http on loopback (a hosted layer would be https and Secure).
This is a test fixture. It is not a security product, it never listens beyond 127.0.0.1, and nothing here is deployed or provisioned."""
import argparse
import base64
import hashlib
import hmac
import html
import http.client
import http.server
import json
import os
import secrets
import socketserver
import sys
import threading
import time
from urllib.parse import parse_qs, quote, urlsplit

TOKEN_RE_OK = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-."


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class Authority:
    """The sign-in service's state: its key (never shared with an application's upstream), PINs, its own session, and the clock (injectable for tests)."""

    def __init__(self, email, mailbox, ttl, idp_ttl, clock=time.time, pin_ttl=600, tries=3):
        self.email, self.mailbox, self.ttl, self.idp_ttl, self.clock, self.pin_ttl, self.max_tries = email.lower(), mailbox, ttl, idp_ttl, clock, pin_ttl, tries
        self.key = secrets.token_bytes(32)
        self.lock = threading.Lock()
        self.pin = None
        self.sessions = {}                       # sign-in service session id -> expiry

    def sign(self, obj):
        body = b64(json.dumps(obj, sort_keys=True).encode())
        return body + "." + b64(hmac.new(self.key, body.encode(), hashlib.sha256).digest())

    def read(self, blob, aud, kind):
        try:
            body, sig = blob.split(".")
            if not hmac.compare_digest(unb64(sig), hmac.new(self.key, body.encode(), hashlib.sha256).digest()):
                return None
            o = json.loads(unb64(body))
        except (ValueError, TypeError, AttributeError):
            return None
        if o.get("k") != kind or o.get("aud") != aud or float(o.get("exp", 0)) <= self.clock():
            return None
        return o

    def send_pin(self, email):
        """Only the allowed address gets a PIN; the answer to the asker is the same either way (no hint which addresses exist)."""
        if email.strip().lower() != self.email:
            return
        with self.lock:
            self.pin = {"pin": "%06d" % secrets.randbelow(10 ** 6), "exp": self.clock() + self.pin_ttl, "tries": 0}
            line = json.dumps({"to": self.email, "pin": self.pin["pin"], "at": self.clock()})
        with open(self.mailbox, "a") as f:
            f.write(line + "\n")

    def verify_pin(self, pin):
        with self.lock:
            p = self.pin
            if not p or p["exp"] <= self.clock() or p["tries"] >= self.max_tries:
                self.pin = None
                return None
            p["tries"] += 1
            if not hmac.compare_digest(p["pin"], (pin or "").strip()):
                return None
            self.pin = None                                              # single use
            sid = secrets.token_urlsafe(24)
            self.sessions[sid] = self.clock() + self.idp_ttl
            return sid

    def idp_ok(self, sid):
        with self.lock:
            exp = self.sessions.get(sid or "")
            if exp is None or exp <= self.clock():
                self.sessions.pop(sid or "", None)
                return False
            return True

    def assertion(self, aud):
        return self.sign({"k": "assertion", "aud": aud, "exp": self.clock() + 60, "n": secrets.token_hex(8)})

    def session(self, aud):
        return self.sign({"k": "session", "aud": aud, "sub": self.email, "exp": self.clock() + self.ttl})


def cookies(h):
    out = {}
    for part in (h.headers.get("Cookie") or "").split(";"):
        if "=" in part:
            k, v = part.strip().split("=", 1)
            out[k] = v
    return out


def page(title, body):
    return ("<!doctype html><meta charset=utf-8><title>%s</title><body style='font:16px system-ui;max-width:30rem;margin:3rem auto'><h1>%s</h1>%s" % (html.escape(title), html.escape(title), body)).encode()


def safe_next(n):
    return n if isinstance(n, str) and n.startswith("/") and not n.startswith("//") and "\\" not in n and len(n) < 400 else "/"


def make_access_handler(auth, hosts):
    class H(http.server.BaseHTTPRequestHandler):
        server_version = "standin"

        def log_message(self, *a):
            pass

        def _send(self, code, body=b"", ctype="text/html; charset=utf-8", headers=()):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            for k, v in headers:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _redirect(self, to, headers=()):
            self.send_response(302)
            self.send_header("Location", to)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            for k, v in headers:
                self.send_header(k, v)
            self.end_headers()

        def do_GET(self):
            u = urlsplit(self.path)
            q = parse_qs(u.query)
            app = (q.get("app") or [""])[0]
            nxt = safe_next((q.get("next") or ["/"])[0])
            if u.path == "/authorize" and app in hosts:
                if auth.idp_ok(cookies(self).get("idp")):               # a returning visitor: renewed with no new PIN
                    return self._redirect("%s/__callback?assertion=%s&next=%s" % (hosts[app], quote(auth.assertion(app)), quote(nxt)))
                return self._redirect("/login?app=%s&next=%s" % (app, quote(nxt)))
            if u.path == "/login" and app in hosts:
                body = ("<form method=post action='/login'><input type=hidden name=app value='%s'><input type=hidden name=next value='%s'>"
                        "<p><label>Your email <input name=email type=email autocomplete=email required></label></p><button>Send me a code</button></form>") % (html.escape(app), html.escape(nxt))
                return self._send(200, page("Sign in", body))
            self._send(404, page("Not found", ""))

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            f = {k: v[0] for k, v in parse_qs(self.rfile.read(min(n, 4096)).decode("utf-8", "replace")).items()}
            app, nxt = f.get("app", ""), safe_next(f.get("next", "/"))
            if app not in hosts:
                return self._send(400, page("Bad request", ""))
            if self.path == "/login":
                auth.send_pin(f.get("email", ""))
                body = ("<p>If that address may sign in, a code was sent.</p><form method=post action='/verify'><input type=hidden name=app value='%s'><input type=hidden name=next value='%s'>"
                        "<p><label>Code <input name=pin inputmode=numeric autocomplete=one-time-code required></label></p><button>Continue</button></form>") % (html.escape(app), html.escape(nxt))
                return self._send(200, page("Enter the code", body))
            if self.path == "/verify":
                sid = auth.verify_pin(f.get("pin", ""))
                if not sid:
                    return self._send(403, page("That code was not accepted", "<p>Start again.</p>"))
                return self._redirect("/authorize?app=%s&next=%s" % (app, quote(nxt)), [("Set-Cookie", "idp=%s; Path=/; HttpOnly; SameSite=Lax; Max-Age=%d" % (sid, auth.idp_ttl))])
            self._send(404, page("Not found", ""))
    return H


def make_gate_handler(auth, app, access_origin, upstream, own_origin):
    up = urlsplit(upstream)

    class G(http.server.BaseHTTPRequestHandler):
        server_version = "standin"
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _redirect(self, to, extra=()):
            self.send_response(302)
            self.send_header("Location", to)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            for k, v in extra:
                self.send_header(k, v)
            self.end_headers()

        def _send(self, code, body, ctype="text/html; charset=utf-8", extra=()):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            for k, v in extra:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _signed_in(self):
            return auth.read(cookies(self).get("session_" + app, ""), app, "session")

        def _handle(self):
            n = int(self.headers.get("Content-Length") or 0)
            self.body = self.rfile.read(n) if n else None                 # always consumed, whatever the answer (a kept-alive connection must not read it as the next request)
            u = urlsplit(self.path)
            if u.path == "/__callback":                                   # the one URL on this name that trades an assertion for a session cookie
                q = parse_qs(u.query)
                a = auth.read((q.get("assertion") or [""])[0], app, "assertion")
                if not a:
                    return self._send(403, page("Sign-in failed", "<p>Start again.</p>"))
                return self._redirect(safe_next((q.get("next") or ["/"])[0]), [("Set-Cookie", "session_%s=%s; Path=/; HttpOnly; SameSite=Lax; Max-Age=%d" % (app, auth.session(app), auth.ttl))])
            if u.path == "/__signin":                                     # a page asks to sign in again in another tab, which then closes itself
                return self._redirect("%s/authorize?app=%s&next=%s" % (access_origin, app, quote("/__done")))
            if u.path == "/__done":
                if not self._signed_in():
                    return self._redirect("/__signin")
                return self._send(200, page("Signed in", "<p>You can close this tab.</p><script>window.close()</script>"))
            if not self._signed_in():
                return self._redirect("%s/authorize?app=%s&next=%s" % (access_origin, app, quote(self.path if self.path.startswith("/") else "/")))
            self._forward()

        def _forward(self):
            body = self.body
            hdr = {k: v for k, v in self.headers.items() if k.lower() not in ("host", "cookie", "connection", "content-length", "accept-encoding")}
            hdr["Host"] = "%s:%d" % (up.hostname, up.port or 80)
            hdr["Origin"] = hdr.get("Origin") and "%s://%s:%d" % (up.scheme, up.hostname, up.port or 80)       # the upstream sees itself as the origin: the gate is the only thing in between
            if hdr["Origin"] is None:
                hdr.pop("Origin")
            c = http.client.HTTPConnection(up.hostname, up.port or 80, timeout=20)
            try:
                c.request(self.command, self.path, body, hdr)
                r = c.getresponse()
                data = r.read()
            except OSError:
                return self._send(502, page("The service cannot be reached", ""))
            finally:
                c.close()
            self.send_response(r.status)
            for k, v in r.getheaders():
                if k.lower() not in ("transfer-encoding", "connection", "content-length", "server", "date"):
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do_HEAD = _handle

    return G


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def build(email, viewer_upstream, owner_upstream, mailbox, ttl=900, idp_ttl=86400, ports=(0, 0, 0), clock=time.time):
    """Start the three loopback listeners. Returns (authority, origins, stop). origins = {'access','viewer','owner'} as http://NAME.localhost:PORT."""
    auth = Authority(email, mailbox, ttl, idp_ttl, clock)
    sa, sv, so = (Server(("127.0.0.1", p), http.server.BaseHTTPRequestHandler) for p in ports)
    origins = {"access": "http://access.localhost:%d" % sa.server_address[1], "viewer": "http://viewer.localhost:%d" % sv.server_address[1], "owner": "http://owner.localhost:%d" % so.server_address[1]}
    sa.RequestHandlerClass = make_access_handler(auth, {"viewer": origins["viewer"], "owner": origins["owner"]})
    sv.RequestHandlerClass = make_gate_handler(auth, "viewer", origins["access"], viewer_upstream, origins["viewer"])
    so.RequestHandlerClass = make_gate_handler(auth, "owner", origins["access"], owner_upstream, origins["owner"])
    threads = [threading.Thread(target=s.serve_forever, daemon=True) for s in (sa, sv, so)]
    for t in threads:
        t.start()

    def stop():
        for s in (sa, sv, so):
            s.shutdown()
            s.server_close()
    return auth, origins, stop


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--email", required=True)
    ap.add_argument("--viewer-upstream", required=True)
    ap.add_argument("--owner-upstream", required=True)
    ap.add_argument("--mailbox", default="mailbox.jsonl")
    ap.add_argument("--ttl", type=int, default=900)
    ap.add_argument("--idp-ttl", type=int, default=86400)
    ap.add_argument("--ports", default="0,0,0")
    a = ap.parse_args(argv)
    ports = tuple(int(x) for x in a.ports.split(","))
    auth, origins, stop = build(a.email, a.viewer_upstream, a.owner_upstream, a.mailbox, a.ttl, a.idp_ttl, ports)
    print(json.dumps(origins), flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())

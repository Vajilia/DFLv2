#!/usr/bin/env python3
"""The league owner's private pause/resume page for the whole broadcast (a LOOPBACK-ONLY prototype).

  owner_control.py init  --root R                         create the access token file (mode 0600) and print where it is
  owner_control.py serve --root R --public P --guard DIR  [--port N] [--deadline T] [--token-file F]

It listens on 127.0.0.1 only (there is no option to listen elsewhere) and is NOT part of the public site: it serves its own tiny page, with no files from site/assets.
Actual hosting, reachability from the owner's own devices and cost are separate decisions and are not made here. The logic is src/dflsite/owner_control.py.

Access: every API call carries the token in the X-Owner-Token header. The page asks for it in a password box and keeps it in memory only: it is never in an address,
a cookie, browser storage, a served file or a log line. Wrong or missing token: 401 after a short delay for that request only (no global lockout, so the owner can
always pause). Every request must carry a Host naming this listener, and every change must come from the page's own origin.
"""
import argparse
import hmac
import json
import os
import secrets
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from dflsite import owner_control as OC  # noqa: E402

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>DFL owner control</title><link rel="stylesheet" href="/owner.css"></head><body><main>
<h1>Broadcast control</h1>
<p class="muted">Private. This pauses and resumes the broadcast for every viewer.</p>
<form id="auth" autocomplete="off"><label>Access token <input id="token" type="password" autocomplete="off" spellcheck="false"></label> <button type="submit">Unlock</button></form>
<p id="msg" role="status"></p>
<section id="panel" hidden>
<table><tr><th>Requested</th><td id="req"></td></tr><tr><th>Confirmed by the broadcast</th><td id="conf"></td></tr><tr><th>Published to viewers</th><td id="pub"></td></tr>
<tr><th>Clock</th><td id="clock"></td></tr></table>
<p class="muted" id="note"></p>
<p><button id="pause" type="button">Pause the broadcast</button> <button id="resume" type="button">Resume the broadcast</button></p>
<p id="why" class="muted"></p>
</section></main><script src="/owner.js"></script></body></html>
"""

CSS = """body{font:16px/1.5 system-ui,sans-serif;background:#0b130e;color:#e8f0ea;margin:0}main{max-width:36rem;margin:2rem auto;padding:0 1rem}
h1{margin:.2em 0}.muted{color:#9bb3a2}th{text-align:left;padding-right:1rem}td,th{padding:.2rem 0}
button{font:inherit;padding:.5rem 1rem;border-radius:6px;border:1px solid #4a6;background:#143;color:#fff}button:disabled{opacity:.45}#resume{border-color:#fc3}
input{font:inherit;padding:.4rem;background:#fff;color:#000;border-radius:4px}"""

JS = r"""(function () {
  'use strict';
  var token = '', seq = null, timer = 0;
  function $(id) { return document.getElementById(id); }
  function api(method, path, body) {
    return fetch(path, {method: method, cache: 'no-store', credentials: 'omit', headers: {'X-Owner-Token': token, 'Content-Type': 'application/json'}, body: body ? JSON.stringify(body) : undefined})
      .then(function (r) { return r.json().then(function (j) { return {status: r.status, body: j}; }); });
  }
  function show(s) {
    seq = s.seq;
    $('panel').hidden = false;
    $('req').textContent = s.requested === 'pause' ? 'Paused' + (s.pause_owned_here ? '' : ' (not by this page)') : 'Running';
    $('conf').textContent = s.confirmed;
    $('pub').textContent = s.published;
    $('clock').textContent = (s.clock_state || 'unknown') + (s.position != null ? ', position ' + s.position + ' s' : '');
    $('note').textContent = s.note;
    $('pause').disabled = s.requested === 'pause';
    $('resume').disabled = !s.can_resume;
    $('why').textContent = s.requested === 'pause' && !s.can_resume ? 'Resume is unavailable: ' + s.cannot_resume_because : '';
  }
  function poll() {
    api('GET', '/api/status').then(function (r) {
      if (r.status === 401) { stop('The access token was not accepted.'); return; }
      if (r.status === 200) { $('msg').textContent = ''; show(r.body); }
    }).catch(function () { $('msg').textContent = 'The control cannot be reached right now.'; });
  }
  function stop(m) { clearInterval(timer); timer = 0; token = ''; $('panel').hidden = true; $('msg').textContent = m; }
  $('auth').addEventListener('submit', function (e) {
    e.preventDefault(); token = $('token').value; $('token').value = '';
    clearInterval(timer); poll(); timer = setInterval(poll, 2000);
  });
  $('pause').addEventListener('click', function () {
    api('POST', '/api/pause', {}).then(function (r) { $('msg').textContent = r.status === 200 ? (r.body.result === 'unchanged' ? 'It was already paused.' : 'Pause requested.') : (r.body.error || 'Failed'); if (r.status === 200) show(r.body); });
  });
  $('resume').addEventListener('click', function () {
    api('POST', '/api/resume', {after_seq: seq}).then(function (r) { $('msg').textContent = r.status === 200 ? 'Resume requested.' : 'Not resumed: ' + (r.body.error || 'failed'); if (r.status === 200) show(r.body); else poll(); });
  });
})();
"""

CSP = "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"


def make_handler(oc, token_file, port):
    allowed_hosts = {"127.0.0.1:%d" % port, "localhost:%d" % port}

    class Handler(BaseHTTPRequestHandler):
        server_version = "dfl-owner"
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):          # no access log: nothing from a request (address, headers) is ever written
            pass

        def _send(self, code, body, ctype="application/json"):
            raw = body if isinstance(body, bytes) else (json.dumps(body, sort_keys=True).encode() if ctype == "application/json" else body.encode())
            self.send_response(code)
            self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype != "application/json" else ""))
            self.send_header("Content-Length", str(len(raw)))
            for k, v in (("Cache-Control", "no-store"), ("Content-Security-Policy", CSP), ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
                         ("Cross-Origin-Resource-Policy", "same-origin"), ("X-Frame-Options", "DENY")):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def _token_ok(self):
            try:
                want = Path(token_file).read_text().strip()
            except OSError:
                return False
            got = self.headers.get("X-Owner-Token", "")
            return bool(want) and hmac.compare_digest(got.encode(), want.encode())

        def _gate(self, change):
            if self.headers.get("Host", "") not in allowed_hosts:
                self._send(403, {"error": "wrong host"}); return False
            if change:
                origin = self.headers.get("Origin", "")
                if origin not in ("http://127.0.0.1:%d" % port, "http://localhost:%d" % port):
                    self._send(403, {"error": "wrong origin"}); return False
            return True

        def _api_gate(self, change):
            if not self._gate(change):
                return False
            if not self._token_ok():
                time.sleep(0.25)                 # slows guessing without locking anyone out
                self._send(401, {"error": "token not accepted"}); return False
            return True

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                if self._gate(False):
                    self._send(200, PAGE, "text/html")
            elif path == "/owner.js":
                if self._gate(False):
                    self._send(200, JS, "text/javascript")
            elif path == "/owner.css":
                if self._gate(False):
                    self._send(200, CSS, "text/css")
            elif path == "/api/status":
                if self._api_gate(False):
                    self._send(200, oc.status())
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            if path not in ("/api/pause", "/api/resume"):
                self._send(404, {"error": "not found"}); return
            if not self._api_gate(True):
                return
            try:
                n = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(n).decode() or "{}") if 0 <= n <= 1024 else None
            except (ValueError, OSError):
                body = None
            if not isinstance(body, dict):
                self._send(400, {"error": "bad request"}); return
            try:
                if path == "/api/pause":
                    self._send(200, oc.pause())
                else:
                    self._send(200, oc.resume(body.get("after_seq")))
            except OC.Refused as r:
                self._send(r.code, {"error": r.reason})
            except OSError as e:
                self._send(500, {"error": "the switch could not be changed (%s)" % e.__class__.__name__})

    return Handler


def parse_deadline(text):
    if text is None:
        return None
    try:
        return float(text)
    except ValueError:
        import calendar
        return float(calendar.timegm(time.strptime(text.rstrip("Z"), "%Y-%m-%dT%H:%M:%S")))


def cmd_init(a):
    d = os.path.join(os.path.abspath(a.root), "store", OC.OWNER_DIR)
    os.makedirs(d, exist_ok=True)
    path = a.token_file or os.path.join(d, "token")
    if os.path.exists(path):
        print("the token file already exists: %s" % path)
        return 0
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(secrets.token_hex(32) + "\n")
    print("token file created (mode 0600): %s" % path)
    return 0


def build_server(store, public, guard, token_file, port=0, deadline=None):
    oc = OC.OwnerControl(store, public, guard=guard, deadline=deadline)
    server = ThreadingHTTPServer(("127.0.0.1", port), BaseHTTPRequestHandler)      # loopback only: there is no way to name another address
    server.RequestHandlerClass = make_handler(oc, token_file, server.server_address[1])
    server.daemon_threads = True
    return server, oc


def cmd_serve(a):
    root = os.path.abspath(a.root)
    token_file = a.token_file or os.path.join(root, "store", OC.OWNER_DIR, "token")
    if not os.path.exists(token_file):
        print("no token file: run  owner_control.py init --root %s  first" % root, file=sys.stderr)
        return 2
    if os.stat(token_file).st_mode & 0o077:
        print("the token file must not be readable by others (chmod 600 %s)" % token_file, file=sys.stderr)
        return 2
    server, _ = build_server(os.path.join(root, "store"), os.path.abspath(a.public), a.guard, token_file, a.port, parse_deadline(a.deadline))
    print("listening on 127.0.0.1:%d (loopback only)" % server.server_address[1], flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init"); p.add_argument("--root", required=True); p.add_argument("--token-file")
    p = sub.add_parser("serve"); p.add_argument("--root", required=True); p.add_argument("--public", required=True); p.add_argument("--guard", required=True)
    p.add_argument("--port", type=int, default=0); p.add_argument("--deadline"); p.add_argument("--token-file")
    a = ap.parse_args(argv)
    return cmd_init(a) if a.cmd == "init" else cmd_serve(a)


if __name__ == "__main__":
    sys.exit(main())

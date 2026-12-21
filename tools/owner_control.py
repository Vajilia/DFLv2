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
import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from dflsite import owner_control as OC  # noqa: E402
from dflsite import owner_review as RV  # noqa: E402

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>DFL owner control</title><link rel="stylesheet" href="/owner.css"></head><body data-viewer-origin="@VORIGIN@" data-viewer-url="@VURL@"><main>
<h1>Broadcast control</h1>
<p class="muted">Private. This pauses and resumes the broadcast for every viewer.</p>
<form id="auth" autocomplete="off"><label>Access token <input id="token" type="password" autocomplete="off" spellcheck="false"></label> <button type="submit">Unlock</button></form>
<p id="msg" role="status"></p>
<p id="signinrow" hidden><button id="signin" type="button">Sign in again</button> <span class="muted">Opens a new tab and closes it when you are done. Marks made meanwhile are kept on this page.</span></p>
<section id="panel" hidden>
<table><tr><th>Requested</th><td id="req"></td></tr><tr><th>Confirmed by the broadcast</th><td id="conf"></td></tr><tr><th>Published to viewers</th><td id="pub"></td></tr>
<tr><th>Clock</th><td id="clock"></td></tr></table>
<p class="muted" id="note"></p>
<p><button id="pause" type="button">Pause the broadcast</button> <button id="resume" type="button">Resume the broadcast</button></p>
<p id="why" class="muted"></p>
<h2>Review</h2>
<p class="muted">Private notes. Open the viewer from here, watch, and press "Mark this moment" in it: the moment you saw is saved here at once.</p>
<p><button id="openviewer" type="button">Open the viewer</button> <span id="pairing" class="muted"></span></p>
<p><label>Or paste a position code <input id="code" type="text" autocomplete="off" spellcheck="false"></label> <button id="usecode" type="button">Use code</button></p>
<div id="marked" hidden><p id="markinfo"></p>
<p><label>Category <select id="cat"></select></label></p>
<p><label>What you saw<br><textarea id="notetext" rows="3" maxlength="2000"></textarea></label></p>
<p><button id="addnote" type="button">Add detail to this mark</button> <span id="notemsg" class="muted" role="status"></span></p></div>
<p class="muted">Saved notes: <span id="notecount">0</span></p>
</section></main><script src="/owner.js"></script></body></html>
"""

CSS = """body{font:16px/1.5 system-ui,sans-serif;background:#0b130e;color:#e8f0ea;margin:0}main{max-width:36rem;margin:2rem auto;padding:0 1rem}
h1{margin:.2em 0}.muted{color:#9bb3a2}th{text-align:left;padding-right:1rem}td,th{padding:.2rem 0}
button{font:inherit;padding:.5rem 1rem;border-radius:6px;border:1px solid #4a6;background:#143;color:#fff}button:disabled{opacity:.45}#resume{border-color:#fc3}
input,select,textarea{font:inherit;padding:.4rem;background:#fff;color:#000;border-radius:4px}textarea{width:100%;box-sizing:border-box}h2{margin:1.2em 0 .2em}"""

JS = r"""(function () {
  'use strict';
  var token = '', seq = null, timer = 0;
  function $(id) { return document.getElementById(id); }
  function api(method, path, body) {
    // credentials: 'same-origin' sends only this origin's own sign-in cookie (when a sign-in layer is in front); redirect: 'manual' turns "your sign-in expired" into a clear signal instead of a silent failure
    return fetch(path, {method: method, cache: 'no-store', credentials: 'same-origin', redirect: 'manual', headers: {'X-Owner-Token': token, 'Content-Type': 'application/json'}, body: body ? JSON.stringify(body) : undefined})
      .then(function (r) {
        if (r.type === 'opaqueredirect' || (r.status >= 300 && r.status < 400)) { var e = new Error('signin'); e.signin = true; throw e; }
        return r.json().then(function (j) { return {status: r.status, body: j}; });
      });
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
    $('why').textContent = s.operator_review_required ? 'Operator review required: ' + s.operator_review_reason + '. Nothing on this page can clear it.' : s.requested === 'pause' && !s.can_resume ? 'Resume is unavailable: ' + s.cannot_resume_because : '';
  }
  function poll() {
    api('GET', '/api/status').then(function (r) {
      if (r.status === 401) { stop('The access token was not accepted.'); return; }
      if (r.status === 200) { $('msg').textContent = ''; $('signinrow').hidden = true; show(r.body); flushPending(); }
    }).catch(function (e) { if (e && e.signin) needSignin(); else $('msg').textContent = 'The control cannot be reached right now.'; });
  }
  var pending = {}, lost = {};
  function needSignin() { $('msg').textContent = 'Your sign-in has expired. Nothing is lost: marks made now are kept on this page.'; $('signinrow').hidden = false; }
  function flushPending() { var ids = Object.keys(pending), i, p; for (i = 0; i < ids.length; i++) { p = pending[ids[i]]; delete pending[ids[i]]; saveMark(p.m, p.fromViewer); } }
  function stop(m) { clearInterval(timer); timer = 0; token = ''; $('panel').hidden = true; $('msg').textContent = m; }
  // ---- review: the viewer window, pairing, marks and notes ----
  var body = document.body, vOrigin = body.dataset.viewerOrigin || '', vUrl = body.dataset.viewerUrl || '', viewerWin = null, nonce = '', paired = false, pairTimer = 0, current = null, tries = 0;
  var CATS = ['wrong', 'great', 'confusing', 'slow', 'idea', 'other'], ID_RE = /^[A-Za-z0-9_-]{8,64}$/;
  function rid() { var a = new Uint8Array(12), s = '', i; crypto.getRandomValues(a); for (i = 0; i < a.length; i++) s += ('0' + a[i].toString(16)).slice(-2); return s; }
  CATS.forEach(function (c) { var o = document.createElement('option'); o.value = o.textContent = c; $('cat').appendChild(o); });
  $('cat').value = 'other';
  function validMark(m) {
    var keys = ['v', 'run', 'gid', 'play', 'pos', 'mode', 'surface', 'id'], k;
    if (!m || typeof m !== 'object') return false;
    for (k in m) if (keys.indexOf(k) < 0) return false;
    for (k = 0; k < keys.length; k++) if (!(keys[k] in m)) return false;
    return m.v === 1 && typeof m.run === 'string' && /^[A-Za-z0-9._-]{0,64}(:[0-9]{1,4})?$/.test(m.run) && typeof m.gid === 'string' && /^[A-Za-z0-9_][A-Za-z0-9_.:\/-]{0,95}$/.test(m.gid) && m.gid.indexOf('..') < 0 &&
      (m.play === null || (typeof m.play === 'number' && m.play >= 0 && m.play % 1 === 0)) && typeof m.pos === 'number' && isFinite(m.pos) && m.pos >= 0 &&
      ['live', 'behind', 'held', 'final'].indexOf(m.mode) >= 0 && ['2d', '3d'].indexOf(m.surface) >= 0 && typeof m.id === 'string' && ID_RE.test(m.id);
  }
  function countNotes() { api('GET', '/api/notes').then(function (r) { if (r.status === 200) $('notecount').textContent = String(r.body.notes.length); }); }
  function sendViewer(msg) { if (viewerWin && !viewerWin.closed && vOrigin) { try { viewerWin.postMessage(msg, vOrigin); } catch (e) {} } }
  function describe(m) { return m.gid + ', ' + (m.play === null ? 'finished game' : 'play ' + m.play) + ', position ' + m.pos + ' s, ' + m.mode + ', ' + m.surface + ' view'; }
  function saveMark(m, fromViewer) {
    $('markinfo').textContent = 'Saving: ' + describe(m) + '…'; $('marked').hidden = false; current = m;
    api('POST', '/api/notes', {mark: m, category: 'other', text: '', corrects: null}).then(function (r) {
      if (r.status === 200) {
        $('markinfo').textContent = 'Saved as note ' + r.body.seq + ': ' + describe(m) + '.'; countNotes();
        if (fromViewer) sendViewer({dfl: 'owner', v: 1, type: 'saved', nonce: nonce, id: m.id, seq: r.body.seq});
      } else {
        $('markinfo').textContent = 'Not saved (' + (r.body.error || r.status) + '): ' + describe(m) + '. Press Mark this moment again, or paste the position code.';
        if (fromViewer) sendViewer({dfl: 'owner', v: 1, type: 'refused', nonce: nonce, id: m.id});
      }
    }).catch(function (e) {
      if (e && e.signin) { pending[m.id] = {m: m, fromViewer: fromViewer}; needSignin(); $('markinfo').textContent = 'Kept here, not yet saved (your sign-in expired): ' + describe(m) + '. It is saved as soon as you sign in again.'; return; }
      lost[m.id] = (lost[m.id] || 0) + 1;                      // the reply may be what was lost: the same mark id is sent again (the answer to a repeat is the first note's number, never a second note)
      if (lost[m.id] <= 4) { $('markinfo').textContent = 'Not confirmed yet (the control did not answer): ' + describe(m) + '. Trying again…'; setTimeout(function () { saveMark(m, fromViewer); }, 2500); return; }
      $('markinfo').textContent = 'Not confirmed (the control cannot be reached): ' + describe(m) + '. It may have been saved: look at the notes before marking again.'; if (fromViewer) sendViewer({dfl: 'owner', v: 1, type: 'refused', nonce: nonce, id: m.id}); });
  }
  $('openviewer').addEventListener('click', function () {
    if (!vUrl) { $('pairing').textContent = 'No viewer address is configured for this page.'; return; }
    nonce = rid(); paired = false; tries = 0; clearInterval(pairTimer);
    viewerWin = window.open(vUrl, 'dfl-viewer');
    if (!viewerWin) { $('pairing').textContent = 'The browser blocked the window. Allow pop-ups for this page, or paste a position code.'; return; }
    $('pairing').textContent = 'Pairing…';
    pairTimer = setInterval(function () {
      tries++;
      if (paired) { clearInterval(pairTimer); return; }
      if (tries > 40) { clearInterval(pairTimer); $('pairing').textContent = 'Not paired: paste a position code from the viewer instead.'; return; }
      sendViewer({dfl: 'owner', v: 1, type: 'pair', nonce: nonce});
    }, 750);
  });
  window.addEventListener('message', function (e) {
    if (!vOrigin || e.origin !== vOrigin || !viewerWin || e.source !== viewerWin) return;          // only the configured viewer origin, only the window opened from here
    var d = e.data;
    if (!d || typeof d !== 'object' || d.dfl !== 'viewer' || d.v !== 1 || d.nonce !== nonce) return;
    if (d.type === 'paired') { paired = true; clearInterval(pairTimer); $('pairing').textContent = 'Paired with the viewer window.'; }
    else if (d.type === 'mark' && paired && validMark(d.mark)) { if (token) saveMark(d.mark, true); else sendViewer({dfl: 'owner', v: 1, type: 'refused', nonce: nonce, id: d.mark.id}); }
  });
  $('usecode').addEventListener('click', function () {
    var t = $('code').value.trim(), m = null;
    if (t.indexOf('dflmark1.') === 0) { try { m = JSON.parse(decodeURIComponent(escape(atob(t.slice(9).replace(/-/g, '+').replace(/_/g, '/'))))); } catch (e) { m = null; } }
    if (!validMark(m)) { $('markinfo').textContent = 'That is not a valid position code.'; $('marked').hidden = false; return; }
    $('code').value = ''; saveMark(m, false);
  });
  $('addnote').addEventListener('click', function () {
    if (!current) return;
    var m = {v: 1, run: current.run, gid: current.gid, play: current.play, pos: current.pos, mode: current.mode, surface: current.surface, id: rid()};
    api('POST', '/api/notes', {mark: m, category: $('cat').value, text: $('notetext').value, corrects: current.id}).then(function (r) {
      $('notemsg').textContent = r.status === 200 ? 'Saved as note ' + r.body.seq + '.' : 'Not saved: ' + (r.body.error || r.status);
      if (r.status === 200) { $('notetext').value = ''; countNotes(); }
    });
  });
  $('signin').addEventListener('click', function () { window.open('/__signin', 'dfl-signin'); });
  $('auth').addEventListener('submit', function (e) {
    e.preventDefault(); token = $('token').value; $('token').value = '';
    clearInterval(timer); poll(); countNotes(); timer = setInterval(poll, 2000);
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


def viewer_origin(url):
    """The exact origin (scheme, host, port) of the configured viewer address, or None. Only http(s) with a host; anything else means no pairing."""
    try:
        u = urlsplit(url or "")
        if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
            return None
        return "%s://%s%s" % (u.scheme, u.hostname, (":%d" % u.port) if u.port else "")
    except ValueError:
        return None


def make_handler(oc, token_file, port, review, viewer_url=None):
    allowed_hosts = {"127.0.0.1:%d" % port, "localhost:%d" % port}
    vorigin = viewer_origin(viewer_url)
    page = PAGE.replace("@VORIGIN@", html.escape(vorigin or "", quote=True)).replace("@VURL@", html.escape(viewer_url if vorigin else "", quote=True))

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
                    self._send(200, page, "text/html")
            elif path == "/owner.js":
                if self._gate(False):
                    self._send(200, JS, "text/javascript")
            elif path == "/owner.css":
                if self._gate(False):
                    self._send(200, CSS, "text/css")
            elif path == "/api/status":
                if self._api_gate(False):
                    self._send(200, oc.status())
            elif path == "/api/notes":
                if self._api_gate(False):
                    self._send(200, {"notes": review.list()})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            if path not in ("/api/pause", "/api/resume", "/api/notes"):
                self._send(404, {"error": "not found"}); return
            if not self._api_gate(True):
                return
            try:
                n = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(n).decode() or "{}") if 0 <= n <= (8192 if path == "/api/notes" else 1024) else None
            except (ValueError, OSError):
                body = None
            if not isinstance(body, dict):
                self._send(400, {"error": "bad request"}); return
            try:
                if path == "/api/notes":
                    self._send(200, review.save(body.get("mark"), body.get("category"), body.get("text"), body.get("corrects")))
                elif path == "/api/pause":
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


def default_token_file(root):
    """Beside the root, never inside its store, league or public folder: a recovery set or checkpoint copies those, and a credential must never travel with a backup."""
    return os.path.join(os.path.abspath(root), "owner_control.token")


def cmd_rotate(a):
    """Replace the token file with a new random token (atomically, mode 0600). The server reads the file on every request, so the old token stops working at once and no restart is needed;
    the new token is never printed: the operator hands the file's content to the owner over a channel that is not the sign-in channel."""
    path = a.token_file or default_token_file(a.root)
    if not os.path.exists(path):
        print("no token file to rotate: run  owner_control.py init --root %s  first" % a.root, file=sys.stderr)
        return 1
    tmp = path + ".new"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(secrets.token_hex(32) + "\n")
    os.replace(tmp, path)
    print("token rotated (mode 0600): %s" % path)
    return 0


def cmd_init(a):
    path = a.token_file or default_token_file(a.root)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        print("the token file already exists: %s" % path)
        return 0
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(secrets.token_hex(32) + "\n")
    print("token file created (mode 0600): %s" % path)
    return 0


def build_server(store, public, guard, token_file, port=0, deadline=None, viewer_url=None, run=None):
    oc = OC.OwnerControl(store, public, guard=guard, deadline=deadline)
    review = RV.Review(store, public, run=run)
    server = ThreadingHTTPServer(("127.0.0.1", port), BaseHTTPRequestHandler)      # loopback only: there is no way to name another address
    server.RequestHandlerClass = make_handler(oc, token_file, server.server_address[1], review, viewer_url)
    server.daemon_threads = True
    return server, oc


def cmd_serve(a):
    root = os.path.abspath(a.root)
    token_file = a.token_file or default_token_file(root)
    if not os.path.exists(token_file):
        print("no token file: run  owner_control.py init --root %s  first" % root, file=sys.stderr)
        return 2
    if os.stat(token_file).st_mode & 0o077:
        print("the token file must not be readable by others (chmod 600 %s)" % token_file, file=sys.stderr)
        return 2
    server, _ = build_server(os.path.join(root, "store"), os.path.abspath(a.public), a.guard, token_file, a.port, parse_deadline(a.deadline), a.viewer_url, a.run)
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
    p = sub.add_parser("rotate"); p.add_argument("--root", required=True); p.add_argument("--token-file")
    p = sub.add_parser("serve"); p.add_argument("--root", required=True); p.add_argument("--public", required=True); p.add_argument("--guard", required=True)
    p.add_argument("--port", type=int, default=0); p.add_argument("--deadline"); p.add_argument("--token-file")
    p.add_argument("--viewer-url", help="the viewer's address, e.g. https://viewer.example/#/watch: its exact origin is the only one the page pairs with")
    p.add_argument("--run", help="the run on air (league:season): a mark from another run is refused")
    a = ap.parse_args(argv)
    return {"init": cmd_init, "rotate": cmd_rotate, "serve": cmd_serve}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())

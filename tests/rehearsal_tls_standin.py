"""A STAND-IN HTTPS server for the gate's own tests (Python's http.server and ssl). It is NOT Caddy and proves nothing about Caddy: tests/test_caddy_integration.py does that with a real binary.
Behaviours: 'closed' (401 + challenge for anyone without the credentials, files and refusals as the template does), 'open' (serves anyone), 'nochallenge' (401 without WWW-Authenticate)."""
import base64
import http.server
import os
import ssl
import subprocess
import tempfile
import threading

USER, PW = "viewer", "dummy-test-password"


def make_cert(d, days=30, names="DNS:localhost,IP:127.0.0.1", cn="localhost"):
    k, c = os.path.join(d, "k.pem"), os.path.join(d, "c.pem")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-keyout", k, "-out", c, "-days", str(days),
                    "-subj", "/CN=" + cn, "-addext", "subjectAltName=" + names], check=True, capture_output=True)
    return c, k


def start(mode, cert, key):
    expect = "Basic " + base64.b64encode((USER + ":" + PW).encode()).decode()

    class H(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def log_message(self, *a):
            pass

        def reply(self, st, body=b"", extra=()):
            self.send_response(st)
            for k, v in extra:
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def handle_any(self):
            ok = self.headers.get("Authorization") == expect
            if mode != "open" and not ok:
                return self.reply(401, b"", [("WWW-Authenticate", 'Basic realm="rehearsal"')] if mode == "closed" else [])
            if self.command in ("POST", "PUT", "DELETE"):
                return self.reply(405)
            if self.path == "/feed/gate.json":
                return self.reply(200, b'{"gate": "dfl-gate-ok"}')
            if mode == "open" and self.path == "/":
                return self.reply(200, b"<html>the viewer</html>")
            return self.reply(404)
        do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = do_OPTIONS = handle_any

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv

#!/usr/bin/env python3
"""A LOCAL STAND-IN for a hosted access layer's MACHINE (service-token) policy in front of the read-only export route, so the remote-backup client can be tested over verified HTTPS without any
provider, account, domain or spend. It is a test fixture: loopback only, never deployed.

  * TLS: it terminates HTTPS with the certificate it is given (a disposable test CA's, in the tests).
  * Machine authentication: every request must carry `CF-Access-Client-Id` and `CF-Access-Client-Secret` (the header names of a hosted service token). A token has an expiry and a revoked flag; only a
    hash of its secret is held. A missing, wrong or EXPIRED credential is answered the way a hosted layer answers a client that is not signed in: a 302 to the sign-in page (another origin). A REVOKED
    token gets 403. Nothing is forwarded upstream for a refused request.
  * What the upstream sees: the request path and the export `Authorization` header, nothing else. The machine headers are stripped, so the two credentials never meet: the upstream (the export route)
    decides whether ITS bearer token is right; this gate never reads it.
  * Logs: method, path and status only. No header, token or secret is ever written.
  * Fault injection for tests: `fault(path, n)` may return ("cut", k): send the status line and headers, then only k bytes of the body, then close the connection (an interrupted transfer).
"""
import hashlib
import hmac
import http.client
import http.server
import socketserver
import ssl
import threading
import time

HOP = {"connection", "keep-alive", "transfer-encoding", "te", "trailer", "upgrade", "proxy-authorization", "proxy-authenticate"}


class Tokens:
    """Service tokens: id -> {sha256(secret), expires, revoked}. The clock is injectable."""

    def __init__(self, clock=time.time):
        self.clock, self.t = clock, {}

    def add(self, cid, secret, ttl):
        self.t[cid] = {"h": hashlib.sha256(secret.encode()).hexdigest(), "exp": self.clock() + ttl, "revoked": False}

    def revoke(self, cid):
        self.t[cid]["revoked"] = True

    def check(self, cid, secret):
        """-> 'ok' | 'revoked' | 'bad' | 'expired' (a wrong secret and an unknown id are both 'bad')."""
        rec = self.t.get(cid or "")
        if not rec or not secret or not hmac.compare_digest(hashlib.sha256(secret.encode()).hexdigest(), rec["h"]):
            return "bad"
        if rec["revoked"]:
            return "revoked"
        if self.clock() >= rec["exp"]:
            return "expired"
        return "ok"


class Gate:
    def __init__(self, upstream, tokens, login_url, cert_file, key_file, fault=None):
        self.upstream, self.tokens, self.login_url, self.fault = upstream, tokens, login_url, fault
        self.log, self.counts = [], {"requests": 0, "authenticated": 0, "forwarded": 0}
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _redirect(self, status=302):
                self.send_response(status)
                self.send_header("Location", outer.login_url)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self):
                outer.counts["requests"] += 1
                verdict = outer.tokens.check(self.headers.get("CF-Access-Client-Id"), self.headers.get("CF-Access-Client-Secret"))
                outer.log.append("GET %s -> %s" % (self.path.split("?")[0], verdict))
                if verdict in ("bad", "expired"):
                    return self._redirect()
                if verdict == "revoked":
                    body = b'{"error":"token revoked"}'
                    self.send_response(403)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                outer.counts["authenticated"] += 1
                up = http.client.HTTPConnection(*outer.upstream, timeout=30)
                hdr = {}
                if self.headers.get("Authorization"):
                    hdr["Authorization"] = self.headers["Authorization"]
                up.request("GET", self.path, headers=hdr)
                r = up.getresponse()
                body = r.read()
                outer.counts["forwarded"] += 1
                self.send_response(r.status)
                for k, v in r.getheaders():
                    if k.lower() not in HOP and k.lower() != "content-length":
                        self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                cut = outer.fault(self.path, outer.counts["forwarded"]) if outer.fault else None
                if cut and cut[0] == "cut":
                    self.wfile.write(body[:cut[1]])
                    self.wfile.flush()
                    self.close_connection = True
                    try:
                        self.connection.shutdown(2)
                    except OSError:
                        pass
                    return
                self.wfile.write(body)

        class S(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True

            def handle_error(self, request, client_address):
                pass                                   # handshake failures of refusing clients are expected; nothing is logged

        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(cert_file, key_file)
        self.srv = S(("127.0.0.1", 0), H)
        self.srv.socket = ctx.wrap_socket(self.srv.socket, server_side=True, do_handshake_on_connect=False)
        self.port = self.srv.server_address[1]
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()


class Sink:
    """A listener standing for the sign-in page a refused client is redirected to: it records that anything arrived (and which headers), so a test can show nothing was forwarded."""

    def __init__(self):
        self.seen = []
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                outer.seen.append(dict(self.headers))
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()

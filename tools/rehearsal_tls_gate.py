#!/usr/bin/env python3
"""The FIRST GATE of a private rehearsal host: is the HTTPS in front of it real, trusted and closed to anyone without the credentials? Standard library only; run with `python3 -I`.

    rehearsal_tls_gate.py check --url https://HOST[:PORT] [--cafile F] [--http-port N] [--min-cert-hours 48] [--authed]

Run it BEFORE the rehearsal's files are mounted (the served roots hold only an empty folder or one dummy file, `gate.json` holding the marker below) and again after.
  * The certificate must verify with the system's trust (or with --cafile, which is for tests only) AND match the host. There is no option that ignores a failure: a warning page is a stop.
  * An anonymous caller must get 401 with a `WWW-Authenticate: Basic` header (otherwise a browser never asks for the credentials) for every path and method tried, with no content.
  * Plain HTTP (if --http-port is given) must never answer 200: a redirect to HTTPS or a refused connection only.
  * With --authed (credentials in the environment variable DFL_REHEARSAL_BASIC as user:password, never on a command line): the right credentials get the dummy file, wrong ones get 401,
    and the private canary-style paths stay 404 even with the right credentials.
Prints PASS/FAIL lines; never prints the credentials. Exit 0 only if every check passed.
"""
import argparse
import base64
import http.client
import os
import socket
import ssl
import sys
import time
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

MARKER = "dfl-gate-ok"                       # the dummy file feed/gate.json must hold this word
PATHS = ["/", "/index.html", "/feed/latest.json", "/feed/status.json", "/feed/broadcast/clock.json", "/feed/gate.json", "/assets/app.js", "/does-not-exist",
         "/private/", "/feed/../private/store/CANARY.txt", "/.git/config", "/%2e%2e/etc/passwd", "/feed/%2e%2e/private/", "/owner", "/owner_control/"]
METHODS = ["GET", "HEAD", "POST", "PUT", "DELETE", "OPTIONS"]


def connect(url, cafile, timeout=20):
    u = urlsplit(url)
    ctx = ssl.create_default_context(cafile=cafile)                 # verify_mode CERT_REQUIRED and check_hostname True: never changed
    c = http.client.HTTPSConnection(u.hostname, u.port or 443, timeout=timeout, context=ctx)
    return u, c


def fetch(url, path, method="GET", cafile=None, basic=None):
    u, c = connect(url, cafile)
    try:
        h = {"User-Agent": "dfl-tls-gate", "Accept-Encoding": "identity"}
        if basic is not None:
            h["Authorization"] = "Basic " + base64.b64encode(basic.encode()).decode()
        body = b"x" if method in ("POST", "PUT") else None
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        data = r.read() if method != "HEAD" else b""
        return r.status, {k.lower(): v for k, v in r.getheaders()}, data
    finally:
        c.close()


def certificate(url, cafile):
    """-> (der bytes, notAfter epoch) after a FULL verification, or raises ssl.SSLError."""
    u, c = connect(url, cafile)
    try:
        c.connect()
        cert = c.sock.getpeercert()
        return cert
    finally:
        c.close()


def run(url, cafile=None, http_port=None, min_cert_hours=48.0, authed=False, basic=None):
    res = []

    def check(ok, what):
        res.append((bool(ok), what))
        return ok

    u = urlsplit(url)
    if u.scheme != "https" or not u.hostname:
        return [(False, "the address must be https://HOST (a rehearsal is never served over plain HTTP)")]
    try:
        cert = certificate(url, cafile)
    except ssl.SSLCertVerificationError as e:
        return [(False, "the certificate is NOT trusted or does not match the host (%s). Stop: there is no bypass, and nothing may be mounted or opened until this is fixed" % (e.verify_message or "verification failed"))]
    except (ssl.SSLError, OSError, http.client.HTTPException) as e:
        return [(False, "no HTTPS connection could be made (%s)" % type(e).__name__)]
    left = (ssl.cert_time_to_seconds(cert["notAfter"]) - time.time()) / 3600.0
    check(True, "the certificate verifies against %s and matches the host" % ("the explicit test trust file" if cafile else "the system's trust"))
    check(left >= min_cert_hours, "the certificate has %.0f hours left (at least %.0f needed; renewal runs on its own, but a rehearsal must not start on a nearly expired one)" % (left, min_cert_hours))
    try:
        st, h, body = fetch(url, "/", "GET", cafile)
        d = h.get("date")
        skew = abs(parsedate_to_datetime(d).timestamp() - time.time()) if d else None
        check(skew is not None and skew < 5, "the server's Date header is within 5 s of this machine's clock (skew %s)" % (None if skew is None else round(skew, 1)))
    except Exception as e:
        check(False, "the first request failed (%s)" % type(e).__name__)
    bad = []
    for m in METHODS:
        for p in PATHS:
            try:
                st, h, body = fetch(url, p, m, cafile)
            except (ValueError, http.client.InvalidURL, http.client.RemoteDisconnected, ConnectionResetError, BrokenPipeError):
                continue                                                    # a request the client cannot form, or one the server dropped: nothing was served
            leaked = b"<html" in body[:2000].lower() or b'"format"' in body[:400] or b"root:x:0:0" in body or MARKER.encode() in body
            if st != 401 or "basic" not in h.get("www-authenticate", "").lower() or leaked:
                bad.append("%s %s -> %d%s" % (m, p, st, " (content leaked)" if leaked else ""))
    check(not bad, "anonymous: %d method/path pairs tried, every one 401 with a Basic challenge and no content%s" % (len(METHODS) * len(PATHS), "" if not bad else "; WRONG: " + "; ".join(bad[:5])))
    if http_port:
        try:
            c = http.client.HTTPConnection(u.hostname, http_port, timeout=10)
            c.request("GET", "/feed/gate.json", headers={"Authorization": "Basic " + base64.b64encode(b"x:x").decode()})
            r = c.getresponse()
            body = r.read()
            loc = r.getheader("Location") or ""
            check(r.status in (301, 302, 307, 308) and loc.startswith("https://") and MARKER.encode() not in body, "plain HTTP only redirects to HTTPS (status %d)" % r.status)
            c.close()
        except (ConnectionRefusedError, socket.timeout, OSError):
            check(True, "plain HTTP is not answered at all")
    if authed:
        if not basic or ":" not in basic:
            check(False, "--authed needs DFL_REHEARSAL_BASIC=user:password in the environment")
        else:
            user, _, pw = basic.partition(":")
            st, h, body = fetch(url, "/feed/gate.json", "GET", cafile, basic)
            check(st == 200 and MARKER.encode() in body, "the right credentials receive the dummy file (status %d)" % st)
            st, h, body = fetch(url, "/feed/gate.json", "GET", cafile, user + ":" + pw + "x")
            check(st == 401, "a wrong password gets 401 (status %d)" % st)
            st, h, body = fetch(url, "/feed/gate.json", "GET", cafile, "nobody:" + pw)
            check(st == 401, "a wrong user name gets 401 (status %d)" % st)
            leaks = []
            for p in ("/private/", "/private/store/CANARY.txt", "/monitor/", "/feed/../private/store/CANARY.txt", "/.env", "/feed/.git/config", "/owner", "/owner_control/"):
                st, h, body = fetch(url, p, "GET", cafile, basic)
                if st == 200 or b"CANARY" in body:
                    leaks.append("%s -> %d" % (p, st))
            check(not leaks, "even with the right credentials, private paths are not served%s" % ("" if not leaks else ": " + "; ".join(leaks)))
            st, h, body = fetch(url, "/feed/gate.json", "POST", cafile, basic)
            check(st == 405, "even with the right credentials, a write method is refused (status %d)" % st)
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(prog="rehearsal_tls_gate")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check")
    p.add_argument("--url", required=True)
    p.add_argument("--cafile", help="explicit trust for a TEST certificate only")
    p.add_argument("--http-port", type=int)
    p.add_argument("--min-cert-hours", type=float, default=48.0)
    p.add_argument("--authed", action="store_true")
    a = ap.parse_args(argv)
    res = run(a.url, a.cafile, a.http_port, a.min_cert_hours, a.authed, os.environ.get("DFL_REHEARSAL_BASIC") or None)
    for ok, w in res:
        print(("PASS " if ok else "FAIL ") + w)
    bad = [w for ok, w in res if not ok]
    print("%d checks, %d failed" % (len(res), len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

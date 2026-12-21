#!/usr/bin/env python3
"""READ-ONLY EXPORT ROUTE for the off-host teardown job (docs/OWNER_DECISION_SHEET_ACCESS.md). The host opens NO inbound port to the internet: this server listens on the loopback address only and is
reached through the host's own outbound tunnel (the same way the viewer is), behind its own sign-in policy and a bearer token that can read and nothing else.

  export_readonly.py serve --folder DIR [--folder DIR ...] --token-file F [--port N]      (the host)
  export_readonly.py pull  --url URL --token-file F --into DIR                           (the off-host job; incremental, verified)

What it serves: GET /manifest (every file under the chosen folders with size and SHA-256, plus the server's own time) and GET /file?path=REL (the bytes). Nothing else: any other method, any path
outside the chosen folders (including '..', absolute paths and symbolic links), any credential-looking file and any hidden file is refused, and no verb writes, deletes or runs anything. A wrong or
missing token gets 401. Binding to a non-loopback address is refused.

`pull` copies only files that are missing or different, writes each file as NAME.partial and renames it after its SHA-256 matches the manifest (a cut-off transfer never leaves a file that looks
complete), refuses a manifest entry whose path would leave the target folder, and exits non-zero unless every file in the manifest is present and verified.
"""
import argparse
import hashlib
import hmac
import http.client
import json
import os
import re
import sys
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SECRET = re.compile(r"(^|/)(token|\.env|credentials[^/]*|secret[^/]*|[^/]*\.pem|[^/]*\.key|id_rsa[^/]*|owner_control\.token)$", re.I)
LOOPBACK = ("127.0.0.1", "::1", "localhost")


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def allowed_rel(rel):
    if not rel or rel.startswith("/") or "\\" in rel or "\x00" in rel:
        return False
    parts = rel.split("/")
    return not any(p in ("", ".", "..") or p.startswith(".") for p in parts) and not SECRET.search(rel)


def scan(folders):
    """-> {rel: (path, size, sha)} where rel is 'FOLDERNAME/inner/path'. Symbolic links and anything unsafe are skipped."""
    out = {}
    for top in folders:
        top = os.path.realpath(top)
        base = os.path.basename(top)
        for d, dn, names in os.walk(top, followlinks=False):
            dn[:] = [x for x in dn if not x.startswith(".") and not os.path.islink(os.path.join(d, x))]
            for n in names:
                p = os.path.join(d, n)
                rel = base + "/" + os.path.relpath(p, top).replace(os.sep, "/")
                if os.path.islink(p) or not os.path.isfile(p) or not allowed_rel(rel):
                    continue
                out[rel] = (p, os.path.getsize(p), None)
    return out


def make_handler(folders, token):
    class H(BaseHTTPRequestHandler):
        server_version = "dfl-export"

        def log_message(self, *a):
            pass

        def _send(self, code, body=b"", ctype="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self):
            got = self.headers.get("Authorization", "")
            return hmac.compare_digest(got.encode(), ("Bearer " + token).encode())

        def do_GET(self):
            if not self._authorized():
                time.sleep(0.2)
                return self._send(401, b'{"error":"unauthorized"}')
            u = urllib.parse.urlsplit(self.path)
            if u.path == "/manifest":
                files = scan(folders)
                man = {rel: {"size": s, "sha256": sha(p)} for rel, (p, s, _) in sorted(files.items())}
                return self._send(200, json.dumps({"at": time.time(), "files": man}, sort_keys=True).encode())
            if u.path == "/file":
                rel = urllib.parse.parse_qs(u.query).get("path", [""])[0]
                files = scan(folders)
                if not allowed_rel(rel) or rel not in files:
                    return self._send(404, b'{"error":"no such file"}')
                with open(files[rel][0], "rb") as f:
                    return self._send(200, f.read(), "application/octet-stream")
            return self._send(404, b'{"error":"not found"}')

        def _refuse(self):
            self._send(405, b'{"error":"read only"}')
        do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _refuse
    return H


def serve(folders, token_file, port=0, host="127.0.0.1"):
    if host not in LOOPBACK:
        raise SystemExit("refused: the export route binds to the loopback address only (%s given)" % host)
    with open(token_file) as f:
        token = f.read().strip()
    if len(token) < 24:
        raise SystemExit("refused: the token is too short")
    srv = ThreadingHTTPServer((host, port), make_handler(folders, token))
    return srv


def pull(url, token, into):
    u = urllib.parse.urlsplit(url)
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=30)
    hdr = {"Authorization": "Bearer " + token}

    def get(path):
        conn.request("GET", path, headers=hdr)
        r = conn.getresponse()
        return r.status, r.read()
    st, body = get("/manifest")
    if st != 200:
        raise SystemExit("manifest refused: HTTP %d" % st)
    man = json.loads(body)["files"]
    into = os.path.abspath(into)
    os.makedirs(into, exist_ok=True)
    got = skipped = 0
    bad = []
    for rel, meta in man.items():
        dst = os.path.abspath(os.path.join(into, rel))
        if not allowed_rel(rel) or not dst.startswith(into + os.sep):
            bad.append("%s: path refused" % rel)
            continue
        if os.path.isfile(dst) and os.path.getsize(dst) == meta["size"] and sha(dst) == meta["sha256"]:
            skipped += 1
            continue
        st, data = get("/file?path=" + urllib.parse.quote(rel))
        if st != 200 or hashlib.sha256(data).hexdigest() != meta["sha256"]:
            bad.append("%s: transfer failed or checksum differs" % rel)
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst + ".partial", "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(dst + ".partial", dst)
        got += 1
    missing = [rel for rel in man if not os.path.isfile(os.path.join(into, rel))]
    return {"ok": not bad and not missing, "fetched": got, "unchanged": skipped, "problems": bad, "missing": missing, "files": len(man)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--folder", action="append", required=True)
    s.add_argument("--token-file", required=True)
    s.add_argument("--port", type=int, default=0)
    s.add_argument("--host", default="127.0.0.1")
    c = sub.add_parser("pull")
    c.add_argument("--url", required=True)
    c.add_argument("--token-file", required=True)
    c.add_argument("--into", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "serve":
        srv = serve(a.folder, a.token_file, a.port, a.host)
        print(json.dumps({"listening": "%s:%d" % srv.server_address[:2]}), flush=True)
        srv.serve_forever()
        return 0
    with open(a.token_file) as f:
        tok = f.read().strip()
    res = pull(a.url, tok, a.into)
    print(json.dumps(res, sort_keys=True))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

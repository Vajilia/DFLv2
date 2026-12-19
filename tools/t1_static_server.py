#!/usr/bin/env python3
"""A static server for the T1 rehearsal that mirrors deploy/rehearsal/Caddyfile.rehearsal.template (this workspace has no Caddy): /feed/* serves the public folder,
everything else the site folder; writes 405; dot-names and private names 404; the same Cache-Control rules; the same security headers. Paths the template does not know
(statistics, transactions, stories) get the template's default, `no-cache`: that is deliberate, so a gap in the template shows up here as it would on the host.

  t1_static_server.py --public P --site S [--port 8088]
"""
import argparse, fnmatch, http.server, os, re, socketserver, urllib.parse

POINTERS = ("/latest.json", "/status.json", "/playback/index.json", "/broadcast/clock.json", "/broadcast/schedule.json", "/broadcast/replays/index.json", "/broadcast/honors/index.json")
PUBLISHED = ("/releases/*", "/playback/games/*", "/broadcast/live/*/head.json", "/broadcast/live/*/s*.json", "/broadcast/live/*/end.json", "/broadcast/replays/*", "/broadcast/honors/s*/*")
LIVEMAN = "/broadcast/live/*/manifest.json"
PRIVATE = re.compile(r"(?i)(^/(private|monitor)(/|$))|((^|/)(CANARY[^/]*|PAUSE|daemon\.lock|clock_log\.jsonl|plan\.json|builds\.json)$)")
HIDDEN = re.compile(r"(^|/)\.[^/]")
SECURITY = {"X-Robots-Tag": "noindex, nofollow", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"}


class H(http.server.SimpleHTTPRequestHandler):
    public = site = None

    def log_message(self, fmt, *a):
        pass

    def _route(self):
        raw = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
        if ".." in raw.split("/") or "\x00" in raw or "\\" in raw or HIDDEN.search(raw) or PRIVATE.search(raw):
            return None, None
        if raw == "/feed" or raw.startswith("/feed/"):
            rel = raw[len("/feed"):] or "/"
            return self.public, rel
        return self.site, raw

    def _send(self, head_only):
        root, rel = self._route()
        if root is None:
            return self._err(404)
        if rel.endswith("/") and root == self.site and os.path.isfile(os.path.join(root, rel.lstrip("/"), "index.html")):
            rel += "index.html"                                     # Caddy's file_server answers a folder with its index.html
        if rel.endswith("/"):
            return self._err(404)                                   # no directory listings
        fp = os.path.normpath(os.path.join(root, rel.lstrip("/")))
        if not fp.startswith(os.path.normpath(root) + os.sep) or not os.path.isfile(fp):
            return self._err(404)
        cc = "no-cache"
        if root == self.public:
            if rel in POINTERS or fnmatch.fnmatch(rel, LIVEMAN):
                cc = "no-store"
            elif any(fnmatch.fnmatch(rel, g) for g in PUBLISHED):
                cc = "public, max-age=31536000, immutable"
        try:
            with open(fp, "rb") as f:
                data = f.read()
        except OSError:
            return self._err(404)
        ctype = "application/json" if fp.endswith(".json") else self.guess_type(fp)
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cc)
        for k, v in SECURITY.items():
            self.send_header(k, v)
        self.end_headers()
        if not head_only:
            self.wfile.write(data)

    def _err(self, code):
        body = ("%d" % code).encode()
        self.send_response(code)
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(body)))
        for k, v in SECURITY.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        self._send(False)

    def do_HEAD(self):
        self._send(True)

    def do_POST(self):
        self._err(405)
    do_PUT = do_DELETE = do_PATCH = do_POST


class S(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--public", required=True); ap.add_argument("--site", required=True); ap.add_argument("--port", type=int, default=8088)
    a = ap.parse_args()
    H.public, H.site = os.path.abspath(a.public), os.path.abspath(a.site)
    S(("127.0.0.1", a.port), H).serve_forever()


if __name__ == "__main__":
    main()

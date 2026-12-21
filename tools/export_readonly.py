#!/usr/bin/env python3
"""READ-ONLY EXPORT ROUTE for the off-host teardown job (docs/OWNER_DECISION_SHEET_ACCESS.md). The host opens NO inbound port to the internet: this server listens on the loopback address only and is
reached through the host's own outbound tunnel (the same way the viewer is), behind its own sign-in policy and a bearer token that can read and nothing else.

  export_readonly.py serve --folder DIR [--folder DIR ...] | --set FINISHED_SET  --token-file F [--port N]      (the host)
  export_readonly.py pull  --url http://127.0.0.1:PORT --token-file F --into DIR [--set]                         (the off-host job)

What it serves: GET /manifest (every file under the chosen folders with size and SHA-256, plus the server's own time) and GET /file?path=REL (the bytes). Nothing else: any other method, any path
outside the chosen folders (including '..', absolute paths and symbolic links), any credential-looking file and any hidden file is refused, and no verb writes, deletes or runs anything. A wrong or
missing token gets 401. Binding to a non-loopback address is refused.

`pull` never overwrites its destination: it stages a NEW generation (hard-linking unchanged files from the last good one), checks that the staged tree equals the manifest exactly
(omissions and stale extras fail), deep-verifies a recovery set (--set), and only then promotes it by an atomic rename of the CURRENT pointer. The previous generation is kept untouched; a failed or
interrupted one is kept as NAME.rejected / NAME.staging and is never CURRENT. The URL is checked before any connection: cleartext http to loopback only.

REMOTE (verified HTTPS). A remote client is `pull --url https://HOST[:PORT] --ca-file F? --token-file T --access-id-file I --access-secret-file S --into DIR`. TLS is always verified against the system store, or ONLY
against --ca-file when given (never disabled, TLS 1.2 or later, the host name must match the certificate). Two SEPARATE credentials are required and must differ: the machine credential for the access layer
(CF-Access-Client-Id / CF-Access-Client-Secret headers, from files) and the export bearer token (checked by the export route itself). On the command line each is a BOUND credential file
(tools/credential_binding.py): private (mode 0600), bound to the exact https origin, expiring, at most 30 days; refused before any connection otherwise. Read from files only, never from the command line or the URL. A redirect is never followed: an access layer that answers with a sign-in redirect (expired or missing machine credentials) is a refusal, and nothing
is forwarded to the redirect target. Cleartext http never carries the machine credential. No message, result or log line contains a credential. Tested against a local stand-in (tools/access_machine_standin.py)
and a disposable test CA only; no real provider has been contacted.
"""
import argparse
import hashlib
import hmac
import http.client
import json
import os
import re
import ssl
import stat
import sys
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))     # sibling tools (credential_binding, recovery_set) also under `python3 -I`

SECRET = re.compile(r"(^|/)(token|\.env|credentials[^/]*|secret[^/]*|[^/]*\.pem|[^/]*\.key|id_rsa[^/]*|owner_control\.token)$", re.I)
LOOPBACK = ("127.0.0.1", "::1", "localhost")


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def allowed_rel(rel, hidden_ok=False):
    """hidden_ok is for a sealed recovery set only: its own lock and bookkeeping files start with a dot (feed/.export_inputs.json, feed/.publish.lock) and the set is incomplete without them.
    '.', '..', empty parts, credential-looking names and symbolic links stay refused either way."""
    if not rel or rel.startswith("/") or "\\" in rel or "\x00" in rel:
        return False
    parts = rel.split("/")
    return not any(p in ("", ".", "..") or (p.startswith(".") and not hidden_ok) for p in parts) and not SECRET.search(rel)


def scan(folders, hidden_ok=False):
    """-> {rel: (path, size, sha)} where rel is 'FOLDERNAME/inner/path'. Symbolic links and anything unsafe are skipped."""
    out = {}
    for top in folders:
        top = os.path.realpath(top)
        base = os.path.basename(top)
        for d, dn, names in os.walk(top, followlinks=False):
            dn[:] = [x for x in dn if (hidden_ok or not x.startswith(".")) and not os.path.islink(os.path.join(d, x))]
            for n in names:
                p = os.path.join(d, n)
                rel = base + "/" + os.path.relpath(p, top).replace(os.sep, "/")
                if os.path.islink(p) or not os.path.isfile(p) or not allowed_rel(rel, hidden_ok):
                    continue
                out[rel] = (p, os.path.getsize(p), None)
    return out


def resolve(folders, rel, hidden_ok=False):
    """One file by its rel path without walking the whole tree: -> real path or None. Same rules as scan (no symlink anywhere on the path, nothing hidden or credential-looking)."""
    if not allowed_rel(rel, hidden_ok) or "/" not in rel:
        return None
    top, inner = rel.split("/", 1)
    for f in folders:
        base = os.path.realpath(f)
        if os.path.basename(base) != top:
            continue
        cur = base
        for part in inner.split("/"):
            cur = os.path.join(cur, part)
            if os.path.islink(cur):
                return None
        if os.path.isfile(cur) and os.path.realpath(cur).startswith(base + os.sep):
            return cur
    return None


def make_handler(folders, token, hidden_ok=False):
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
                files = scan(folders, hidden_ok)
                man = {rel: {"size": s, "sha256": sha(p)} for rel, (p, s, _) in sorted(files.items())}
                return self._send(200, json.dumps({"at": time.time(), "files": man}, sort_keys=True).encode())
            if u.path == "/file":
                rel = urllib.parse.parse_qs(u.query).get("path", [""])[0]
                path = resolve(folders, rel, hidden_ok)
                if path is None:
                    return self._send(404, b'{"error":"no such file"}')
                with open(path, "rb") as f:
                    return self._send(200, f.read(), "application/octet-stream")
            return self._send(404, b'{"error":"not found"}')

        def _refuse(self):
            self._send(405, b'{"error":"read only"}')
        do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _refuse
    return H


def serve(folders, token_file, port=0, host="127.0.0.1", hidden_ok=False):
    if host not in LOOPBACK:
        raise SystemExit("refused: the export route binds to the loopback address only (%s given)" % host)
    with open(token_file) as f:
        token = f.read().strip()
    if len(token) < 24:
        raise SystemExit("refused: the token is too short")
    srv = ThreadingHTTPServer((host, port), make_handler(folders, token, hidden_ok))
    return srv


def check_url(url):
    """Reject before ANY connection (so before the credential is sent). Cleartext HTTP only to a loopback host; no user-info, no path, query or fragment; HTTPS is not
    supported yet (a remote client needs verified TLS and its own access-layer authentication, which this tool does not have)."""
    try:
        u = urllib.parse.urlsplit(url)
        port = u.port
    except ValueError:
        raise SystemExit("refused: the URL cannot be read")
    if u.scheme != "http":
        raise SystemExit("refused: only http to the loopback address is supported (%r given); a remote client needs verified HTTPS and separate access-layer authentication" % u.scheme)
    if u.hostname not in LOOPBACK:
        raise SystemExit("refused: cleartext is for loopback only (%r given)" % u.hostname)
    if u.username or u.password or u.query or u.fragment or u.path not in ("", "/") or not port:
        raise SystemExit("refused: the URL must be http://HOST:PORT only")
    return u.hostname, port


def check_target(url):
    """-> (scheme, host, port). http: exactly as check_url (loopback only). https: any host name, no user-info, path, query or fragment; the port defaults to 443."""
    try:
        u = urllib.parse.urlsplit(url)
        u.port
    except ValueError:
        raise SystemExit("refused: the URL cannot be read")
    if u.scheme == "http":
        host, port = check_url(url)
        return "http", host, port
    if u.scheme != "https":
        raise SystemExit("refused: only https (verified) or http to the loopback address is supported (%r given)" % u.scheme)
    if not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in ("", "/"):
        raise SystemExit("refused: the URL must be https://HOST[:PORT] only")
    return "https", u.hostname, u.port or 443


def _secret_file(path, what):
    try:
        st = os.stat(path)
    except OSError:
        raise SystemExit("refused: the %s file cannot be read" % what)
    if st.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise SystemExit("refused: the %s file must be private to its owner (mode 0600)" % what)
    with open(path) as f:
        v = f.read().strip()
    if len(v) < 16:
        raise SystemExit("refused: the %s is too short" % what)
    return v


def tls_context(ca_file=None):
    """Verified TLS: certificate required, host name checked, 1.2 or later. With ca_file ONLY that CA is trusted (a pinned test or private CA); without it the system store. There is no way to relax it."""
    ctx = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=ca_file) if ca_file else ssl.create_default_context(ssl.Purpose.SERVER_AUTH)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


def _explain(e):
    """A refusal sentence for a connection error: its category only, never header or credential text."""
    if isinstance(e, ssl.SSLCertVerificationError):
        code = getattr(e, "verify_code", 0)
        if code == 10:
            return "the server certificate has expired"
        if code in (62, 64):
            return "the server certificate is not for this host name"
        return "the server certificate is not trusted"
    if isinstance(e, ssl.SSLError):
        return "the TLS connection failed"
    return "the connection failed (%s)" % type(e).__name__


def refusal_for_status(status):
    if 300 <= status < 400:
        return "the access layer redirected the client to a sign-in page (the machine credential is missing, wrong or expired); the redirect was not followed and nothing was forwarded"
    if status == 403:
        return "the access layer refused the machine credential (revoked or not permitted)"
    if status == 401:
        return "the export route refused the export token"
    return "HTTP %d" % status


class Interrupted(Exception):
    pass


def _walk_files(top):
    out = set()
    for d, dn, names in os.walk(top, followlinks=False):
        for n in names:
            out.add(os.path.relpath(os.path.join(d, n), top).replace(os.sep, "/"))
        out.update(os.path.relpath(os.path.join(d, x), top).replace(os.sep, "/") for x in dn if os.path.islink(os.path.join(d, x)))
    return out


def current_generation(into):
    """-> the directory of the last promoted generation, or None."""
    try:
        with open(os.path.join(into, "CURRENT")) as f:
            name = f.read().strip()
    except OSError:
        return None
    d = os.path.join(into, "generations", name)
    return d if name and os.path.isdir(d) else None


def pull(url, token, into, sealed_set=False, verify_set=None, hook=None, ca_file=None, access=None):
    """Stage a NEW immutable generation under INTO/generations/, verify it, then promote it by an atomic rename of the CURRENT pointer. The previous generation is never changed or
    removed. Files unchanged since the last good generation are hard-linked (never written through), the rest are fetched, written as .partial and renamed after their SHA-256 matches.
    The staged tree must equal the manifest EXACTLY (an omitted file or an extra stale file fails). With sealed_set the manifest must hold exactly one top folder with RECOVERY_SET.json in it,
    and verify_set(path_to_set) -> {ok, problems} (deep verification) must pass. A failed generation is renamed to NAME.rejected and kept as evidence; an interrupted one stays NAME.staging."""
    scheme, host, port = check_target(url)
    into = os.path.abspath(into)
    hdr = {"Authorization": "Bearer " + token}
    if scheme == "https":
        if not access or not access.get("id") or not access.get("secret"):
            raise SystemExit("refused: a remote pull needs the machine credential for the access layer as well as the export token")
        if token in (access["id"], access["secret"]) or access["secret"] == access["id"]:
            raise SystemExit("refused: the machine credential and the export token must be separate secrets")
        conn = http.client.HTTPSConnection(host, port, timeout=30, context=tls_context(ca_file))
        hdr.update({"CF-Access-Client-Id": access["id"], "CF-Access-Client-Secret": access["secret"]})
    else:
        if access or ca_file:
            raise SystemExit("refused: cleartext http never carries the machine credential")
        conn = http.client.HTTPConnection(host, port, timeout=30)

    def get(path):
        conn.request("GET", path, headers=hdr)
        r = conn.getresponse()
        return r.status, r.read()
    try:
        return _pull(conn, get, url, into, sealed_set, verify_set, hook)
    finally:
        conn.close()


def _pull(conn, get, url, into, sealed_set, verify_set, hook):
    try:
        st, body = get("/manifest")
    except (OSError, http.client.HTTPException) as e:
        raise SystemExit("refused: " + _explain(e))
    if st != 200:
        raise SystemExit("manifest refused: " + refusal_for_status(st))
    man = json.loads(body)["files"]
    problems = []
    for rel in man:
        if not allowed_rel(rel, sealed_set):
            problems.append("%s: path refused" % rel)
    tops = {rel.split("/")[0] for rel in man}
    if sealed_set:
        if len(tops) != 1:
            problems.append("a sealed set is exactly one folder (found %d)" % len(tops))
        elif (list(tops)[0] + "/RECOVERY_SET.json") not in man:
            problems.append("the sealed set has no RECOVERY_SET.json (an unfinished set, or not a recovery set)")
    digest = hashlib.sha256(json.dumps(man, sort_keys=True).encode()).hexdigest()
    prev = current_generation(into)
    if prev and not problems:
        try:
            with open(prev + ".digest") as f:
                if f.read().strip() == digest:
                    return {"ok": True, "unchanged_generation": os.path.basename(prev), "files": len(man), "fetched": 0, "problems": [], "promoted": False}
        except OSError:
            pass
    gens = os.path.join(into, "generations")
    os.makedirs(gens, exist_ok=True)
    name = "g-%s-%s-%d-%s" % (time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()), digest[:8], os.getpid(), os.urandom(3).hex())   # unique even for an immediate retry of an interrupted attempt (its .staging is kept)
    stage = os.path.join(gens, name + ".staging")
    result = {"ok": False, "generation": name, "files": len(man), "fetched": 0, "linked": 0, "problems": problems, "promoted": False}
    if problems:
        return result
    os.makedirs(stage)
    fetched = 0
    for rel, meta in sorted(man.items()):
        dst = os.path.join(stage, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        old = os.path.join(prev, rel) if prev else None
        if old and os.path.isfile(old) and not os.path.islink(old) and os.path.getsize(old) == meta["size"] and sha(old) == meta["sha256"]:
            os.link(old, dst)
            result["linked"] += 1
            continue
        try:
            st, data = get("/file?path=" + urllib.parse.quote(rel))
        except (OSError, http.client.HTTPException) as e:
            problems.append("transfer interrupted at %s (%s): the staged files are kept as %s and nothing was promoted" % (rel, type(e).__name__, os.path.basename(stage)))
            result["problems"] = problems
            result["interrupted"] = True
            return result
        if st != 200 or hashlib.sha256(data).hexdigest() != meta["sha256"]:
            problems.append("%s: transfer failed or checksum differs" % rel)
            continue
        with open(dst + ".partial", "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(dst + ".partial", dst)
        os.chmod(dst, 0o444)       # linked into later generations: never written through
        fetched += 1
        result["fetched"] = fetched
        if hook:
            hook(fetched, rel)
    have = _walk_files(stage)
    missing, extra = sorted(set(man) - have), sorted(have - set(man))
    problems += ["missing from the staged copy: %s" % m for m in missing[:20]] + ["not in the manifest (stale): %s" % e for e in extra[:20]]
    if not problems and sealed_set:
        v = (verify_set or (lambda d: {"ok": False, "problems": ["no verifier given"]}))(os.path.join(stage, list(tops)[0]))
        if not v.get("ok"):
            problems += ["deep verification: " + x for x in v.get("problems", ["failed"])[:10]]
    if problems:
        os.rename(stage, os.path.join(gens, name + ".rejected"))
        result["problems"] = problems
        return result
    final = os.path.join(gens, name)
    os.rename(stage, final)
    with open(final + ".digest", "w") as f:
        f.write(digest + "\n")
        f.flush()
        os.fsync(f.fileno())
    tmp = os.path.join(into, "CURRENT.tmp")
    with open(tmp, "w") as f:
        f.write(name + "\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, os.path.join(into, "CURRENT"))
    result.update(ok=True, promoted=True, problems=[])
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--folder", action="append")
    s.add_argument("--set", help="serve one finished recovery set (refused if it is unfinished or has no RECOVERY_SET.json)")
    s.add_argument("--token-file", required=True)
    s.add_argument("--port", type=int, default=0)
    s.add_argument("--host", default="127.0.0.1")
    c = sub.add_parser("pull")
    c.add_argument("--url", required=True)
    c.add_argument("--token-file", required=True)
    c.add_argument("--into", required=True)
    c.add_argument("--set", action="store_true", help="the served folder is one sealed recovery set: require RECOVERY_SET.json and deep-verify before promoting")
    c.add_argument("--ca-file", help="https only: trust ONLY this CA file (a private or test CA); default is the system store")
    c.add_argument("--access-id-file", help="https only: file holding the machine credential's id (private file)")
    c.add_argument("--access-secret-file", help="https only: file holding the machine credential's secret (private file)")
    a = ap.parse_args(argv)
    if a.cmd == "serve":
        folders = list(a.folder or [])
        if a.set:
            sd = os.path.abspath(a.set)
            if sd.endswith(".partial") or not os.path.isfile(os.path.join(sd, "RECOVERY_SET.json")):
                raise SystemExit("refused: %s is not a finished recovery set" % sd)
            folders.append(sd)
        if not folders:
            raise SystemExit("refused: nothing to serve")
        srv = serve(folders, a.token_file, a.port, a.host, hidden_ok=bool(a.set and not a.folder))
        print(json.dumps({"listening": "%s:%d" % srv.server_address[:2]}), flush=True)
        srv.serve_forever()
        return 0
    access = None
    if a.url.startswith("https:"):
        if not (a.access_id_file and a.access_secret_file):
            raise SystemExit("refused: a remote pull needs --access-id-file and --access-secret-file")
        import credential_binding as CB
        origin = CB.origin_of(a.url)                                   # each credential is bound to THIS origin and checked before any connection
        tok = CB.load(a.token_file, origin, "export_token")
        access = {"id": CB.load(a.access_id_file, origin, "machine_id"), "secret": CB.load(a.access_secret_file, origin, "machine_secret")}
    else:
        with open(a.token_file) as f:
            tok = f.read().strip()
    ver = None
    if a.set:
        import recovery_set as RS
        ver = lambda d: RS.verify(d, deep=True)  # noqa: E731
    res = pull(a.url, tok, a.into, sealed_set=a.set, verify_set=ver, ca_file=a.ca_file, access=access)
    print(json.dumps(res, sort_keys=True))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

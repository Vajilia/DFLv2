#!/usr/bin/env python3
"""Render, check and lint the PRIVATE rehearsal Caddy block (deploy/rehearsal/Caddyfile.rehearsal.template). Standard library only; run with `python3 -I`.

    render_rehearsal_caddy.py render --host H --tls MODE --auth-file F --feed-root D --site-root D [--tls-cert C --tls-key K] [--out FILE]
    render_rehearsal_caddy.py check-auth FILE [--require-root-owner]
    render_rehearsal_caddy.py lint FILE

It prints nothing from the credentials file, ever (not even on an error). Exit 0 ok, 1 refused. There is no mode that renders an open site: a render without a valid credentials file is refused,
and the rendered text is linted before it is returned (credentials first, no log, no proxy, no listing, no plain-HTTP or wildcard site address, no environment defaults).

TLS modes (docs/PRIVATE_ACCESS_REHEARSAL_2026-12-22.md):
  acme-name  the host is a DNS name; Caddy's automatic HTTPS (ACME) issues the certificate. Needs a DNS record that this effort has not made.
  acme-ip    the host is a public IPv4 address; Let's Encrypt's `shortlived` profile issues an IP-address certificate (6 days). Needs Caddy support for the profile (first gate on the host).
  external   a certificate pair that Certbot issued (explicit issuance) and a deploy hook copied to /etc/dfl-tls/HOST/{fullchain,privkey}.pem; Caddy only loads it. Host: public IPv4 or DNS name.
             The pair must pass `check-tls-pair` first. Preferred for an IP address until native issuance is verified for the pinned Caddy version.
  files      TESTS ONLY: an explicit certificate and key, and only for localhost / 127.0.0.1 / *.localhost / *.test, so a certificate that browsers do not trust can never sit on a public name.
"""
import argparse
import ipaddress
import os
import re
import stat
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(os.path.dirname(HERE), "deploy", "rehearsal", "Caddyfile.rehearsal.template")
MODES = ("acme-name", "acme-ip", "files", "external")
ACME80_TEMPLATE = os.path.join(os.path.dirname(HERE), "deploy", "rehearsal", "Caddyfile.rehearsal-acme80.template")
TLS_DIR = "/etc/dfl-tls"
PATH_RE = re.compile(r"^/[A-Za-z0-9_./-]{1,200}$")
USER_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
HASH_RE = re.compile(r"^\$2[aby]\$(\d\d)\$[./A-Za-z0-9]{53}$")
LABEL_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")


class Refused(Exception):
    pass


def _path(value, what):
    if not isinstance(value, str) or not PATH_RE.match(value) or ".." in value.split("/") or "//" in value:
        raise Refused("%s must be an absolute path of plain characters with no '..'" % what)
    return value


def check_host(host, mode):
    """-> the site address text. A DNS name (acme-name), a public IPv4 (acme-ip), or a test address (files)."""
    if not isinstance(host, str) or not host or host != host.strip() or host != host.lower():
        raise Refused("the host must be a plain lower-case name or address")
    if mode == "files":
        base, _, port = host.partition(":")
        if port and not (port.isdigit() and 1 <= int(port) <= 65535):
            raise Refused("bad port")
        if not (base in ("localhost", "127.0.0.1") or base.endswith(".localhost") or base.endswith(".test")):
            raise Refused("mode 'files' (an explicit test certificate) is for localhost / 127.0.0.1 / *.localhost / *.test only")
        if base != "localhost" and base != "127.0.0.1" and not all(LABEL_RE.match(x) for x in base.split(".")):
            raise Refused("bad test host name")
        return host
    if mode in ("acme-ip", "external") and not _is_ip(host):
        if mode == "external":
            return check_host(host, "acme-name")
    if mode in ("acme-ip", "external"):
        try:
            ip = ipaddress.IPv4Address(host)
        except ValueError:
            raise Refused("mode 'acme-ip' needs a public IPv4 address (a certificate for a name is mode 'acme-name')")
        if not ip.is_global:
            raise Refused("that address is not a public address: no certificate authority issues for it")
        return host
    if mode == "acme-name":
        labels = host.split(".")
        if len(host) > 253 or len(labels) < 2 or not all(LABEL_RE.match(x) for x in labels) or labels[-1].isdigit():
            raise Refused("mode 'acme-name' needs a DNS name with at least two labels (and not an address)")
        if labels[-1] in ("localhost", "test", "local", "internal", "invalid", "example"):
            raise Refused("that is not a public DNS name")
        return host
    raise Refused("unknown TLS mode %r (one of %s)" % (mode, ", ".join(MODES)))


def _is_ip(host):
    try:
        ipaddress.IPv4Address(host)
        return True
    except ValueError:
        return False


def external_paths(host, tls_dir=TLS_DIR):
    d = _path(tls_dir, "the certificate folder") + "/" + host
    return d + "/fullchain.pem", d + "/privkey.pem"


def tls_block(mode, cert=None, key=None):
    if mode == "acme-name":
        return "# tls: Caddy's automatic HTTPS (ACME) for this DNS name; no certificate file, no `tls internal`, no `insecure`"
    if mode == "acme-ip":
        return "tls {\n\t\tissuer acme {\n\t\t\tprofile shortlived\n\t\t}\n\t}"
    if mode in ("files", "external"):
        return "tls %s %s" % (_path(cert, "the test certificate"), _path(key, "the test key"))
    raise Refused("unknown TLS mode")


def check_auth_file(path, require_root_owner=False):
    """The credentials file is exactly one `basic_auth` block with one bcrypt entry, a plain regular file, not readable by everyone. -> list of problems (never any content)."""
    bad = []
    try:
        _path(path, "the credentials file")
    except Refused as e:
        return [str(e)]
    try:
        st = os.lstat(path)
    except OSError:
        return ["the credentials file does not exist (create it on the server with `caddy hash-password`; a missing file must stop the install)"]
    if not stat.S_ISREG(st.st_mode):
        return ["the credentials file is not a plain file (no links, no devices)"]
    if st.st_mode & 0o007:
        bad.append("the credentials file is readable or writable by everyone (mode %o): use 0640" % (st.st_mode & 0o777))
    if st.st_mode & 0o133:
        bad.append("the credentials file is writable by its group or executable (mode %o): use 0640" % (st.st_mode & 0o777))
    if require_root_owner and st.st_uid != 0:
        bad.append("the credentials file is not owned by root")
    if st.st_size > 4096:
        return bad + ["the credentials file is far larger than one entry"]
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError):
        return bad + ["the credentials file cannot be read as text"]
    lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if len(lines) != 3 or lines[0] != "basic_auth {" or lines[2] != "}":
        return bad + ["the credentials file must be exactly one `basic_auth { USER HASH }` block (one entry; no other directive)"]
    parts = lines[1].split()
    if len(parts) != 2:
        return bad + ["the entry must be `USER HASH` (a user name and a bcrypt hash)"]
    if not USER_RE.match(parts[0]):
        bad.append("the user name must be 1-32 letters, digits, '_' or '-'")
    m = HASH_RE.match(parts[1])
    if not m:
        bad.append("the second field is not a bcrypt hash (made by `caddy hash-password`; a plain password is refused)")
    elif int(m.group(1)) < 10:
        bad.append("the bcrypt cost is below 10")
    return bad


def lint(text):
    """Structural rules the rendered block must meet. -> list of problems. Pure text; the real Caddy still has the last word."""
    bad = []
    code = [re.sub(r"\s+#.*$", "", ln).rstrip() for ln in text.splitlines()]
    code = [ln for ln in code if ln.strip() and not ln.strip().startswith("#")]
    if any(re.search(r"__[A-Z_]+__", ln) for ln in code):
        bad.append("an unfilled placeholder is left")
    if not code or not code[0].endswith(" {") or code[0].count(" ") != 1:
        return bad + ["the first line must open exactly one site block with one address"]
    addr = code[0][:-2]
    if re.match(r"^(https?://|:)", addr) or "*" in addr or "," in addr or addr.startswith("["):
        bad.append("the site address must be one exact host (no scheme, no bare port, no wildcard, no list)")
    if sum(1 for ln in code if re.match(r"^\S", ln) and ln != "}" and not ln.endswith(" {")) or sum(1 for ln in code if re.match(r"^\S.*\{$", ln)) != 1:
        bad.append("exactly one top-level block is allowed")
    imp = [i for i, ln in enumerate(code) if re.match(r"^\s*import\s", ln)]
    route = [i for i, ln in enumerate(code) if ln == "\troute {"]            # the site block's own route (a nested one is deeper)
    if len(imp) != 1 or len(route) != 1 or imp[0] != route[0] + 1:
        bad.append("the credentials import must be the ONE import and the first thing in the route")
    if imp and re.search(r"[*?\[\]{}]", code[imp[0]]):
        bad.append("the credentials import must name one file (a glob that matches nothing would leave the site open)")
    if route and imp:
        before = code[1:route[0]]                              # between the site address and the route: only the certificate block and the compressor
        tls_ok = re.compile(r"^\s*(tls\b.*|encode gzip|issuer acme \{|profile shortlived|\}|)$")
        if any(not tls_ok.match(ln) for ln in before):
            bad.append("something other than the certificate block and `encode gzip` comes before the credentials")
    banned = [
        (r"^\s*log\b", "no access log"), (r"log_credentials", "no logging of credentials"), (r"reverse_proxy", "no proxy (the owner control is not routed)"),
        (r"\bbrowse\b", "no directory listing"), (r"auto_https", "no auto_https switch"), (r"\binsecure\b|tls\s+internal|skip_verify|on_demand", "no relaxed TLS"),
        (r"\{\$|\{env\.", "no environment values (a default would be an open fallback)"), (r"^\s*admin\b|^\s*debug\b", "no global switches"),
        (r"\bfile_server\b.*\bhide\b", "no hide lists (the explicit 404 rules do that)"), (r"^\s*(handle|handle_path|route|redir|rewrite)\s+\S*owner", "no owner route"),
    ]
    for rx, why in banned:
        if any(re.search(rx, ln) for ln in code):
            bad.append("not allowed: " + why)
    if not any("file_server" in ln for ln in code):
        bad.append("the block serves nothing")
    return bad


def render(host, mode, auth_file, feed_root, site_root, cert=None, key=None, template=TEMPLATE, require_root_owner=False, tls_dir=TLS_DIR):
    addr = check_host(host, mode)
    if mode == "external":
        cert, key = external_paths(addr, tls_dir)
    problems = check_auth_file(auth_file, require_root_owner)
    if problems:
        raise Refused("the credentials file is not acceptable: " + "; ".join(problems))
    feed_root, site_root = _path(feed_root, "the feed root"), _path(site_root, "the site root")
    for r in (feed_root, site_root):
        if re.search(r"(^|/)(private|monitor|owner_control|league|store|guard)(/|$)", r):
            raise Refused("a served root must never be, or sit inside, a private folder")
    a, b = feed_root.rstrip("/") + "/", site_root.rstrip("/") + "/"
    if a == b or a.startswith(b) or b.startswith(a):
        raise Refused("the feed and site roots must be two separate folders, neither inside the other")
    with open(template, encoding="utf-8") as f:
        text = f.read()
    for ph in ("__HOST__", "__TLS__", "__AUTH_FILE__", "__FEED_ROOT__", "__SITE_ROOT__"):
        if ph not in text:
            raise Refused("the template lacks %s" % ph)
    values = {"__TLS__": tls_block(mode, cert, key), "__HOST__": addr, "__AUTH_FILE__": auth_file, "__FEED_ROOT__": feed_root, "__SITE_ROOT__": site_root}
    out = []
    for ln in text.splitlines(True):
        if not ln.lstrip().startswith("#"):                    # comment lines keep their placeholder names: a filled-in value must never spill out of a comment
            for k, v in values.items():
                ln = ln.replace(k, v)
        out.append(ln)
    text = "".join(out)
    problems = lint(text)
    if problems:
        raise Refused("the rendered block fails its own lint: " + "; ".join(problems))
    return text


# ---------------------------------------------------------------------------------------------------------------------------------- the plain-HTTP challenge block
def render_acme80(host, webroot, mode="external", http_port=None, https_port=None, template=ACME80_TEMPLATE):
    """The plain-HTTP block that serves ONLY the CA's HTTP-01 challenge files and redirects everything else to HTTPS. Test hosts (localhost) may name their two ports."""
    base = host.partition(":")[0]
    test = base in ("localhost", "127.0.0.1") or base.endswith(".localhost") or base.endswith(".test")
    if ":" in host and not test:
        raise Refused("a public host is named without a port")
    addr = check_host(base, "files" if test else ("acme-ip" if _is_ip(host) else "acme-name"))
    webroot = _path(webroot, "the challenge folder")
    if re.search(r"(^|/)(private|monitor|owner_control|league|store|guard|feed|site)(/|$)", webroot):
        raise Refused("the challenge folder must be a folder of its own, never a viewer, feed or private folder")
    if not test and (http_port or https_port):
        raise Refused("ports may be named only for a test host")
    site = "http://%s%s" % (addr, ":%d" % http_port if http_port else "")
    catchall = "http://%s" % (":%d" % http_port if http_port else "")
    target = "%s%s" % (addr, ":%d" % https_port if https_port else "")
    with open(template, encoding="utf-8") as f:
        text = f.read()
    out = []
    for ln in text.splitlines(True):
        if not ln.lstrip().startswith("#"):
            ln = ln.replace("__SITE__", site).replace("__CATCHALL__", catchall).replace("__WEBROOT__", webroot).replace("__HTTPS_HOST__", target)
        out.append(ln)
    text = "".join(out)
    problems = lint_acme80(text)
    if problems:
        raise Refused("the rendered challenge block fails its own lint: " + "; ".join(problems))
    return text


def lint_acme80(text):
    """Exactly two top-level blocks: (1) the exact plain-HTTP host (challenge files and the fixed redirect) and (2) the catch-all that answers every other HTTP host with a bare 421."""
    bad = []
    code = [re.sub(r"\s+#.*$", "", ln).rstrip() for ln in text.splitlines()]
    code = [ln for ln in code if ln.strip() and not ln.strip().startswith("#")]
    if any(re.search(r"__[A-Z_]+__", ln) for ln in code):
        bad.append("an unfilled placeholder is left")
    blocks, cur = [], None
    for ln in code:
        if cur is None:
            if re.match(r"^\S.* \{$", ln):
                cur = [ln]
            else:
                return bad + ["text outside any block"]
        elif ln == "}":
            cur.append(ln)
            blocks.append(cur)
            cur = None
        else:
            cur.append(ln)
    if cur is not None:
        return bad + ["a block is not closed"]
    if len(blocks) != 2:
        return bad + ["exactly two top-level blocks are allowed: the exact host and the catch-all that answers 421"]
    first, second = blocks
    if not re.match(r"^http://[a-z0-9.:-]+ \{$", first[0]):
        return bad + ["the first block must open with exactly one plain-HTTP host address"]
    if not re.match(r"^http://(:[0-9]+)? \{$", second[0]):
        bad.append("the second block must be the plain-HTTP catch-all with no host name")
    if [ln.strip() for ln in second[1:-1]] != ["respond 421"]:
        bad.append("the catch-all may contain nothing but `respond 421` (no Location, no body, no redirect)")
    body = "\n".join(first[1:-1])
    want = ["handle /.well-known/acme-challenge/* {", "header Cache-Control \"no-store\"", "root * ", "file_server", "}", "handle {", "redir https://", "}"]
    if [ln.strip() for ln in first[1:-1] if ln.strip()][0] != want[0]:
        bad.append("the challenge path must be the first and only thing served")
    for ln in first[1:-1]:
        t = ln.strip()
        if not (t in ("handle /.well-known/acme-challenge/* {", "header Cache-Control \"no-store\"", "file_server", "}", "handle {") or re.match(r"^root \* /[A-Za-z0-9_./-]+$", t)
                or re.match(r"^redir https://[a-z0-9.:-]+\{uri\} 308$", t)):
            bad.append("a line outside the allowed set: " + t[:40])
    for rx, why in ((r"\bbrowse\b", "no listing"), (r"^\s*log\b", "no log"), (r"reverse_proxy|import|basic_auth|respond", "nothing but the challenge and the redirect")):
        if re.search(rx, body, re.M):
            bad.append("not allowed: " + why)
    if first[-1] != "}" or "file_server" not in body or "redir https://" not in body:
        bad.append("the challenge server and the redirect are both required")
    return bad


# ---------------------------------------------------------------------------------------------------------------------------------- the top-level Caddyfile of the rehearsal host
# Found on the real host 2026-12-22 (test_11): Caddy's automatic HTTP->HTTPS redirect (https://caddyserver.com/docs/automatic-https) answers a request for a host our blocks do not name with
# a redirect to that Host header. The cure is ONE global option, in the top-level file of the ISOLATED rehearsal host only (never the existing website), plus the catch-all 421 block above.
GLOBAL_REDIRECTS_OFF = "auto_https disable_redirects"


def render_toplevel(conf_d="/etc/caddy/conf.d"):
    conf_d = _path(conf_d, "the include folder")
    text = ("# The top-level Caddyfile of the ISOLATED private rehearsal host (rendered by tools/render_rehearsal_caddy.py render-toplevel). One global block, one import. Never put this on the existing website.\n"
            "{\n\t%s\n}\n\nimport %s/*.caddy\n" % (GLOBAL_REDIRECTS_OFF, conf_d))
    problems = lint_toplevel(text)
    if problems:
        raise Refused("the rendered top-level file fails its own lint: " + "; ".join(problems))
    return text


def _code(text):
    return [re.sub(r"\s+#.*$", "", ln).rstrip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]


def lint_toplevel(text):
    """The rehearsal top-level file is exactly: one global block holding only the redirect switch, then one import of a conf.d folder's *.caddy files."""
    code = _code(text)
    if len(code) != 4 or code[0] != "{" or code[1].strip() != GLOBAL_REDIRECTS_OFF or code[2] != "}" or not re.match(r"^import /[A-Za-z0-9_./-]+/\*\.caddy$", code[3]):
        return ["the top-level file must be one global block (only `%s`) followed by one `import <folder>/*.caddy`" % GLOBAL_REDIRECTS_OFF]
    return []


def toplevel_may_replace(text):
    """True only if replacing this top-level file cannot take an existing website away: empty, already ours, import-only, or Caddy's own packaged default page."""
    code = _code(text)
    if not code or not lint_toplevel(text):
        return True
    if len(code) == 1 and re.match(r"^import /[A-Za-z0-9_./-]+/\*\.caddy$", code[0]):
        return True
    allowed = {":80 {", "root * /usr/share/caddy", "file_server", "}", "import Caddyfile.d/*.caddyfile", "import Caddyfile.d/*"}
    return all(ln.strip() in allowed for ln in code) and any(ln.strip() == "root * /usr/share/caddy" for ln in code)


# ---------------------------------------------------------------------------------------------------------------------------------- the certificate pair
def _openssl(*args, data=None):
    import subprocess
    r = subprocess.run(["openssl", *args], input=data, capture_output=True, text=True, timeout=30)
    return r.returncode, r.stdout, r.stderr


def check_tls_pair(host, folder, min_hours=84.0, require_root_owner=False):
    """The pair Caddy will load: both files plain, the key not readable by everyone, the key belongs to the certificate, the certificate names this host, it is valid for at least
    `min_hours` more, and the chain file holds more than the leaf. -> list of problems (never any key material)."""
    import time
    bad = []
    cert, key = os.path.join(folder, "fullchain.pem"), os.path.join(folder, "privkey.pem")
    for p, what in ((cert, "certificate chain"), (key, "private key")):
        try:
            st = os.lstat(p)
        except OSError:
            bad.append("the %s file is missing" % what)
            continue
        if not stat.S_ISREG(st.st_mode):
            bad.append("the %s is not a plain file" % what)
        if require_root_owner and st.st_uid != 0:
            bad.append("the %s is not owned by root" % what)
    if bad:
        return bad
    if os.lstat(key).st_mode & 0o137:
        bad.append("the private key is readable by everyone or writable by its group (mode %o): use 0640 root:<Caddy's group>" % (os.lstat(key).st_mode & 0o777))
    if os.lstat(cert).st_mode & 0o022:
        bad.append("the certificate file is writable by group or others")
    try:
        with open(cert, encoding="ascii") as f:
            chain = f.read()
    except (OSError, UnicodeDecodeError):
        return bad + ["the certificate file cannot be read as PEM text"]
    if chain.count("-----BEGIN CERTIFICATE-----") < 2:
        bad.append("the chain file holds only one certificate: the intermediate is missing (use fullchain.pem)")
    rc, pub1, _ = _openssl("x509", "-in", cert, "-noout", "-pubkey")
    rc2, pub2, _ = _openssl("pkey", "-in", key, "-pubout")
    if rc or rc2:
        return bad + ["openssl could not read the certificate or the key"]
    if pub1.strip() != pub2.strip():
        bad.append("the private key does not belong to the certificate")
    rc, out, _ = _openssl("x509", "-in", cert, "-noout", "-ext", "subjectAltName")
    names = re.findall(r"(?:DNS:|IP Address:)([^,\s]+)", out) if rc == 0 else []
    if host not in names:
        bad.append("the certificate does not name %s (it names %d other identifier(s))" % (host, len(names)))
    rc, out, _ = _openssl("x509", "-in", cert, "-noout", "-checkend", str(int(min_hours * 3600)))
    if rc != 0:
        bad.append("the certificate expires in less than %.0f hours" % min_hours)
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser(prog="render_rehearsal_caddy")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("render")
    p.add_argument("--host", required=True)
    p.add_argument("--tls", required=True, choices=MODES)
    p.add_argument("--auth-file", required=True)
    p.add_argument("--feed-root", required=True)
    p.add_argument("--site-root", required=True)
    p.add_argument("--tls-cert")
    p.add_argument("--tls-key")
    p.add_argument("--tls-dir", default=TLS_DIR)
    p.add_argument("--out")
    p.add_argument("--require-root-owner", action="store_true")
    p = sub.add_parser("render-acme80")
    p.add_argument("--host", required=True)
    p.add_argument("--webroot", required=True)
    p.add_argument("--http-port", type=int)
    p.add_argument("--https-port", type=int)
    p.add_argument("--out")
    p = sub.add_parser("render-toplevel")
    p.add_argument("--conf-d", default="/etc/caddy/conf.d")
    p.add_argument("--out")
    p = sub.add_parser("check-toplevel")
    p.add_argument("file")
    p = sub.add_parser("may-replace-toplevel")
    p.add_argument("file")
    p = sub.add_parser("check-tls-pair")
    p.add_argument("--host", required=True)
    p.add_argument("--folder", required=True)
    p.add_argument("--min-hours", type=float, default=84.0)
    p.add_argument("--require-root-owner", action="store_true")
    p = sub.add_parser("check-auth")
    p.add_argument("file")
    p.add_argument("--require-root-owner", action="store_true")
    p = sub.add_parser("lint")
    p.add_argument("file")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "render":
            text = render(a.host, a.tls, a.auth_file, a.feed_root, a.site_root, a.tls_cert, a.tls_key, require_root_owner=a.require_root_owner, tls_dir=a.tls_dir)
            if a.out:
                fd = os.open(a.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(text)
            else:
                sys.stdout.write(text)
            return 0
        if a.cmd == "render-acme80":
            text = render_acme80(a.host, a.webroot, http_port=a.http_port, https_port=a.https_port)
            if a.out:
                fd = os.open(a.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(text)
            else:
                sys.stdout.write(text)
            return 0
        if a.cmd == "render-toplevel":
            text = render_toplevel(a.conf_d)
            if a.out:
                fd = os.open(a.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(text)
            else:
                sys.stdout.write(text)
            return 0
        if a.cmd == "check-toplevel":
            bad = lint_toplevel(open(a.file, encoding="utf-8").read())
            for b in bad:
                print("FAIL " + b)
            return 1 if bad else 0
        if a.cmd == "may-replace-toplevel":
            ok = toplevel_may_replace(open(a.file, encoding="utf-8").read())
            print("%s %s" % ("PASS" if ok else "FAIL", "it may be replaced by the rehearsal top-level file" if ok else "it holds other configuration (it may belong to an existing website): left alone"))
            return 0 if ok else 1
        if a.cmd == "check-tls-pair":
            bad = check_tls_pair(a.host, a.folder, a.min_hours, a.require_root_owner)
            for b in bad:
                print("FAIL " + b)
            if not bad:
                print("PASS the pair is complete, matches, names %s and is valid for at least %.0f more hours" % (a.host, a.min_hours))
            return 1 if bad else 0
        if a.cmd == "check-auth":
            bad = check_auth_file(a.file, a.require_root_owner)
            for b in bad:
                print("FAIL " + b)
            if not bad:
                print("PASS the credentials file is one basic_auth entry with a bcrypt hash, and is not readable by everyone")
            return 1 if bad else 0
        with open(a.file, encoding="utf-8") as f:
            bad = lint(f.read())
        for b in bad:
            print("FAIL " + b)
        if not bad:
            print("PASS the rendered block meets the structural rules")
        return 1 if bad else 0
    except Refused as e:
        print("REFUSED: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

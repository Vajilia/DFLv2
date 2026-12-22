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
MODES = ("acme-name", "acme-ip", "files")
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
    if mode == "acme-ip":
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


def tls_block(mode, cert=None, key=None):
    if mode == "acme-name":
        return "# tls: Caddy's automatic HTTPS (ACME) for this DNS name; no certificate file, no `tls internal`, no `insecure`"
    if mode == "acme-ip":
        return "tls {\n\t\tissuer acme {\n\t\t\tprofile shortlived\n\t\t}\n\t}"
    if mode == "files":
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


def render(host, mode, auth_file, feed_root, site_root, cert=None, key=None, template=TEMPLATE, require_root_owner=False):
    addr = check_host(host, mode)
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
    p.add_argument("--out")
    p.add_argument("--require-root-owner", action="store_true")
    p = sub.add_parser("check-auth")
    p.add_argument("file")
    p.add_argument("--require-root-owner", action="store_true")
    p = sub.add_parser("lint")
    p.add_argument("file")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "render":
            text = render(a.host, a.tls, a.auth_file, a.feed_root, a.site_root, a.tls_cert, a.tls_key, require_root_owner=a.require_root_owner)
            if a.out:
                fd = os.open(a.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(text)
            else:
                sys.stdout.write(text)
            return 0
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

#!/usr/bin/env python3
"""Render and lint the PROPOSED public-viewing Caddy block (deploy/public/Caddyfile.public.template). Standard library only; run with `python3 -I`.

    render_public_caddy.py render --host H[,H2,...] --tls MODE --feed-root DIR --site-root DIR [--tls-cert F --tls-key F]

Nothing here deploys anything. There is no sign-in layer in this block, so the lint is stricter than the private rehearsal's: the served roots must not sit in or contain a private folder,
there must be no proxy, no log directive, no owner route and no handler other than the two file servers, and the explicit 404 and 405 rules must be present and in front of them."""
import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import render_rehearsal_caddy as R  # noqa: E402

TEMPLATE = os.path.join(os.path.dirname(HERE), "deploy", "public", "Caddyfile.public.template")
Refused = R.Refused
PLACEHOLDERS = ("__HOST__", "__TLS__", "__FEED_ROOT__", "__SITE_ROOT__")
PRIVATE_ROOT_RE = re.compile(r"(^|/)(private|monitor|owner_control|league|store|guard)(/|$)")


def lint(text):
    """-> list of problems (empty = acceptable). Looks only at non-comment lines."""
    code = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    joined = "\n".join(code)
    bad = []
    for rx, why in ((r"^log\b", "no access log"), (r"log_credentials", "no logging of credentials"), (r"reverse_proxy", "no proxy (the owner control is never routed)"),
                    (r"\bbrowse\b", "no directory listing"), (r"^(handle|handle_path|route|redir|rewrite)\s+\S*owner", "no owner route"), (r"basic_auth|import\s", "no sign-in layer or import in the public block"),
                    (r"__[A-Z_]+__", "an unfilled placeholder")):
        if re.search(rx, joined, re.M | re.I):
            bad.append(why)
    first = [i for i, ln in enumerate(code) if ln.startswith("@writes")]
    five = [i for i, ln in enumerate(code) if ln == "respond @writes 405"]
    hid = [i for i, ln in enumerate(code) if ln == "respond @hidden 404"]
    priv = [i for i, ln in enumerate(code) if ln == "respond @private 404"]
    fs = [i for i, ln in enumerate(code) if ln.startswith("file_server")]
    if not (first and five and hid and priv and fs):
        bad.append("the 405, hidden-name and private-name rules or the file servers are missing")
    elif not (max(five[0], hid[0], priv[0]) < min(fs)):
        bad.append("the 405 and 404 rules must come before every file server")
    if len(fs) != 2:
        bad.append("exactly two file servers (the feed and the viewer) are expected")
    return bad


def render(host, mode, feed_root, site_root, cert=None, key=None, template=TEMPLATE):
    names = [h.strip() for h in str(host).split(",")]
    if not names or any(not n for n in names) or len(set(names)) != len(names):
        raise Refused("the host list must be one or more different, non-empty names separated by commas")
    addr = ", ".join(R.check_host(n, mode) for n in names)
    feed_root, site_root = R._path(feed_root, "the feed root"), R._path(site_root, "the site root")
    for r in (feed_root, site_root):
        if PRIVATE_ROOT_RE.search(r):
            raise Refused("a served root must never be, or sit inside, a private folder")
    a, b = feed_root.rstrip("/") + "/", site_root.rstrip("/") + "/"
    if a == b or a.startswith(b) or b.startswith(a):
        raise Refused("the feed and site roots must be two separate folders, neither inside the other")
    with open(template, encoding="utf-8") as f:
        text = f.read()
    for ph in PLACEHOLDERS:
        if ph not in text:
            raise Refused("the template lacks %s" % ph)
    values = {"__TLS__": R.tls_block(mode, cert, key), "__HOST__": addr, "__FEED_ROOT__": feed_root, "__SITE_ROOT__": site_root}
    out = []
    for ln in text.splitlines(True):
        if not ln.lstrip().startswith("#"):
            for k, v in values.items():
                ln = ln.replace(k, v)
        out.append(ln)
    text = "".join(out)
    problems = lint(text)
    if problems:
        raise Refused("the rendered block fails its own lint: " + "; ".join(problems))
    return text


def main(argv=None):
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("render")
    r.add_argument("--host", required=True); r.add_argument("--tls", required=True, choices=R.MODES)
    r.add_argument("--feed-root", required=True); r.add_argument("--site-root", required=True)
    r.add_argument("--tls-cert"); r.add_argument("--tls-key")
    a = p.parse_args(argv)
    try:
        sys.stdout.write(render(a.host, a.tls, a.feed_root, a.site_root, a.tls_cert, a.tls_key))
    except Refused as e:
        print("REFUSED: %s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

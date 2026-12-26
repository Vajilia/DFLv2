#!/usr/bin/env python3
"""Offline browser matrix for the public viewer: two INDEPENDENT browser sessions and mobile viewports, served by the HARDENED public Caddy block over local TLS.

  python3 -I tools/viewer_layout_check.py --out DIR [--feed DIR] [--caddy PATH]

Everything is disposable (a fresh directory under DIR) and local: the site is the repository's site/, the feed is the frozen fixture tests/fixtures/feed_v1 (or --feed), Caddy listens on a free loopback port with a
throw-away test certificate that Chrome trusts by SPKI pin (no blanket certificate bypass). No league, no clock, no result of any team is read.

For each viewport (desktop 1280x800, mobile 390x844 and 360x740, touch) and each section of the navigation: the page loads with no uncaught error, no CSP violation, no 5xx; the document has no horizontal
overflow; every visible link/button/field is at least 24x24 CSS px (WCAG 2.2 minimum; the number under 44 is reported, not failed); the header and navigation are reachable. Two separate browser contexts
(separate storage, as two visitors) load the home page at once and must show the same published release. 404s from optional files are listed, not failed. Screenshots go to DIR.
Not covered here (see tests/e2e_broadcast_demo.py): the live broadcast (hold, rewind, late joiner), which needs the daemon.
Exit status 0 only if no FAIL line was printed."""
import argparse
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in ("src", "tools", "tests"):
    sys.path.insert(0, str(ROOT / p))
import render_public_caddy as P  # noqa: E402
import rehearsal_tls_standin as S  # noqa: E402
from test_public_caddy import Server, free_port  # noqa: E402

VIEWPORTS = (("desktop", dict(viewport={"width": 1280, "height": 800})),
             ("mobile-390x844", dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)),
             ("mobile-360x740", dict(viewport={"width": 360, "height": 740}, device_scale_factor=2, is_mobile=True, has_touch=True)))
ROUTES = ("", "watch", "schedule", "standings", "playoffs", "teams", "calendar", "history", "honors", "rules", "map")
JS_METRICS = """() => {
  const de = document.documentElement, vw = window.innerWidth;
  const small = [], wide = [];
  for (const e of document.querySelectorAll('a[href], button, input, select, textarea, summary, [role=button]')) {
    const r = e.getBoundingClientRect(), cs = getComputedStyle(e);
    if (!r.width || !r.height || cs.visibility === 'hidden' || cs.display === 'none') continue;
    const inline = cs.display === 'inline' && e.tagName === 'A' && e.closest('p, li, td, span, div') && e.textContent.trim().length > 0 && !e.closest('nav');
    if (!inline && (r.width < 24 || r.height < 24)) small.push((e.textContent || e.getAttribute('aria-label') || e.tagName).trim().slice(0, 30) + ' ' + Math.round(r.width) + 'x' + Math.round(r.height));
    if (!inline && (r.width < 44 || r.height < 44)) wide.push(1);
  }
  const over = [];
  for (const e of document.body.querySelectorAll('*')) {
    const r = e.getBoundingClientRect();
    if (r.width && r.right > vw + 1 && getComputedStyle(e).position !== 'fixed' && !e.closest('.scroll, .tablewrap, [data-scroll], pre')) over.push(e.tagName.toLowerCase() + '.' + String(e.className).slice(0, 30));
    if (over.length > 5) break;
  }
  return {scrollWidth: de.scrollWidth, clientWidth: de.clientWidth, vw: vw, small: small.slice(0, 8), nsmall: small.length, under44: wide.length, over: over,
          text: (document.getElementById('app') || document.body).innerText.trim().slice(0, 120), status: (document.getElementById('status') || {}).innerText || '',
          navVisible: !!document.querySelector('#tabs a') && document.querySelector('#tabs a').getBoundingClientRect().width > 0};
}"""


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--feed", default=str(ROOT / "tests" / "fixtures" / "feed_v1"))
    ap.add_argument("--caddy", default=os.environ.get("DFL_CADDY") or shutil.which("caddy"))
    a = ap.parse_args(argv)
    from playwright.sync_api import sync_playwright
    if not a.caddy:
        print("FAIL no Caddy binary (DFL_CADDY or --caddy)"); return 1
    out = Path(a.out).resolve(); out.mkdir(parents=True, exist_ok=True)
    d = tempfile.mkdtemp(prefix="viewer-layout-")      # the system temp folder: the renderer refuses roots under a folder named private
    fails = []

    def line(ok, text):
        print(("PASS " if ok else "FAIL ") + text, flush=True)
        if not ok:
            fails.append(text)

    srv = None
    try:
        site, feed = os.path.join(d, "site"), os.path.join(d, "feed")
        shutil.copytree(ROOT / "site", site); shutil.copytree(a.feed, feed)
        cert, key = S.make_cert(d)
        spki = base64.b64encode(hashlib.sha256(subprocess.run("openssl x509 -in '%s' -pubkey -noout | openssl pkey -pubin -outform der" % cert, shell=True, capture_output=True, check=True).stdout).digest()).decode()
        port = free_port()
        block = P.render("localhost:%d" % port, "files", feed, site, cert, key)
        cf = os.path.join(d, "Caddyfile")
        Path(cf).write_text("{\n\tadmin off\n\thttps_port %d\n\thttp_port %d\n\tskip_install_trust\n\tauto_https disable_redirects\n}\n\n%s" % (port, free_port(), block))
        home = os.path.join(d, "h"); os.makedirs(home)
        srv = Server(a.caddy, dict(os.environ, HOME=home, XDG_DATA_HOME=os.path.join(d, "x"), XDG_CONFIG_HOME=os.path.join(d, "c")), cf, port); srv.start()
        base = "https://localhost:%d" % port
        with sync_playwright() as pw:
            br = pw.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True, args=["--no-sandbox", "--ignore-certificate-errors-spki-list=" + spki])
            for name, opts in VIEWPORTS:
                ctx = br.new_context(**opts)
                for route in ROUTES:
                    pg = ctx.new_page(); errs, csp, bad, miss = [], [], [], []
                    pg.on("pageerror", lambda e, errs=errs: errs.append(str(e)[:150]))
                    pg.on("console", lambda m, csp=csp, errs=errs: (csp if "Content Security" in m.text else errs).append(m.text[:150]) if m.type == "error" and "Failed to load resource" not in m.text else None)   # a 404 is judged by the response handler below
                    pg.on("response", lambda r, bad=bad, miss=miss: (bad if r.status >= 500 else miss).append("%d %s" % (r.status, r.url[-60:])) if r.status >= 400 else None)
                    pg.goto(base + "/#/" + route, wait_until="networkidle"); time.sleep(1.2)
                    m = pg.evaluate(JS_METRICS)
                    tag = "%s #/%s" % (name, route)
                    pg.screenshot(path=str(out / ("%s_%s.png" % (name, route or "home"))), full_page=False)
                    line(not errs and not csp and not bad, "%s: no uncaught error, no CSP violation, no 5xx%s" % (tag, "" if not (errs or csp or bad) else " (%s)" % (errs + csp + bad)[:3]))
                    line(m["scrollWidth"] <= m["clientWidth"] + 1, "%s: no horizontal overflow (scroll %d, client %d)%s" % (tag, m["scrollWidth"], m["clientWidth"], "" if not m["over"] else " wide: %s" % m["over"][:3]))
                    line(m["nsmall"] == 0, "%s: every visible control is at least 24x24 px%s" % (tag, "" if not m["nsmall"] else " (%d too small, e.g. %s)" % (m["nsmall"], m["small"][:3])))
                    line(m["navVisible"] and len(m["text"]) > 5, "%s: navigation visible and the page has content (%r)" % (tag, m["text"][:60]))
                    if miss:
                        print("NOTE %s: optional files answered 4xx: %s" % (tag, miss[:3]))
                    if m["under44"]:
                        print("NOTE %s: %d controls under 44 px (not failed)" % (tag, m["under44"]))
                    pg.close()
                ctx.close()
            # two independent visitors (separate contexts: separate storage and cookies) load the home page at once: same published release
            shown = []
            c1, c2 = br.new_context(**VIEWPORTS[0][1]), br.new_context(**VIEWPORTS[1][1])
            p1, p2 = c1.new_page(), c2.new_page()
            p1.goto(base + "/#/", wait_until="networkidle"); p2.goto(base + "/#/", wait_until="networkidle"); time.sleep(1.5)
            for pg in (p1, p2):
                shown.append(pg.evaluate("() => (document.getElementById('foot') || {}).innerText + '|' + (document.getElementById('status') || {}).innerText"))
            line(shown[0] == shown[1] and bool(shown[0].strip("|")), "two independent sessions (desktop and mobile) show the same status and footer: %r" % shown[0][:80])
            c1.close(); c2.close(); br.close()
    finally:
        if srv:
            srv.stop()
        shutil.rmtree(d, True)
    print("RESULT: %s (%d failed)" % ("PASSED" if not fails else "FAILED", len(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

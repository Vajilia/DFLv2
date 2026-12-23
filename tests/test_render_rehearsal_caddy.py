"""tools/render_rehearsal_caddy.py and the private rehearsal template: the rendered block must be closed by construction, and every way of opening it must be refused or caught by the lint.
These are text-level tests. They do NOT prove what Caddy does with the block: tests/test_caddy_integration.py runs a real Caddy and is SKIPPED where none is installed."""
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import render_rehearsal_caddy as R

HASH = "$2a$14$" + "A" * 53
GOOD = "basic_auth {\n\tviewer %s\n}\n" % HASH
FEED, SITE = "/srv/dflv2-rehearsal/feed", "/srv/dflv2-rehearsal/site"


class Render(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.auth = self.put(GOOD)

    def put(self, text, name="auth", mode=0o640):
        p = os.path.join(self.d, name)
        with open(p, "w") as f:
            f.write(text)
        os.chmod(p, mode)
        return p

    def render(self, host="8.8.8.8", mode="acme-ip", **kw):
        kw.setdefault("auth_file", self.auth)
        kw.setdefault("feed_root", FEED)
        kw.setdefault("site_root", SITE)
        return R.render(host, mode, **kw)

    def code(self, text):
        return [ln for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]

    # ---- what a good render looks like
    def test_the_credentials_import_is_the_first_thing_in_the_route_and_no_comment_spills(self):
        for host, mode in (("8.8.8.8", "acme-ip"), ("rehearsal.example-host.org", "acme-name")):
            t = self.render(host, mode)
            c = self.code(t)
            self.assertEqual(c[0], host + " {")
            r = c.index("\troute {")
            self.assertEqual(c[r + 1].strip(), "import " + self.auth)
            self.assertEqual(R.lint(t), [])
            self.assertNotIn("__", "\n".join(c))
            self.assertNotIn(HASH, t)

    def test_each_tls_mode_renders_what_it_says(self):
        self.assertIn("profile shortlived", self.render("8.8.8.8", "acme-ip"))
        self.assertNotIn("profile", "\n".join(self.code(self.render("rehearsal.example-host.org", "acme-name"))))
        t = self.render("localhost:8443", "files", cert="/tmp/t/c.pem", key="/tmp/t/k.pem")
        self.assertIn("\ttls /tmp/t/c.pem /tmp/t/k.pem", t)
        self.assertEqual(R.lint(t), [])

    def test_the_committed_template_has_no_open_variant_and_no_secret(self):
        t = (ROOT / "deploy" / "rehearsal" / "Caddyfile.rehearsal.template").read_text()
        c = "\n".join(ln for ln in t.splitlines() if not ln.strip().startswith("#"))
        for bad in ("{$", "{env.", "reverse_proxy", "browse", "log ", "log_credentials", "http://", "$2a$", "$2y$", "$2b$"):
            self.assertNotIn(bad, c, bad)
        self.assertEqual(c.count("import __AUTH_FILE__"), 1)
        self.assertLess(c.index("import __AUTH_FILE__"), c.index("file_server"))
        self.assertLess(c.index("import __AUTH_FILE__"), c.index("header {"))
        self.assertLess(c.index("import __AUTH_FILE__"), c.index("respond @hidden"))

    # ---- hosts
    def test_unsuitable_hosts_are_refused(self):
        cases = [("8.8.8.8", "acme-name"), ("rehearsal.example-host.org", "acme-ip"), ("10.0.0.5", "acme-ip"), ("127.0.0.1", "acme-ip"), ("203.0.113.9", "acme-ip"), ("169.254.1.1", "acme-ip"),
                 ("Example.org", "acme-name"), ("localhost", "acme-name"), ("a.test", "acme-name"), ("example", "acme-name"), ("1.2.3", "acme-name"), ("*.example.org", "acme-name"),
                 ("a b.example.org", "acme-name"), ("exa{mple.org", "acme-name"), ("https://example.org", "acme-name"), (":443", "acme-name"), ("", "acme-name"), ("[::1]", "acme-ip"),
                 ("example.org", "files"), ("8.8.8.8", "files"), ("localhost.example.org", "files"), ("localhost:99999", "files"), ("8.8.8.8", "nonsense")]
        for host, mode in cases:
            with self.assertRaises(R.Refused, msg=(host, mode)):
                self.render(host, mode, cert="/tmp/t/c.pem", key="/tmp/t/k.pem")

    def test_an_explicit_certificate_needs_both_paths_and_only_a_test_host(self):
        with self.assertRaises(R.Refused):
            self.render("localhost:8443", "files")
        with self.assertRaises(R.Refused):
            self.render("localhost:8443", "files", cert="c.pem", key="/tmp/k.pem")

    # ---- the credentials file
    def test_a_missing_or_malformed_credentials_file_is_refused_and_never_echoed(self):
        secret = "SuperSecretWord"
        cases = {
            "missing": None,
            "empty": "",
            "plain password": "basic_auth {\n\tviewer %s\n}\n" % secret,
            "no block": "viewer %s\n" % HASH,
            "two entries": "basic_auth {\n\tviewer %s\n\tother %s\n}\n" % (HASH, HASH),
            "extra directive": GOOD + "respond 200\n",
            "low cost": "basic_auth {\n\tviewer $2a$04$%s\n}\n" % ("A" * 53),
            "bad user": "basic_auth {\n\tvie wer@x %s\n}\n" % HASH,
            "an open matcher": "basic_auth {\n\t%s\n}\n" % secret,
        }
        for name, text in cases.items():
            p = os.path.join(self.d, "x_" + name.replace(" ", "_"))
            if text is not None:
                self.put(text, os.path.basename(p))
            with self.assertRaises(R.Refused, msg=name) as cm:
                self.render(auth_file=p)
            self.assertNotIn(secret, str(cm.exception))
            self.assertNotIn(HASH, str(cm.exception))

    def test_loose_modes_and_links_are_refused(self):
        for mode in (0o644, 0o666, 0o660, 0o750, 0o647):
            with self.assertRaises(R.Refused, msg=oct(mode)):
                self.render(auth_file=self.put(GOOD, "m%o" % mode, mode))
        link = os.path.join(self.d, "link")
        os.symlink(self.auth, link)
        with self.assertRaises(R.Refused):
            self.render(auth_file=link)
        self.assertEqual(R.check_auth_file(self.auth), [])
        self.assertEqual(R.check_auth_file(self.put(GOOD, "m600", 0o600)), [])

    def test_the_command_line_prints_nothing_from_the_credentials(self):
        import io
        import contextlib
        bad = self.put("basic_auth {\n\tviewer topsecretvalue\n}\n", "bad")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = R.main(["check-auth", bad])
            rc2 = R.main(["render", "--host", "8.8.8.8", "--tls", "acme-ip", "--auth-file", bad, "--feed-root", FEED, "--site-root", SITE])
        self.assertEqual((rc, rc2), (1, 1))
        self.assertNotIn("topsecretvalue", out.getvalue() + err.getvalue())

    # ---- roots
    def test_unsafe_roots_are_refused(self):
        for feed, site in ((FEED, FEED), ("/srv/dflv2-rehearsal", SITE), (FEED, FEED + "/sub"), ("/srv/dflv2-rehearsal/private/feed", SITE), (FEED, "/srv/dflv2-rehearsal/monitor"),
                           ("/srv/x/../etc", SITE), ("feed", SITE), (FEED, "/srv/a b/site"), ("/srv/dflv2-rehearsal/store", SITE)):
            with self.assertRaises(R.Refused, msg=(feed, site)):
                self.render(feed_root=feed, site_root=site)

    # ---- the lint catches each way of opening the block (mutants of a good render)
    def test_the_lint_catches_every_mutant(self):
        good = self.render()
        imp = "\t\timport " + self.auth + "\n"
        self.assertEqual(R.lint(good), [])
        mutants = {
            "auth removed": good.replace(imp, ""),
            "auth after the headers": good.replace(imp, "").replace("\t\theader {", imp + "\t\theader {", 1),
            "a file server before the auth": good.replace("\t\timport", "\t\trespond \"x\" 200\n\t\timport", 1),
            "a glob import": good.replace("import " + self.auth, "import " + os.path.dirname(self.auth) + "/*"),
            "a log": good.replace("\tencode gzip", "\tencode gzip\n\tlog"),
            "a proxy": good.replace("\t\thandle {", "\t\treverse_proxy 127.0.0.1:9\n\t\thandle {", 1),
            "a listing": good.replace("file_server {", "file_server browse {", 1),
            "an environment default": good.replace("import " + self.auth, "import {$AUTH:/dev/null}"),
            "a plain http address": good.replace("8.8.8.8 {", "http://8.8.8.8 {", 1),
            "a bare port": good.replace("8.8.8.8 {", ":80 {", 1),
            "a wildcard": good.replace("8.8.8.8 {", "*.example.org {", 1),
            "two addresses": good.replace("8.8.8.8 {", "8.8.8.8, 1.1.1.1 {", 1),
            "a second site block": good + "\n:80 {\n\trespond 200\n}\n",
            "tls internal": good.replace("\ttls {", "\ttls internal {", 1),
            "an owner route": good.replace("\t\thandle {", "\t\thandle /owner/* {\n\t\t\trespond 200\n\t\t}\n\t\thandle {", 1),
            "log credentials": good.replace("\tencode gzip", "\tencode gzip\n\tlog_credentials"),
            "a left-over placeholder": good.replace("8.8.8.8 {", "__HOST__ {", 1),
            "nothing served": "\n".join(ln for ln in good.splitlines() if "file_server" not in ln),
        }
        for name, text in mutants.items():
            self.assertNotEqual(text, good, name + " did not change the text: the mutant is void")
            self.assertTrue(R.lint(text), "the lint missed: " + name)

    def test_the_output_file_is_never_overwritten(self):
        out = os.path.join(self.d, "out.caddy")
        args = ["render", "--host", "8.8.8.8", "--tls", "acme-ip", "--auth-file", self.auth, "--feed-root", FEED, "--site-root", SITE, "--out", out]
        self.assertEqual(R.main(args), 0)
        self.assertEqual(stat.S_IMODE(os.stat(out).st_mode), 0o644)
        with self.assertRaises(FileExistsError):
            R.main(args)


def make_pair(folder, host="8.8.8.8", days=30, chain=True, san=None):
    """A test CA, a leaf for `host` signed by it, written as fullchain.pem + privkey.pem into `folder`. Test material only: no public CA is involved."""
    os.makedirs(folder, exist_ok=True)
    def sh(*a):
        subprocess.run(a, check=True, capture_output=True, cwd=folder)
    sh("openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-keyout", "ca.key", "-out", "ca.pem", "-days", "30", "-subj", "/CN=test-ca")
    sh("openssl", "req", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-keyout", "privkey.pem", "-out", "leaf.csr", "-subj", "/CN=leaf")
    ident = san or ("IP:" + host if host.replace(".", "").isdigit() else "DNS:" + host)
    Path(folder, "ext").write_text("subjectAltName=%s\n" % ident)
    sh("openssl", "x509", "-req", "-in", "leaf.csr", "-CA", "ca.pem", "-CAkey", "ca.key", "-CAcreateserial", "-out", "leaf.pem", "-days", str(days), "-extfile", "ext")
    Path(folder, "fullchain.pem").write_text(Path(folder, "leaf.pem").read_text() + (Path(folder, "ca.pem").read_text() if chain else ""))
    os.chmod(os.path.join(folder, "privkey.pem"), 0o640)
    os.chmod(os.path.join(folder, "fullchain.pem"), 0o644)


@unittest.skipUnless(shutil.which("openssl"), "no openssl")
class ExternalPair(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.folder = os.path.join(self.d, "8.8.8.8")
        make_pair(self.folder)
        self.auth = os.path.join(self.d, "auth")
        Path(self.auth).write_text(GOOD)
        os.chmod(self.auth, 0o640)

    def test_a_good_pair_passes(self):
        self.assertEqual(R.check_tls_pair("8.8.8.8", self.folder, 84), [])

    def test_each_defect_in_a_pair_is_named(self):
        cases = {
            "a key anyone can read": lambda: os.chmod(os.path.join(self.folder, "privkey.pem"), 0o644),
            "a key the group can write": lambda: os.chmod(os.path.join(self.folder, "privkey.pem"), 0o660),
            "a leaf only (no intermediate)": lambda: make_pair(self.folder, chain=False),
            "a certificate for another address": lambda: make_pair(self.folder, host="1.1.1.1"),
            "a short-lived certificate": lambda: make_pair(self.folder, days=2),
            "a missing key": lambda: os.remove(os.path.join(self.folder, "privkey.pem")),
            "a key from another pair": lambda: shutil.copy(os.path.join(self.d, "other", "privkey.pem"), os.path.join(self.folder, "privkey.pem")),
        }
        make_pair(os.path.join(self.d, "other"))
        for name, mutate in cases.items():
            make_pair(self.folder)
            mutate()
            self.assertTrue(R.check_tls_pair("8.8.8.8", self.folder, 84), "not caught: " + name)

    def test_a_key_link_is_refused(self):
        key = os.path.join(self.folder, "privkey.pem")
        os.rename(key, key + ".real")
        os.symlink(key + ".real", key)
        self.assertTrue(R.check_tls_pair("8.8.8.8", self.folder, 84))

    def test_external_mode_loads_exactly_the_pair_in_the_certificate_folder(self):
        text = R.render("8.8.8.8", "external", self.auth, FEED, SITE, tls_dir=self.d)
        self.assertIn("\ttls %s/8.8.8.8/fullchain.pem %s/8.8.8.8/privkey.pem" % (self.d, self.d), text)
        self.assertEqual(R.lint(text), [])
        with self.assertRaises(R.Refused):
            R.render("10.1.1.1", "external", self.auth, FEED, SITE, tls_dir=self.d)
        t = R.render("rehearsal.example-host.org", "external", self.auth, FEED, SITE, tls_dir=self.d)
        self.assertIn("rehearsal.example-host.org/fullchain.pem", t)


class Acme80(unittest.TestCase):
    def render(self, host="8.8.8.8", webroot="/var/lib/dfl-acme/webroot", **kw):
        return R.render_acme80(host, webroot, **kw)

    def test_it_serves_only_the_challenge_and_redirects_the_rest_to_the_fixed_host(self):
        t = self.render()
        code = [ln.strip() for ln in t.splitlines() if ln.strip() and not ln.strip().startswith("#")]
        self.assertEqual(code[0], "http://8.8.8.8 {")
        self.assertIn("root * /var/lib/dfl-acme/webroot", code)
        self.assertIn("redir https://8.8.8.8{uri} 308", code)
        self.assertEqual(R.lint_acme80(t), [])
        self.assertEqual(sum(1 for c in code if c == "file_server"), 1)
        self.assertEqual(code[-3:], ["http:// {", "respond 421", "}"])                  # every other plain-HTTP host: a bare 421

    def test_unsuitable_hosts_and_folders_are_refused(self):
        for host in ("10.0.0.1", "", "*.example.org", "https://8.8.8.8", "8.8.8.8:80"):
            with self.assertRaises(R.Refused, msg=host):
                self.render(host)
        for root in ("/srv/dflv2-rehearsal/feed", "/srv/dflv2-rehearsal/site", "/srv/x/private/acme", "relative", "/var/lib/../etc", "/var/lib/a b"):
            with self.assertRaises(R.Refused, msg=root):
                self.render(webroot=root)
        with self.assertRaises(R.Refused):
            self.render(http_port=80)                                                   # ports may be named for a test host only

    def test_a_test_host_may_name_its_ports(self):
        t = self.render("localhost", "/tmp/acme-web", http_port=18080, https_port=18443)
        self.assertIn("http://localhost:18080 {", t)
        self.assertIn("redir https://localhost:18443{uri} 308", t)
        self.assertIn("http://:18080 {", t)                                             # the catch-all names the same test port

    def test_the_lint_catches_each_mutant(self):
        good = self.render()
        mutants = {
            "a listing": good.replace("file_server", "file_server browse"),
            "a log": good.replace("\thandle {", "\tlog\n\thandle {", 1),
            "a second handler": good.replace("\thandle {", "\thandle /feed/* {\n\t\trespond 200\n\t}\n\thandle {", 1),
            "an https address": good.replace("http://8.8.8.8 {", "8.8.8.8 {", 1),
            "a host-header redirect": good.replace("https://8.8.8.8{uri}", "https://{host}{uri}"),
            "a proxy": good.replace("\t\tfile_server", "\t\treverse_proxy 127.0.0.1:9\n\t\tfile_server", 1),
            "an import": good.replace("\thandle {", "\timport /etc/caddy/x\n\thandle {", 1),
            "a left-over placeholder": good.replace("8.8.8.8 {", "__SITE__ {", 1),
            "no redirect": "\n".join(ln for ln in good.splitlines() if "redir" not in ln),
            "no catch-all": good[:good.index("http:// {")],
            "a catch-all that redirects": good.replace("\trespond 421", "\tredir https://8.8.8.8{uri} 308"),
            "a catch-all with another status": good.replace("\trespond 421", "\trespond 200"),
            "a catch-all with a Location header": good.replace("\trespond 421", "\theader Location https://{host}\n\trespond 421"),
            "a catch-all that echoes the host": good.replace("\trespond 421", "\trespond \"{host}\" 421"),
            "a catch-all with a host name": good.replace("http:// {", "http://evil.example {"),
            "a third block": good + "\nhttp://:81 {\n\trespond 421\n}\n",
            "text outside a block": good + "\nrespond 421\n",
        }
        for name, text in mutants.items():
            self.assertNotEqual(text, good, name)
            self.assertTrue(R.lint_acme80(text), "missed: " + name)


class Toplevel(unittest.TestCase):
    def test_the_rehearsal_top_level_file_is_one_global_switch_and_one_import(self):
        t = R.render_toplevel()
        self.assertEqual(R._code(t), ["{", "\tauto_https disable_redirects", "}", "import /etc/caddy/conf.d/*.caddy"])
        self.assertEqual(R.lint_toplevel(t), [])
        self.assertIn(R.GLOBAL_REDIRECTS_OFF, t)
        self.assertEqual(t.count("auto_https"), 1)                                         # the single global options block, the option once

    def test_the_lint_catches_each_mutant(self):
        good = R.render_toplevel()
        mutants = {
            "no switch": good.replace("\tauto_https disable_redirects\n", ""),
            "another global option": good.replace("\tauto_https disable_redirects\n", "\tauto_https disable_redirects\n\tadmin off\n"),
            "the switch twice": good.replace("{\n", "{\n\tauto_https disable_redirects\n", 1),
            "auto_https off": good.replace("disable_redirects", "off"),
            "a site block": good + "\nexample.org {\n\trespond 200\n}\n",
            "a glob over everything": good.replace("conf.d/*.caddy", "*"),
            "no import": good.replace("import /etc/caddy/conf.d/*.caddy\n", ""),
            "a relative import": good.replace("import /etc/caddy/conf.d/", "import conf.d/"),
        }
        for name, text in mutants.items():
            self.assertNotEqual(text, good, name)
            self.assertTrue(R.lint_toplevel(text), "missed: " + name)

    def test_only_a_file_that_cannot_hold_a_website_may_be_replaced(self):
        packaged = ("# The Caddyfile is an easy way to configure your Caddy web server.\n:80 {\n\t# Set this path to your site's directory.\n\troot * /usr/share/caddy\n\t# Enable the static file server.\n"
                    "\tfile_server\n}\n# Refer to the Caddy docs for more information:\nimport Caddyfile.d/*.caddyfile\n")
        for name, text in (("empty", ""), ("only comments", "# nothing\n"), ("already ours", R.render_toplevel()), ("import only", "import /etc/caddy/conf.d/*.caddy\n"), ("the packaged default", packaged)):
            self.assertTrue(R.toplevel_may_replace(text), name)
        for name, text in (("a real site", "example.org {\n\treverse_proxy 127.0.0.1:3000\n}\n"),
                           ("a site next to an import", "import /etc/caddy/conf.d/*.caddy\nexample.org {\n\trespond 200\n}\n"),
                           ("the packaged page plus a proxy", packaged.replace("file_server", "file_server\n\treverse_proxy 127.0.0.1:1")),
                           ("a global block of someone else", "{\n\temail me@example.org\n}\nimport /etc/caddy/conf.d/*.caddy\n")):
            self.assertFalse(R.toplevel_may_replace(text), name)

    def test_an_unsafe_folder_is_refused(self):
        for folder in ("relative", "/etc/caddy/../x", "/etc/caddy/a b"):
            with self.assertRaises(R.Refused, msg=folder):
                R.render_toplevel(folder)


if __name__ == "__main__":
    unittest.main()

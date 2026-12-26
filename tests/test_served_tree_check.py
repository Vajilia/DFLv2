"""tools/served_tree_check.py: the allow-list of what the public server may serve (offline; real Caddy for the one test that shows WHY it is needed).

ChatGPT 2026-12-26 (104302Z): staging must reject unexpected files even under ordinary public filenames. The Caddy rules hide private NAMES; a file called notes.json or
assets/extra.js is, to Caddy, an ordinary public file. These tests prove (1) the real site and the frozen feed pass, (2) every kind of extra / missing / changed / unsafe file fails
with its own message, (3) the real hardened Caddy block really does serve such a file (so the check is not redundant), and (4) the shipped installers call the check."""
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for sub in ("tools", "tests", "src"):
    sys.path.insert(0, str(ROOT / sub))
import served_tree_check as T
import render_public_caddy as P
import rehearsal_tls_standin as S
from test_public_caddy import CADDY, OPENSSL, Server, free_port


def run(*args):
    r = subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "served_tree_check.py"), *args], capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


class SiteTree(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="dfl-served-")
        self.site = os.path.join(self.d, "current")
        shutil.copytree(ROOT / "site", self.site)

    def tearDown(self):
        shutil.rmtree(self.d, True)

    def site_run(self):
        return run("site", "--site-root", self.site, "--reference", str(ROOT / "site"))

    def test_the_real_site_passes_against_itself(self):
        rc, out = self.site_run()
        self.assertEqual(rc, 0, out)
        self.assertIn("RESULT: PASSED", out)

    def test_an_extra_file_with_an_ordinary_public_name_fails(self):
        for rel in ("notes.json", "readme.txt", "assets/extra.js", "assets/map/old.png", "about.html", "robots.txt"):
            with self.subTest(extra=rel):
                p = Path(self.site, rel); p.parent.mkdir(parents=True, exist_ok=True); p.write_text("hello")
                rc, out = self.site_run()
                self.assertEqual(rc, 1, out)
                self.assertIn("no file the reviewed site does not have", [l for l in out.splitlines() if l.startswith("FAIL")][0] if any(l.startswith("FAIL") for l in out.splitlines()) else out)
                self.assertIn(rel.split("/")[-1], out)
                p.unlink()

    def test_a_changed_or_missing_reviewed_file_fails(self):
        p = Path(self.site, "assets", "app.js"); kept = p.read_bytes()
        p.write_bytes(kept + b"\n// one byte more")
        rc, out = self.site_run()
        self.assertEqual(rc, 1); self.assertIn("DIFFERENT: ['assets/app.js']", out)
        p.write_bytes(kept)
        p.unlink()
        rc, out = self.site_run()
        self.assertEqual(rc, 1); self.assertIn("no reviewed file missing", out); self.assertIn("assets/app.js", out)

    def test_a_symlink_a_hard_link_and_an_extra_directory_fail(self):
        os.symlink("/etc/hostname", os.path.join(self.site, "link.txt"))
        rc, out = self.site_run()
        self.assertEqual(rc, 1); self.assertIn("symlink", out)
        os.unlink(os.path.join(self.site, "link.txt"))
        os.link(os.path.join(self.site, "index.html"), os.path.join(self.d, "second-name"))
        rc, out = self.site_run()
        self.assertEqual(rc, 1); self.assertIn("hard link", out)
        os.unlink(os.path.join(self.d, "second-name"))
        os.makedirs(os.path.join(self.site, "assets", "newdir"))
        rc, out = self.site_run()
        self.assertEqual(rc, 1); self.assertIn("no directory the reviewed site does not have", out)

    def test_credential_looking_text_in_a_reviewed_file_still_fails_the_scan(self):
        """Both folders get the scan: modify a COPY of the reference too, so only the scan can fail."""
        ref = os.path.join(self.d, "ref"); shutil.copytree(ROOT / "site", ref)
        for root in (ref, self.site):
            with open(os.path.join(root, "assets", "site.css"), "a") as f:
                f.write("\n/* api_key = 'abcd1234efgh5678' */\n")
        rc, out = run("site", "--site-root", self.site, "--reference", ref)
        self.assertEqual(rc, 1, out); self.assertIn("credential-looking text", out)

    def test_a_missing_folder_is_a_failure_not_a_skip(self):
        rc, out = run("site", "--site-root", os.path.join(self.d, "nope"), "--reference", str(ROOT / "site"))
        self.assertEqual(rc, 1); self.assertIn("FAIL", out)


class FeedTree(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="dfl-served-feed-")
        self.feed = os.path.join(self.d, "feed")
        shutil.copytree(ROOT / "tests" / "fixtures" / "feed_v1", self.feed)
        self.rel = json.loads(Path(self.feed, "latest.json").read_text())["release"]
        self.rdir = Path(self.feed, "releases", self.rel)

    def tearDown(self):
        shutil.rmtree(self.d, True)

    def feed_run(self):
        return run("feed", "--feed-root", self.feed)

    def fails(self, needle):
        rc, out = self.feed_run()
        self.assertEqual(rc, 1, out)
        self.assertIn(needle, "\n".join(l for l in out.splitlines() if l.startswith("FAIL")), out)

    def test_the_frozen_feed_fixture_passes_and_the_publishers_own_dotfiles_are_tolerated(self):
        rc, out = self.feed_run(); self.assertEqual(rc, 0, out)
        for n in T.PUBLISHER_DOTFILES:
            Path(self.feed, n).write_text("{}")
        rc, out = self.feed_run(); self.assertEqual(rc, 0, out)

    def test_extra_files_under_ordinary_public_names_fail(self):
        for rel in ("notes.json", "readme.txt", "index.html", "releases/notes.json", "releases/" + self.rel + "/readme.txt", "releases/" + self.rel + "/extra.json", "releases/" + self.rel + "/rosters/NOTES.json"):
            with self.subTest(extra=rel):
                p = Path(self.feed, rel); p.parent.mkdir(parents=True, exist_ok=True); p.write_text("{}")
                rc, out = self.feed_run()
                self.assertEqual(rc, 1, out)
                p.unlink()

    def test_an_unlisted_missing_or_changed_release_file_fails(self):
        extra = self.rdir / "readme.txt"; extra.write_text("x")
        self.fails("no file its manifest does not list"); extra.unlink()
        t = self.rdir / "teams.json"; kept = t.read_bytes()
        t.write_bytes(kept.replace(b"{", b"{ ", 1))
        self.fails("size and SHA-256"); t.write_bytes(kept)
        t.unlink()
        self.fails("no listed file missing")

    def test_a_pointer_that_names_nothing_or_a_bad_release_name_fails(self):
        shutil.copytree(self.rdir, Path(self.feed, "releases", "backup-copy"))
        self.fails("named e<events>-<10 hex>"); shutil.rmtree(Path(self.feed, "releases", "backup-copy"))
        os.rename(self.rdir, Path(self.feed, "releases", "e00001-0123456789"))
        self.fails("the release latest.json names")

    def test_a_manifest_that_is_not_the_one_the_pointer_commits_to_fails(self):
        m = self.rdir / "manifest.json"; d = json.loads(m.read_text()); d["league"] = dict(d.get("league") or {}, label="changed")
        m.write_text(json.dumps(d, indent=1))
        self.fails("manifest is the one latest.json commits to")

    def test_temporary_leftovers_dotfiles_and_unsafe_files_fail(self):
        for rel in (".tmp-e00048-abcdef0123/x.json", ".env", "releases/.hidden", "releases/" + self.rel + "/.DS_Store"):
            with self.subTest(left=rel):
                p = Path(self.feed, rel); p.parent.mkdir(parents=True, exist_ok=True); p.write_text("x")
                rc, out = self.feed_run(); self.assertEqual(rc, 1, out)
                p.unlink()
                shutil.rmtree(Path(self.feed, ".tmp-e00048-abcdef0123"), True)
        os.symlink("/etc/hostname", os.path.join(self.feed, "link.json"))
        self.fails("symlink"); os.unlink(os.path.join(self.feed, "link.json"))
        os.link(self.rdir / "teams.json", os.path.join(self.d, "other"))
        self.fails("hard link")

    def test_broadcast_folders_fail_closed_and_name_the_other_check(self):
        for top in ("broadcast", "playback", "stats", "status.json", "plan.json", "private"):
            with self.subTest(top=top):
                p = Path(self.feed, top)
                if top.endswith(".json"):
                    p.write_text("{}")
                else:
                    (p / "x").mkdir(parents=True); (p / "x" / "a.json").write_text("{}")
                self.fails("rehearsal_check.py full")
                shutil.rmtree(p) if p.is_dir() else p.unlink()

    def test_credential_looking_text_in_a_served_feed_file_fails(self):
        """The scan runs on content even when the manifest's size and hash were made to match (a rebuilt manifest and pointer)."""
        t = self.rdir / "notices.json"
        body = t.read_bytes() + b'  "x": "-----BEGIN PRIVATE KEY-----"'
        rc = T.Report()
        t.write_bytes(body)
        T.scan_secrets(self.feed, ["releases/%s/notices.json" % self.rel], rc, "feed root")
        self.assertEqual(rc.failed, 1, rc.lines)

    def test_a_missing_folder_is_a_failure_not_a_skip(self):
        rc, out = run("feed", "--feed-root", os.path.join(self.d, "nope"))
        self.assertEqual(rc, 1); self.assertIn("FAIL feed root is a directory", out)


@unittest.skipUnless(CADDY and OPENSSL, "SKIPPED: no Caddy binary (DFL_CADDY or PATH) or no openssl: a skip is NOT a pass")
class WhyTheCheckIsNeeded(unittest.TestCase):
    """The real hardened Caddy block serves a file with an ordinary public name. Only the allow-list check can notice that the file was never reviewed."""
    def test_caddy_serves_the_extras_and_the_check_rejects_them(self):
        d = tempfile.mkdtemp(prefix="dfl-served-caddy-")
        try:
            site, feed = os.path.join(d, "site"), os.path.join(d, "feed")
            shutil.copytree(ROOT / "site", site)
            shutil.copytree(ROOT / "tests" / "fixtures" / "feed_v1", feed)
            Path(site, "notes.json").write_text('{"internal": "draft"}')
            Path(feed, "releases", json.loads(Path(feed, "latest.json").read_text())["release"], "readme.txt").write_text("not in the manifest")
            cert, key = S.make_cert(d)
            port = free_port()
            block = P.render("localhost:%d" % port, "files", feed, site, cert, key)
            cf = os.path.join(d, "Caddyfile")
            Path(cf).write_text("{\n\tadmin off\n\thttps_port %d\n\thttp_port %d\n\tskip_install_trust\n\tauto_https disable_redirects\n}\n\n%s" % (port, free_port(), block))
            home = os.path.join(d, "h"); os.makedirs(home)
            env = dict(os.environ, HOME=home, XDG_DATA_HOME=os.path.join(d, "x"), XDG_CONFIG_HOME=os.path.join(d, "c"))
            srv = Server(CADDY, env, cf, port); srv.start()
            try:
                ctx = ssl.create_default_context(cafile=cert)
                def code(path):
                    try:
                        with urllib.request.urlopen("https://localhost:%d%s" % (port, path), timeout=10, context=ctx) as r:
                            return r.status
                    except urllib.error.HTTPError as e:
                        return e.code
                rel = json.loads(Path(feed, "latest.json").read_text())["release"]
                self.assertEqual(code("/notes.json"), 200, "the hardened block does not serve an ordinary-named extra: the check may not be needed")
                self.assertEqual(code("/feed/releases/%s/readme.txt" % rel), 200)
            finally:
                srv.stop()
            rc1, out1 = run("site", "--site-root", site, "--reference", str(ROOT / "site"))
            rc2, out2 = run("feed", "--feed-root", feed)
            self.assertEqual((rc1, rc2), (1, 1), out1 + out2)
            print("[served tree] Caddy served notes.json and readme.txt with 200; the allow-list check rejected both", file=sys.stderr)
        finally:
            shutil.rmtree(d, True)


class InstallSiteSameSecond(unittest.TestCase):
    def test_two_installs_in_the_same_second_each_get_their_own_release_and_the_live_site_is_exact(self):
        """Regression (found by this check, 2026-12-26): `mv X.partial X` onto an existing release moved the copy INSIDE it and the live site held a nested directory."""
        d = tempfile.mkdtemp(prefix="dfl-installsite-")
        try:
            os.makedirs(os.path.join(d, "bin")); os.makedirs(os.path.join(d, "base"))
            with open(os.path.join(d, "bin", "date"), "w") as f:
                f.write("#!/bin/sh\necho 20261226T110122Z\n")
            os.chmod(os.path.join(d, "bin", "date"), 0o755)
            env = dict(os.environ, PATH=os.path.join(d, "bin") + os.pathsep + os.environ["PATH"], BASE=os.path.join(d, "base"))
            ids = []
            for _ in range(3):
                r = subprocess.run(["sh", str(ROOT / "deploy" / "website" / "install_site.sh"), str(ROOT / "site")], capture_output=True, text=True, env=env)
                self.assertEqual(r.returncode, 0, r.stderr)
                ids.append(r.stdout.strip())
            self.assertEqual(len(set(ids)), 3, ids)
            rel = sorted(os.listdir(os.path.join(d, "base", "site", "releases")))
            self.assertEqual(rel, sorted(ids)); self.assertFalse([n for n in rel if n.endswith(".partial")])
            rc, out = run("site", "--site-root", os.path.join(d, "base", "site", "current"), "--reference", str(ROOT / "site"))
            self.assertEqual(rc, 0, out)
        finally:
            shutil.rmtree(d, True)


class InstallersCallTheCheck(unittest.TestCase):
    def test_install_staging_and_cutover_run_both_modes_before_touching_caddy(self):
        for name, anchor in (("install_staging.sh", "# ---- 7. Caddy"), ("cutover_production.sh", "# ---- 3. Caddy")):
            text = (ROOT / "deploy" / "website" / name).read_text()
            self.assertIn("served_tree_check.py", text, name)
            self.assertIn("site --site-root", text, name); self.assertIn("feed --feed-root", text, name)
            self.assertLess(text.index("served_tree_check.py"), text.index(anchor), name + ": the check must run before Caddy is changed")


if __name__ == "__main__":
    unittest.main()

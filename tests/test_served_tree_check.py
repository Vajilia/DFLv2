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


class PopulatedBroadcastTree(unittest.TestCase):
    """ChatGPT 110922Z: a valid POPULATED broadcast tree is accepted and an unexpected ordinary file is rejected. The tree is made by the real broadcast daemon (tests/test_season.Rig,
    virtual time); the plan is the oracle's. The synthetic rig writes minimal release manifests, so they are rewritten to the real shape (format, files, pointer with the manifest's
    SHA-256) before the daemon publishes them: that is test-fixture realism, not a relaxation of the check."""
    def make(self, at):
        from dflsite import broadcast as B
        from test_season import Rig, run, T0
        import hashlib
        B.FSYNC = False
        self.addCleanup(setattr, B, "FSYNC", True)
        d = tempfile.mkdtemp(prefix="dfl-popbc-"); self.addCleanup(shutil.rmtree, d, True)
        rig = Rig(d)
        for n in (1, 2, 3):
            rel = "e%05d-%010d" % (n, n)
            mp = os.path.join(rig.store, "feed", "releases", rel, "manifest.json")
            B.put(mp, {"format": "dfl-public-feed", "format_version": 1, "release": rel, "files": {}})
            raw = open(mp, "rb").read()
            B.put(os.path.join(rig.store, "feed", "pointers", "e%05d.json" % n), {"format": "dfl-public-feed", "format_version": 1, "release": rel, "manifest_sha256": hashlib.sha256(raw).hexdigest()})
        bc = rig.daemon(); bc.clock.start(T0, 0.0, B.LEASE_S, ready_until=0.0)
        run(bc, T0, T0 + at)
        from dflsite import season as S
        open(os.path.join(rig.store, S.PAUSE), 'w').close()      # the operator's PAUSE switch: the daemon's next tick pauses the clock and rewrites status.json as paused at once
        bc.tick(T0 + at)
        return rig

    def check(self, rig, *extra):
        return run("feed", "--feed-root", rig.public, "--store", rig.store, *extra)

    def test_a_valid_populated_tree_passes_at_several_positions(self):
        for at in (150, 700, 1300, 2100):
            with self.subTest(at=at):
                rig = self.make(at)
                rc, out = self.check(rig)
                self.assertEqual(rc, 0, out)
                self.assertRegex(out, r"\d+ files listed")

    def test_without_the_store_the_same_populated_tree_is_refused_closed(self):
        rig = self.make(700)
        rc, out = run("feed", "--feed-root", rig.public)
        self.assertEqual(rc, 1); self.assertIn("without --store this tool refuses them", out)

    def test_unexpected_ordinary_files_unknown_early_and_temporary_files_fail(self):
        from dflsite import broadcast as B
        import broadcast_season_check as SC
        rig = self.make(700)
        oracle = SC.FollowingOracle(rig.store)
        now_ok, _ = oracle.expected(700 + 6.0)
        future = sorted(f for f in oracle.expected(10 ** 9)[0] if f not in now_ok and f.startswith("broadcast/replays/"))
        self.assertTrue(future, "the plan has no later replay at this position: the fixture changed")
        cases = {"notes.json": "the plan does not have", "readme.txt": "the plan does not have", "broadcast/notes.json": "the plan does not have",
                 "playback/games/extra.json": "the plan does not have", "broadcast/replays/readme.txt": "the plan does not have", "releases/e00001-0000000001/readme.txt": "does not list",
                 future[0]: "released before its time", "broadcast/.tmp-123-clock.json": "temporary"}
        for rel, why in cases.items():
            with self.subTest(extra=rel):
                p = Path(rig.public, rel); p.parent.mkdir(parents=True, exist_ok=True); p.write_text("{}")
                rc, out = self.check(rig)
                self.assertEqual(rc, 1, out); self.assertIn(why, "\n".join(l for l in out.splitlines() if l.startswith("FAIL")), out)
                p.unlink()
        rc, out = self.check(rig); self.assertEqual(rc, 0, "the control: with the extras removed the tree passes again\n" + out)

    def layers(self, out):
        """The four broadcast layers' verdicts, by number."""
        import re
        return {m.group(2): m.group(1) for m in re.finditer(r"^(PASS|FAIL) broadcast tree \((\d), ", out, re.M)}

    def test_the_eligibility_layer_alone_accepts_a_file_once_the_position_has_reached_it(self):
        """The layers are independent: at a much later stated position the early file is eligible (layer 2 passes), but the tree is far behind the clock, so layer 3 (required files) fails."""
        import broadcast_season_check as SC
        rig = self.make(700)
        oracle = SC.FollowingOracle(rig.store)
        now_ok, _ = oracle.expected(700)
        future = sorted(f for f in oracle.expected(10 ** 9)[0] if f not in now_ok and f.startswith("broadcast/replays/"))[0]
        Path(rig.public, future).write_text("{}")
        rc, out = self.check(rig); L = self.layers(out)
        self.assertEqual(rc, 1); self.assertEqual(L["2"], "FAIL", out)
        rc, out = self.check(rig, "--position", "1000000"); L = self.layers(out)
        self.assertEqual(L["2"], "PASS", out); self.assertEqual(L["3"], "FAIL", out)
        self.assertEqual(rc, 1)

    def test_a_future_file_inside_the_monitors_margin_fails_by_default_and_passes_with_that_margin(self):
        """ChatGPT 113432Z: the installer is STRICT (tolerance 0, a stopped or paused daemon); the monitor's 6 s margin is for a live tick and must be asked for. The file is the daemon's
        own genuine file for a position 4 s later, so only its eligibility is in question: with a frozen clock it fails strictly and passes with --tolerance 6."""
        import broadcast_season_check as SC
        import filecmp
        probe = self.make(700)
        oracle = SC.FollowingOracle(probe.store)
        prev, x = set(oracle.expected(700)[0]), None
        for t in range(702, 1100, 2):                      # the first moment after 700 s at which the plan releases a file
            if set(oracle.expected(t)[0]) - prev:
                x = t; break
        self.assertIsNotNone(x, "the fixture releases a file after 700 s")
        pos = x - 2
        a, b = self.make(pos), self.make(x + 1)           # a: the files released at x are still in the future; b: the daemon's own tree with them placed
        oracle = SC.FollowingOracle(a.store)
        within = sorted(f for f in oracle.expected(pos + 6.0)[0] if f not in oracle.expected(pos)[0] and os.path.exists(os.path.join(b.public, f)))
        self.assertTrue(within, "files the daemon places inside the margin")
        for f in within:
            os.makedirs(os.path.dirname(os.path.join(a.public, f)), exist_ok=True)
            shutil.copyfile(os.path.join(b.public, f), os.path.join(a.public, f))
        x = pos + 2
        rc, out = self.check(a); L = self.layers(out)
        self.assertEqual(rc, 1, out); self.assertEqual(L["2"], "FAIL", out); self.assertIn("with tolerance 0.0 s", out)
        rc, out = self.check(a, "--tolerance", "6")
        self.assertEqual(rc, 0, out)
        # and a file the margin does not reach still fails with the margin
        far = sorted(y for y in oracle.expected(10 ** 9)[0] if y not in oracle.expected(pos + 6.5)[0] and y.startswith("broadcast/replays/"))[0]
        Path(a.public, far).write_text("{}")
        self.assertEqual(self.check(a, "--tolerance", "6")[0], 1)

    def digest(self, root):
        import hashlib
        h = hashlib.sha256()
        for d, dirs, names in sorted(os.walk(root)):
            dirs.sort()
            for n in sorted(names):
                p = os.path.join(d, n); h.update(os.path.relpath(p, root).encode())
                h.update(open(p, "rb").read()); h.update(repr(os.stat(p).st_mtime_ns).encode())
        return h.hexdigest()

    def test_altered_content_under_an_allowed_name_fails_in_the_content_layer_only(self):
        rig = self.make(700)
        seg = sorted(Path(rig.public, "broadcast", "live").rglob("s0000.json"))[0]
        doc = json.loads(seg.read_text()); doc["plays"][0]["text"] = "SOMETHING ELSE"; seg.write_text(json.dumps(doc))
        rc, out = self.check(rig); L = self.layers(out)
        self.assertEqual(rc, 1, out)
        self.assertEqual((L["1"], L["2"], L["3"], L["4"]), ("PASS", "PASS", "PASS", "FAIL"), out)
        self.assertIn("DIFFERENT", out)

    def test_a_missing_required_file_fails_in_the_required_layer_only(self):
        rig = self.make(700)
        seg = sorted(Path(rig.public, "broadcast", "live").rglob("s0000.json"))[0]
        seg.unlink()
        rc, out = self.check(rig); L = self.layers(out)
        self.assertEqual(rc, 1, out)
        self.assertEqual((L["1"], L["2"], L["3"], L["4"]), ("PASS", "PASS", "FAIL", "PASS"), out)

    def test_the_checks_never_change_the_store_or_the_public_tree(self):
        rig = self.make(700)
        before = (self.digest(rig.store), self.digest(rig.public))
        for extra in ((), ("--tolerance", "6"), ("--position", "300")):
            self.check(rig, *extra)
        self.assertEqual(before, (self.digest(rig.store), self.digest(rig.public)))

    def status_check(self, rig, mutate):
        sp = os.path.join(rig.public, "status.json")
        d = json.load(open(sp)); mutate(d); open(sp, "w").write(json.dumps(d))
        return self.check(rig)

    def test_status_json_is_validated_never_name_only(self):
        """ChatGPT 114938Z: layer 6 alone fails for each defect of status.json; the unaltered file passes."""
        import broadcast_season_check as SC
        cases = {"another release": lambda d: d.update(release="e00003-0000000003"),
                 "wrong event count": lambda d: d.update(league_events=3, published_events=3),
                 "an extra key": lambda d: d.update(debug="x"),
                 "a missing key": lambda d: d.pop("source"),
                 "another source": lambda d: d.update(source="exporter"),
                 "a path as text": lambda d: d["export"].update(last_success_at="/home/x/league.db"),
                 "an error reported": lambda d: d["export"].update(ok=False, error="OSError"),
                 "a bad time": lambda d: d.update(checked_at="yesterday"),
                 "running while the clock is paused": lambda d: d["runner"].update(state="running"),
                 "an unknown state word": lambda d: d["runner"].update(state="exploding"),
                 "limit reached": lambda d: d["runner"].update(limit_reached=True)}
        for name, f in cases.items():
            with self.subTest(name):
                rig = self.make(700)
                rc, out = self.status_check(rig, f); L = self.layers(out)
                self.assertEqual(rc, 1, out)
                self.assertEqual((L["1"], L["2"], L["3"], L["4"], L["5"], L["6"]), ("PASS", "PASS", "PASS", "PASS", "PASS", "FAIL"), out)
        rig = self.make(700)
        os.remove(os.path.join(rig.public, "status.json"))
        rc, out = self.check(rig); L = self.layers(out)
        self.assertEqual((rc, L["6"]), (1, "FAIL"), out)

    def test_a_file_the_reference_makes_but_the_tree_lacks_fails_the_completeness_layer(self):
        rig = self.make(700)
        os.remove(os.path.join(rig.public, "broadcast", "replays", "index.json"))
        rc, out = self.check(rig); L = self.layers(out)
        self.assertEqual((rc, L["5"]), (1, "FAIL"), out)

    def test_a_file_the_reference_cannot_verify_fails_for_a_single_season_launch_and_needs_an_explicit_flag(self):
        """Prior seasons' files cannot be rebuilt from this store. Simulated by making the reference omit one served file; layer 7 refuses it unless --allow-unverified-prior-seasons."""
        import io, contextlib
        import served_tree_check as V
        rig = self.make(700)
        victim = "broadcast/live/S901-reg-w01-g01/head.json"
        real = V.reference_tree

        def forgetful(store, pos):
            d, names, ptr = real(store, pos)
            os.remove(os.path.join(d, victim))
            return d, names - {victim}, ptr
        V.reference_tree = forgetful
        self.addCleanup(setattr, V, "reference_tree", real)

        def run_main(*extra):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = V.main(["feed", "--feed-root", rig.public, "--store", rig.store, *extra])
            return rc, buf.getvalue()
        rc, out = run_main(); L = self.layers(out)
        self.assertEqual(rc, 1, out); self.assertEqual(L["7"], "FAIL", out)
        rc, out = run_main("--allow-unverified-prior-seasons"); L = self.layers(out)
        self.assertEqual(L["7"], "PASS", out)

    def test_a_checker_that_cannot_load_the_plan_tools_fails_with_a_line_not_a_pass(self):
        rig = self.make(700)
        d = tempfile.mkdtemp(prefix="dfl-lonely-"); self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(os.path.join(d, "tools")); shutil.copy(ROOT / "tools" / "served_tree_check.py", os.path.join(d, "tools"))
        r = subprocess.run([sys.executable, "-I", os.path.join(d, "tools", "served_tree_check.py"), "feed", "--feed-root", rig.public, "--store", rig.store], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("FAIL the plan tools", r.stdout); self.assertNotIn("Traceback", r.stderr)

    def test_credential_looking_text_in_a_broadcast_file_fails(self):
        rig = self.make(700)
        f = next(Path(rig.public, "broadcast").rglob("*.json"))
        f.write_text(f.read_text() + '\n"password": "hunter2hunter2"')
        rc, out = self.check(rig); self.assertEqual(rc, 1, out); self.assertIn("credential-looking text", out)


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

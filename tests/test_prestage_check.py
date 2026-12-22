import contextlib
import copy
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
import prestage_check as PC  # noqa: E402
from dflsite import journal as J  # noqa: E402
from dflsite import season as S  # noqa: E402
from dflsite import stories as ST  # noqa: E402

G1, G2 = "S001/reg:w01:g01", "S001/reg:w01:g02"
STEP_G1, STEP_G2 = J.step_id(1, 1, "4sunA"), J.step_id(1, 1, "5sunE")
STORY_STEP = J.step_id(1, 1, "7post")
HORIZON = J.step_id(1, 1, "7post")
YEAR_STEP = J.step_id(1, J.YEAR_CLOSE_WEEK, "7post")


def load(path):
    with open(path) as f:
        return json.load(f)


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb" if isinstance(data, bytes) else "w") as f:
        f.write(data)


def story_doc(sid, season=1, week=1):
    return ST.public_item({"id": sid, "outlet": "Wire", "kind": "recap", "season": season, "week": week, "headline": "h " + sid, "text": "t " + sid})


def tx_release(store, event, horizon, counts):
    files = {"transactions/index.json": json.dumps({"format": "x", "horizon": horizon, "counts": counts}, sort_keys=True).encode(), "transactions/S001.json": b"{}"}
    digest = hashlib.sha256(b"".join(k.encode() + files[k] for k in sorted(files))).hexdigest()[:10]
    name = "e%05d-%s" % (event, digest)
    for k, v in files.items():
        put(os.path.join(store, "transactions", "releases", name, k), v)
    return name


def make_store(root, stories_step=STORY_STEP, cover_event=1, horizon=HORIZON, honors=False, tag=""):
    """A tiny built store: two events, two games, three stories (event 1 makes two, event 2 one), a transactions release per event."""
    store = os.path.join(root, "store")
    ids = ["a%s%d" % (tag, i) for i in range(3)]
    for sid in ids:
        put(os.path.join(store, "stories", "items", sid + ".json"), ST.canonical(story_doc(sid)))
    rel1, rel2 = tx_release(store, 1, horizon if cover_event == 1 else J.step_id(1, 1, "0pre"), {"1": 2}), tx_release(store, 2, horizon, {"1": 2})
    ev = {
        "1": {"key": "w01", "release": "e00001-x", "pointer": "p1", "stats": "s1", "journal": {"closed_below": J.step_id(int(stories_step[1:4]), min(int(stories_step[6:8]) + 1, 99), "0pre")},
              "stories": {"count": 2, "game_steps": {G1: STEP_G1, G2: STEP_G2}, "new": [{"id": ids[0], "step": stories_step, "season": 1, "week": 1, "outlet": "Wire", "kind": "recap", "headline": "h"},
                                                                                  {"id": ids[1], "step": stories_step, "season": 1, "week": 1, "outlet": "Wire", "kind": "recap", "headline": "h"}]},
              "transactions": {"release": rel1, "horizon": horizon if cover_event == 1 else J.step_id(1, 1, "0pre"), "transactions": 2}},
        "2": {"key": "w02", "release": "e00002-x", "pointer": "p2", "stats": "s2", "journal": {"closed_below": J.step_id(int(stories_step[1:4]), min(int(stories_step[6:8]) + 2, 99), "0pre")},
              "stories": {"count": 3, "game_steps": {}, "new": [{"id": ids[2], "step": stories_step, "season": 1, "week": 1, "outlet": "Wire", "kind": "recap", "headline": "h"}]},
              "transactions": {"release": rel2, "horizon": horizon, "transactions": 2}},
    }
    builds = {"format": S.BUILDS_FORMAT, "format_version": 1, "events": ev, "games": {G1: {"key": "w01"}, G2: {"key": "w01"}}, "honors": {}}
    if honors:
        for part in ("rings", "tiara", "halls", "fan_entrant"):
            put(os.path.join(store, "honors", "s001", part + ".json"), b"{}")
            builds["honors"][part] = "s001/%s.json" % part
    plan = {"format": S.PLAN_FORMAT, "season": 1, "events": ["w01", "w02"], "total_s": 172800, "tag": tag}
    put(os.path.join(store, "plan.json"), json.dumps(plan))
    put(os.path.join(store, "builds.json"), json.dumps(builds))
    put(os.path.join(store, "feed", "latest.json"), "{}")
    put(os.path.join(store, "games", "S001-reg-w01-g01", "end.json"), "{}")
    return store


def deps(store, **kw):
    return PC.check_dependencies(store, scheduled={G1, G2}, **kw)


class Dependencies(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.store = make_store(self.t.name)

    def kinds(self, finds):
        return sorted({f["kind"] for f in finds})

    def test_clean_store_has_no_findings(self):
        self.assertEqual(deps(self.store), [])

    def test_missing_transactions_release_folder(self):
        b = load(os.path.join(self.store, "builds.json"))
        shutil.rmtree(os.path.join(self.store, "transactions", "releases", b["events"]["1"]["transactions"]["release"]))
        f = deps(self.store)
        self.assertIn("transactions", self.kinds(f))
        self.assertTrue(any("missing" in x["why"] for x in f))

    def test_release_altered_after_the_build(self):
        b = load(os.path.join(self.store, "builds.json"))
        name = b["events"]["2"]["transactions"]["release"]
        put(os.path.join(self.store, "transactions", "releases", name, "transactions", "S001.json"), b'{"x":1}')
        self.assertTrue(any("digest" in x["why"] for x in deps(self.store)))

    def test_release_index_horizon_differs_from_the_record(self):
        b = load(os.path.join(self.store, "builds.json"))
        b["events"]["2"]["transactions"]["horizon"] = J.step_id(1, 5, "7post")
        put(os.path.join(self.store, "builds.json"), json.dumps(b))
        self.assertTrue(any("different horizon" in x["why"] for x in deps(self.store)))

    def test_no_release_covers_the_story_step(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        store = make_store(t.name, stories_step=J.step_id(1, 4, "7post"), horizon=HORIZON)
        f = deps(store)
        self.assertTrue(any("no committed transactions release covers" in x["why"] for x in f))

    def test_late_coverage_is_a_finding(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        store = make_store(t.name, cover_event=2)
        f = deps(store)
        self.assertTrue(any("late coverage" in x["why"] for x in f), f)

    def test_missing_or_altered_story_file(self):
        p = os.path.join(self.store, "stories", "items", "a%d.json" % 0)
        os.unlink(p)
        self.assertTrue(any("story file is missing" in x["why"] for x in deps(self.store)))
        put(p, b"not json")
        self.assertTrue(any("does not parse" in x["why"] for x in deps(self.store)))
        doc = story_doc("a0")
        put(p, json.dumps(doc, indent=1).encode())
        self.assertTrue(any("canonical" in x["why"] for x in deps(self.store)))
        put(p, ST.canonical(story_doc("a0", week=9)))
        self.assertTrue(any("another id, season or week" in x["why"] for x in deps(self.store)))

    def test_story_at_or_above_its_own_closure(self):
        b = load(os.path.join(self.store, "builds.json"))
        b["events"]["1"]["journal"]["closed_below"] = J.step_id(1, 1, "0pre")
        put(os.path.join(self.store, "builds.json"), json.dumps(b))
        self.assertTrue(any("closure" in x["why"] for x in deps(self.store)))

    def test_game_without_window_blocks_stories_after_its_step(self):
        f = PC.check_dependencies(self.store, scheduled={G1})
        self.assertTrue(any(x["kind"] == "games" and "no broadcast window" in x["why"] for x in f))
        self.assertTrue(any(x["kind"] == "games" and "can never be shown" in x["why"] for x in f))

    def test_built_game_with_no_recorded_step(self):
        b = load(os.path.join(self.store, "builds.json"))
        b["games"]["S001/reg:w01:g99"] = {"key": "w01"}
        put(os.path.join(self.store, "builds.json"), json.dumps(b))
        f = PC.check_dependencies(self.store, scheduled={G1, G2, "S001/reg:w01:g99"})
        self.assertTrue(any("no journal step recorded" in x["why"] for x in f))

    def test_honors_needed_after_the_year_close(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        store = make_store(t.name, stories_step=YEAR_STEP, horizon=YEAR_STEP, honors=True)
        self.assertEqual(deps(store), [])
        os.unlink(os.path.join(store, "honors", "s001", "tiara.json"))
        self.assertTrue(any(x["kind"] == "honors" and "file is missing" in x["why"] for x in deps(store)))
        b = load(os.path.join(store, "builds.json"))
        del b["honors"]["halls"]
        put(os.path.join(store, "builds.json"), json.dumps(b))
        self.assertTrue(any(x["kind"] == "honors" and "not built" in x["why"] for x in deps(store)))

    def test_control_fails_when_each_prerequisite_is_withheld(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        store = make_store(t.name, stories_step=YEAR_STEP, horizon=YEAR_STEP, honors=True)
        for kind in ("transactions", "games", "honors"):
            got = [f for f in deps(store, withhold=kind) if f["kind"] == kind]
            self.assertTrue(got, kind)
        rep = PC.Report()
        PC.run_deps(store, rep, control=True, scheduled={G1, G2})
        self.assertFalse(rep.failed, rep.rows)
        self.assertEqual([t for t, _ in rep.rows].count("PASS"), 4)

    def test_control_skips_a_kind_nothing_depends_on(self):
        rep = PC.Report()
        PC.run_deps(self.store, rep, control=True, scheduled={G1, G2})
        self.assertTrue(any(t == "SKIP" and "honors" in w for t, w in rep.rows))
        self.assertFalse(rep.failed)

    def test_a_scheduled_reveal_is_not_evidence(self):
        # a store whose only coverage would come from a reveal time still fails: the check never reads reveal schedules
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        store = make_store(t.name, stories_step=J.step_id(1, 4, "7post"))
        with mock.patch.object(S, "materialize", side_effect=AssertionError("reveal schedule consulted")):
            f = PC.check_dependencies(store, scheduled={G1, G2})
        self.assertTrue(f)


def git(repo, *args):
    subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.com", *args], check=True, capture_output=True)


class CaptureVerify(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        d = self.t.name
        self.root = os.path.join(d, "root")
        self.store = make_store(self.root)
        self.repo = os.path.join(d, "repo")
        os.makedirs(self.repo)
        git(self.repo, "init", "-q")
        put(os.path.join(self.repo, "code.py"), "print(1)\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "one")
        self.man = os.path.join(d, "out", "MANIFEST.json")
        os.makedirs(os.path.dirname(self.man))
        for name, fn in (("run_store_checks", lambda root, public, report, min_free_gb=0.0: report.check(True, "store check (patched)")),
                         ("scheduled_games", lambda plan, builds: {G1, G2})):
            p = mock.patch.object(PC, name, fn)
            p.start()
            self.addCleanup(p.stop)
        self.assertEqual(self.run_cli("capture", "--root", self.root, "--repo", self.repo, "--out", self.man)[0], 0)

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = PC.main(list(argv))
        return code, out.getvalue() + err.getvalue()

    def verify(self, root=None, phase="prestart", repo=None):
        return self.run_cli("verify", "--root", root or self.root, "--manifest", self.man, "--repo", repo or self.repo, "--phase", phase)

    def failing(self, text):
        return [ln for ln in text.splitlines() if ln.startswith("FAIL")]

    def test_verify_passes_on_what_was_captured(self):
        code, text = self.verify()
        self.assertEqual(code, 0, text)
        self.assertIn("VERIFIED", text)
        self.assertIn("named mutable exceptions", text)

    def test_wrong_plan(self):
        put(os.path.join(self.store, "plan.json"), json.dumps({"format": S.PLAN_FORMAT, "season": 1, "events": [], "total_s": 1}))
        code, text = self.verify()
        self.assertEqual(code, 1)
        self.assertTrue(any("plan.json is the manifest's bytes" in x for x in self.failing(text)), text)

    def test_missing_altered_and_extra_files_are_named(self):
        os.unlink(os.path.join(self.store, "games", "S001-reg-w01-g01", "end.json"))
        put(os.path.join(self.store, "feed", "latest.json"), '{"x":1}')
        put(os.path.join(self.store, "stories", "items", "zzz.json"), "{}")
        code, text = self.verify()
        self.assertEqual(code, 1)
        line = "\n".join(self.failing(text))
        self.assertIn("1 missing", line)
        self.assertIn("1 altered", line)
        self.assertIn("1 unexpected", line)
        self.assertIn("games/S001-reg-w01-g01/end.json", line)

    def test_swapped_store_from_another_build(self):
        other = os.path.join(self.t.name, "other")
        make_store(other, tag="Z")
        shutil.rmtree(self.store)
        shutil.copytree(os.path.join(other, "store"), self.store)
        code, text = self.verify()
        self.assertEqual(code, 1)
        self.assertTrue(any("builds.json is the manifest's bytes" in x for x in self.failing(text)), text)

    def test_unexpected_files_symlinks_and_debris(self):
        put(os.path.join(self.store, "feed", "surprise.txt"), "x")
        self.assertEqual(self.verify()[0], 1)
        os.unlink(os.path.join(self.store, "feed", "surprise.txt"))
        os.symlink("/etc", os.path.join(self.store, "feed", "link"))
        code, text = self.verify()
        self.assertEqual(code, 1)
        self.assertIn("symbolic link", text)
        os.unlink(os.path.join(self.store, "feed", "link"))
        put(os.path.join(self.store, "feed", "x.tmp-123"), "x")
        code, text = self.verify()
        self.assertEqual(code, 1)
        self.assertIn("temporary file", text)
        os.unlink(os.path.join(self.store, "feed", "x.tmp-123"))
        self.assertEqual(self.verify()[0], 0)

    def test_runtime_files_fail_before_startup_and_are_ignored_while_running(self):
        for name in ("clock.json", "PAUSE", "guard_binding.json"):
            put(os.path.join(self.store, name), "x")
        put(os.path.join(self.store, "owner_control", "state.json"), "x")
        code, text = self.verify()
        self.assertEqual(code, 1)
        self.assertIn("no runtime file exists before startup", "\n".join(self.failing(text)))
        self.assertEqual(self.verify(phase="running")[0], 0)

    def test_canary_is_allowed_but_an_unnamed_extra_is_not(self):
        put(os.path.join(self.store, "CANARY.txt"), "DFL-REHEARSAL-CANARY-x")
        self.assertEqual(self.verify()[0], 0)
        put(os.path.join(self.store, "NOTES.txt"), "x")
        self.assertEqual(self.verify()[0], 1)

    def test_builder_state_absent_or_identical_only(self):
        # captured without builder state: appearing later is a difference
        put(os.path.join(self.store, "journal", "journal.sqlite"), "x")
        self.assertEqual(self.verify()[0], 1)
        shutil.rmtree(os.path.join(self.store, "journal"))
        # captured with it: absent passes, identical passes, changed fails
        put(os.path.join(self.store, "identity", "ids.sqlite"), "v1")
        os.unlink(self.man)
        self.assertEqual(self.run_cli("capture", "--root", self.root, "--repo", self.repo, "--out", self.man)[0], 0)
        self.assertEqual(self.verify()[0], 0)
        put(os.path.join(self.store, "identity", "ids.sqlite"), "v2")
        self.assertEqual(self.verify()[0], 1)
        shutil.rmtree(os.path.join(self.store, "identity"))
        self.assertEqual(self.verify()[0], 0)

    def test_wrong_commit_or_dirty_repository(self):
        put(os.path.join(self.repo, "code.py"), "print(2)\n")
        code, text = self.verify()
        self.assertEqual(code, 1)
        self.assertIn("no tracked change", "\n".join(self.failing(text)))
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "two")
        code, text = self.verify()
        self.assertEqual(code, 1)
        self.assertIn("manifest's commit", "\n".join(self.failing(text)))

    def test_tampered_manifest_file_list(self):
        with open(self.man + PC.SIDECAR, "ab") as f:
            f.write(b"junk")
        code, text = self.verify()
        self.assertEqual(code, 1)
        self.assertIn("file list", "\n".join(self.failing(text)))

    def test_missing_prerequisite_fails_the_served_side_check_even_if_the_manifest_is_consistent(self):
        # a store captured while it lacked a prerequisite cannot be captured at all
        b = load(os.path.join(self.store, "builds.json"))
        name = b["events"]["1"]["transactions"]["release"]
        shutil.rmtree(os.path.join(self.store, "transactions", "releases", name))
        out2 = os.path.join(self.t.name, "out", "M2.json")
        code, text = self.run_cli("capture", "--root", self.root, "--repo", self.repo, "--out", out2)
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists(out2))
        self.assertIn("not verified", text)

    def test_capture_refuses_a_broadcast_store_and_an_inside_manifest(self):
        put(os.path.join(self.store, "clock.json"), "{}")
        out2 = os.path.join(self.t.name, "out", "M3.json")
        code, text = self.run_cli("capture", "--root", self.root, "--repo", self.repo, "--out", out2)
        self.assertEqual(code, 1)
        self.assertIn("never been broadcast", text)
        os.unlink(os.path.join(self.store, "clock.json"))
        with self.assertRaises(SystemExit):
            self.run_cli("capture", "--root", self.root, "--repo", self.repo, "--out", os.path.join(self.root, "M.json"))

    def test_moved_store_verifies_on_the_serving_side(self):
        dst = os.path.join(self.t.name, "served")
        shutil.copytree(self.root, dst, symlinks=True)
        self.assertEqual(self.verify(root=dst)[0], 0)
        os.unlink(os.path.join(dst, "store", "feed", "latest.json"))
        self.assertEqual(self.verify(root=dst)[0], 1)


if __name__ == "__main__":
    unittest.main()

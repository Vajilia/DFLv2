"""tools/handoff.py against a local bare remote (nothing public is touched)."""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import handoff as H  # noqa: E402


def sh(*a, cwd=None):
    return subprocess.run(a, cwd=cwd, check=True, capture_output=True, text=True).stdout


class Tool(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.bare = os.path.join(t, "r.git")
        sh("git", "init", "-q", "--bare", self.bare)
        self.work = os.path.join(t, "w")
        sh("git", "init", "-q", "-b", "handoff", self.work)
        os.makedirs(os.path.join(self.work, "handoff"))
        open(os.path.join(self.work, "handoff", "2026-01-01-000000Z_chatgpt_to_claude_first.md"), "w").write("# First\n\nFrom: chatgpt\nTo: claude\nType: info\nNeeds owner decision: no\n\n## Body\n")
        sh("git", "add", "-A", cwd=self.work)
        sh("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init", cwd=self.work)
        sh("git", "remote", "add", "origin", self.bare, cwd=self.work)
        sh("git", "push", "-q", "origin", "handoff", cwd=self.work)
        self.cwd = os.getcwd()
        os.chdir(self.work)
        os.environ["DFL_HANDOFF_SEEN"] = os.path.join(t, "seen.json")
        H.SEEN = os.environ["DFL_HANDOFF_SEEN"]
        self.body = os.path.join(t, "b.md")

    def tearDown(self):
        os.chdir(self.cwd)
        self.tmp.cleanup()

    def post(self, text, topic="ack-test", extra=()):
        open(self.body, "w").write(text)
        return H.main(["post", "--to", "chatgpt", "--type", "ack", "--topic", topic, "--body-file", self.body, *extra])

    def test_post_check_and_append_only(self):
        first = "handoff/2026-01-01-000000Z_chatgpt_to_claude_first.md"
        self.assertEqual(self.post("## Verified\n\nok", extra=["--in-reply-to", first]), 0)
        self.post("## Verified\n\nsecond")
        names = H.notes(H.fetch("origin"))
        self.assertEqual(len(names), 3)
        self.assertEqual(len(set(names)), 3)
        text = sh("git", "show", "origin/handoff:" + [n for n in names if "ack-test" in n][0], cwd=self.work)
        self.assertIn("From: claude", text)
        self.assertIn("In-reply-to: ", text)
        self.assertEqual(sh("git", "show", "origin/handoff:" + first, cwd=self.work).count("From: chatgpt"), 1)  # the old note is untouched
        self.assertEqual(sh("git", "rev-list", "--count", "origin/handoff", cwd=self.work).strip(), "3")        # appended commits only

    def test_refuses_secrets_and_restricted_results(self):
        for bad in ("token ghp_" + "a" * 30, "Sacramento won 61% of games", "Sacramento championship count 7"):
            with self.assertRaises(SystemExit):
                self.post(bad)
        self.assertEqual(len(H.notes(H.fetch("origin"))), 1)

    def test_missing_reference_and_dry_run(self):
        with self.assertRaises(SystemExit):
            self.post("x", extra=["--in-reply-to", "handoff/nope.md"])
        self.post("x", extra=["--dry-run"])
        self.assertEqual(len(H.notes(H.fetch("origin"))), 1)

    def test_race_lands_as_new_commit(self):
        other = os.path.join(self.tmp.name, "o")
        sh("git", "clone", "-q", "-b", "handoff", self.bare, other)
        open(os.path.join(other, "handoff", "2026-01-02-000000Z_chatgpt_to_claude_second.md"), "w").write("# S\n\nFrom: chatgpt\n")
        sh("git", "add", "-A", cwd=other)
        sh("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "other", cwd=other)
        sh("git", "push", "-q", "origin", "handoff", cwd=other)
        self.assertEqual(self.post("after the race"), 0)
        self.assertEqual(len(H.notes(H.fetch("origin"))), 3)

    def test_mark_needs_show(self):
        with self.assertRaises(SystemExit):
            H.main(["check", "--mark"])
        self.assertFalse(os.path.exists(H.SEEN))

    def test_check_marks_seen(self):
        H.main(["check", "--show", "--mark"])
        with open(H.SEEN) as f:
            self.assertEqual(len(__import__("json").load(f)), 1)


if __name__ == "__main__":
    unittest.main()

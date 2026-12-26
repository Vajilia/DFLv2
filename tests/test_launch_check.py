"""tools/launch_check.py: a revision may differ from the reviewed base only by what a reviewed manifest lists (ChatGPT 122627Z item 1)."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "launch_check.py"


def sh(*a):
    return hashlib.sha256(open(a[0], "rb").read()).hexdigest()


class LaunchCheck(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="dfl-launch-")
        cls.repo = os.path.join(cls.tmp, "repo")
        os.makedirs(cls.repo)
        cls.revs = {}
        cls.git("init", "-q")
        cls.write("src/a.py", "a = 1\n"); cls.write("deploy/supervisor/u.service", "[Unit]\n"); cls.write("site/index.html", "<p>x</p>\n"); cls.write("docs/n.md", "n\n")
        cls.commit("base"); cls.base = cls.head()
        cls.write("site/index.html", "<p>new</p>\n"); cls.write("site/assets/new.js", "var x;\n"); os.remove(os.path.join(cls.repo, "docs/n.md"))
        cls.commit("package"); cls.good = cls.head()
        cls.write("src/a.py", "a = 2\n")
        cls.commit("unlisted edit"); cls.extra = cls.head()
        cls.git("checkout", "-q", cls.good)
        cls.write("site/index.html", "<p>tampered</p>\n"); cls.commit("same path, other content"); cls.other_content = cls.head()
        cls.git("checkout", "-q", cls.good)
        os.chmod(os.path.join(cls.repo, "site/assets/new.js"), 0o755); cls.git("add", "-A"); cls.commit("mode"); cls.other_mode = cls.head()
        cls.git("checkout", "-q", cls.good)
        os.symlink("index.html", os.path.join(cls.repo, "site/link.html")); cls.commit("symlink"); cls.symlink = cls.head()
        cls.git("checkout", "-q", cls.good)
        cls.write("deploy/supervisor/u.service", "[Unit]\nX=1\n"); cls.commit("unit file"); cls.unit = cls.head()
        cls.git("checkout", "-q", cls.good)
        cls.manifest = os.path.join(cls.tmp, "m.json")
        r = cls.tool("propose", "--repo", cls.repo, "--base", cls.base, "--revision", cls.good, "--out", cls.manifest)
        assert r.returncode == 0, r.stdout + r.stderr
        cls.msha = hashlib.sha256(open(cls.manifest, "rb").read()).hexdigest()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def git(cls, *a):
        return subprocess.run(["git", "-C", cls.repo, "-c", "user.name=t", "-c", "user.email=t@t", *a], capture_output=True, text=True, check=True).stdout.strip()

    @classmethod
    def write(cls, rel, body):
        p = os.path.join(cls.repo, rel); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(body)

    @classmethod
    def commit(cls, msg):
        cls.git("add", "-A"); cls.git("commit", "-q", "-m", msg)

    @classmethod
    def head(cls):
        return cls.git("rev-parse", "HEAD")

    @staticmethod
    def tool(*a):
        return subprocess.run([sys.executable, "-I", str(TOOL), *a], capture_output=True, text=True)

    def verify(self, rev=None, manifest=None, msha=None, base=None, repo=None, extra=()):
        return self.tool("verify", "--repo", repo or self.repo, "--base", base or self.base, "--revision", rev or self.good, "--manifest", manifest or self.manifest,
                         "--manifest-sha256", msha or self.msha, *extra)

    def test_the_listed_delta_passes_and_the_draft_has_exactly_the_changes(self):
        r = self.verify()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        doc = json.load(open(self.manifest))
        self.assertEqual({(e["path"], e["status"]) for e in doc["entries"]}, {("site/index.html", "M"), ("site/assets/new.js", "A"), ("docs/n.md", "D")})

    def test_an_unlisted_edit_fails(self):
        """The revision with an extra src/ edit: the manifest was reviewed for the other delta (manifest names another revision, so it is refused; and a manifest rewritten for it fails the digest)."""
        r = self.verify(rev=self.extra)
        self.assertEqual(r.returncode, 1, r.stdout); self.assertIn("names exactly this base and this revision", r.stdout)

    def test_an_unlisted_edit_fails_even_when_the_manifest_names_the_revision(self):
        doc = json.load(open(self.manifest)); doc["revision"] = self.extra
        m = os.path.join(self.tmp, "m_extra.json"); open(m, "w").write(json.dumps(doc))
        r = self.verify(rev=self.extra, manifest=m, msha=hashlib.sha256(open(m, "rb").read()).hexdigest())
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertRegex(r.stdout, r"FAIL no changed path the manifest does not list \(1, e\.g\. \['src/a\.py'\]\)")

    def test_same_path_with_other_content_fails(self):
        doc = json.load(open(self.manifest)); doc["revision"] = self.other_content
        m = os.path.join(self.tmp, "m_oc.json"); open(m, "w").write(json.dumps(doc))
        r = self.verify(rev=self.other_content, manifest=m, msha=hashlib.sha256(open(m, "rb").read()).hexdigest())
        self.assertEqual(r.returncode, 1, r.stdout); self.assertIn("DIFFERENT: ['site/index.html']", r.stdout)

    def test_a_mode_change_fails(self):
        doc = json.load(open(self.manifest)); doc["revision"] = self.other_mode
        m = os.path.join(self.tmp, "m_mode.json"); open(m, "w").write(json.dumps(doc))
        r = self.verify(rev=self.other_mode, manifest=m, msha=hashlib.sha256(open(m, "rb").read()).hexdigest())
        self.assertEqual(r.returncode, 1, r.stdout); self.assertIn("DIFFERENT: ['site/assets/new.js']", r.stdout)

    def test_a_symlink_is_refused(self):
        doc = json.load(open(self.manifest)); doc["revision"] = self.symlink
        m = os.path.join(self.tmp, "m_sym.json"); open(m, "w").write(json.dumps(doc))
        r = self.verify(rev=self.symlink, manifest=m, msha=hashlib.sha256(open(m, "rb").read()).hexdigest())
        self.assertEqual(r.returncode, 1, r.stdout); self.assertIn("REFUSED", r.stdout)

    def test_a_listed_path_that_did_not_change_fails(self):
        doc = json.load(open(self.manifest)); doc["entries"].append({"path": "site/other.html", "status": "A", "mode": "100644", "sha256": "0" * 64})
        m = os.path.join(self.tmp, "m_ph.json"); open(m, "w").write(json.dumps(doc))
        r = self.verify(manifest=m, msha=hashlib.sha256(open(m, "rb").read()).hexdigest())
        self.assertEqual(r.returncode, 1, r.stdout); self.assertIn("FAIL no listed path that did not change", r.stdout)

    def test_a_swapped_or_edited_manifest_fails_on_its_digest(self):
        m = os.path.join(self.tmp, "m_edit.json"); open(m, "w").write(open(self.manifest).read().replace("site/index.html", "site/index2.html"))
        r = self.verify(manifest=m)
        self.assertEqual(r.returncode, 1, r.stdout); self.assertIn("FAIL the manifest's SHA-256 is the one the reviewer stated", r.stdout)
        r = self.verify(msha="abc")
        self.assertEqual(r.returncode, 1, r.stdout)

    def test_a_manifest_inside_the_repository_is_refused(self):
        inside = os.path.join(self.repo, "m.json"); shutil.copy(self.manifest, inside)
        self.addCleanup(os.remove, inside)
        r = self.verify(manifest=inside)
        self.assertEqual(r.returncode, 1, r.stdout); self.assertIn("FAIL the manifest is outside the repository", r.stdout)

    def test_the_candidates_unit_files_are_forbidden_by_default_even_when_listed(self):
        r = self.tool("propose", "--repo", self.repo, "--base", self.base, "--revision", self.unit, "--out", os.path.join(self.tmp, "m_unit.json"))
        self.assertEqual(r.returncode, 0, r.stdout)
        m = os.path.join(self.tmp, "m_unit.json")
        r = self.verify(rev=self.unit, manifest=m, msha=hashlib.sha256(open(m, "rb").read()).hexdigest())
        self.assertEqual(r.returncode, 1, r.stdout); self.assertIn("FAIL nothing under ['deploy/supervisor/'] changed", r.stdout)
        r = self.verify(rev=self.unit, manifest=m, msha=hashlib.sha256(open(m, "rb").read()).hexdigest(), extra=["--forbid", "nothing-here/"])
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_git_failures_are_failures_not_clean_diffs(self):
        d = os.path.join(self.tmp, "norepo"); os.makedirs(d)
        r = self.verify(repo=d); self.assertEqual(r.returncode, 1, r.stdout)
        r = self.verify(base="0" * 40); self.assertEqual(r.returncode, 1, r.stdout)
        r = self.verify(base="main"); self.assertEqual(r.returncode, 1, r.stdout); self.assertIn("full 40-hex", r.stdout)
        r = self.verify(rev=self.good[:10]); self.assertEqual(r.returncode, 1, r.stdout)

    def test_a_revision_that_does_not_descend_from_the_base_fails(self):
        r = self.verify(base=self.good, rev=self.base)
        self.assertEqual(r.returncode, 1, r.stdout); self.assertIn("FAIL the revision descends from the base", r.stdout)

    def test_checkout_mode_needs_head_to_be_the_revision_and_a_clean_tree(self):
        self.git("checkout", "-q", self.good)
        r = self.verify(rev=self.good, extra=["--checkout"]); self.assertEqual(r.returncode, 0, r.stdout)
        self.write("untracked.txt", "x"); self.addCleanup(lambda: os.path.exists(os.path.join(self.repo, "untracked.txt")) and os.remove(os.path.join(self.repo, "untracked.txt")))
        r = self.verify(rev=self.good, extra=["--checkout"]); self.assertEqual(r.returncode, 1, r.stdout); self.assertIn("FAIL the working tree is clean", r.stdout)
        os.remove(os.path.join(self.repo, "untracked.txt"))
        self.git("checkout", "-q", self.base)
        r = self.verify(rev=self.good, extra=["--checkout"]); self.assertEqual(r.returncode, 1, r.stdout); self.assertIn("FAIL the checkout's HEAD is the revision", r.stdout)
        self.git("checkout", "-q", self.good)


if __name__ == "__main__":
    unittest.main()

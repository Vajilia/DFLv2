"""The benchmark harness refuses non-disposable seeds and summarises recorded years without running any simulation."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, "tools", "benchmark_seasons.py")


def run(*a):
    return subprocess.run([sys.executable, "-I", TOOL, *a], capture_output=True, text=True)


class T(unittest.TestCase):
    def test_refuses_study_and_viewing_seeds(self):
        with tempfile.TemporaryDirectory() as d:
            for seed in ("1", "930001", "950001"):
                r = run("run", "--dir", d, "--seed", seed, "--until-years", "1")
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("refusing seed", r.stderr)
                self.assertFalse(os.path.exists(os.path.join(d, "bench.dfl")))

    def test_summary_excludes_contaminated_and_resumed_years(self):
        with tempfile.TemporaryDirectory() as d:
            rows = [{"year_index": i + 1, "engine": "play", "wall_s": w, "peak_rss_mb": 100 + i, "archive_bytes": 1000 * (i + 1), "league_bytes": 5000 * (i + 1),
                     "contaminated": c, "resumed": r} for i, (w, c, r) in enumerate([(10, False, False), (90, True, False), (50, False, True), (20, False, False)])]
            with open(os.path.join(d, "bench.jsonl"), "w") as f:
                f.write("\n".join(json.dumps(x) for x in rows) + "\n")
            out = json.loads(run("summary", "--dir", d).stdout)
            self.assertEqual(out["clean_years"], 2)
            self.assertEqual(out["wall_s_per_year_mean"], 15.0)
            self.assertEqual(out["bytes_per_year_archive"], 1000)


class Guard(unittest.TestCase):
    def test_guard(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("benchmark_seasons", TOOL)
        B = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(B)
        self.assertIsNone(B.guard(50, 4000, 20, 1500))
        self.assertIn("disk", B.guard(19.9, 4000, 20, 1500))
        self.assertIn("memory", B.guard(50, 1000, 20, 1500))
        self.assertIsNone(B.guard(1, 1, None, None))


if __name__ == "__main__":
    unittest.main()

"""The benchmark harness refuses non-disposable seeds and summarises recorded years without running any simulation."""
import json
import importlib.util
import argparse
import contextlib
import io
from types import SimpleNamespace
from unittest.mock import patch
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, "tools", "benchmark_seasons.py")


spec = importlib.util.spec_from_file_location("benchmark_seasons", TOOL)
benchmark = importlib.util.module_from_spec(spec)
spec.loader.exec_module(benchmark)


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

    def test_capacity_stop_before_initialization(self):
        with tempfile.TemporaryDirectory() as d:
            r = run("run", "--dir", d, "--until-years", "1",
                    "--reserve-gib", "1000000000")
            self.assertEqual(r.returncode, 3, r.stderr)
            result = json.loads(r.stdout)
            self.assertEqual(result["status"], "capacity_stop")
            self.assertEqual(result["years_completed"], 0)
            self.assertFalse(result["existing_league_verified"])
            self.assertFalse(os.path.exists(os.path.join(d, "bench.dfl")))

    def test_capacity_boundary_and_invalid_budget(self):
        required = 5 * 1024**3
        with patch.object(benchmark.shutil, "disk_usage", return_value=SimpleNamespace(free=required)):
            self.assertEqual(benchmark.capacity_check(".", 4, 1), (True, required, required))
        with patch.object(benchmark.shutil, "disk_usage", return_value=SimpleNamespace(free=required - 1)):
            self.assertEqual(benchmark.capacity_check(".", 4, 1), (False, required - 1, required))
        for value in ("0", "-1", "inf", "nan"):
            with self.assertRaises(argparse.ArgumentTypeError):
                benchmark.positive_gib(value)

    def test_capacity_stop_checks_existing_checkpoint_without_deleting(self):
        with tempfile.TemporaryDirectory() as d:
            league = os.path.join(d, "bench.dfl")
            with open(league, "wb") as f:
                f.write(b"checkpoint")
            a = SimpleNamespace(dir=d, reserve_gib=4, year_budget_gib=1)
            with patch.object(benchmark, "capacity_check", return_value=(False, 1, 2)), \
                    patch.object(benchmark, "store", return_value={"ok": True}) as verify, \
                    contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertTrue(benchmark.stop_for_capacity(a, league, 25))
            verify.assert_called_once_with("verify", league)
            self.assertTrue(json.loads(output.getvalue())["existing_league_verified"])
            with open(league, "rb") as f:
                self.assertEqual(f.read(), b"checkpoint")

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


if __name__ == "__main__":
    unittest.main()

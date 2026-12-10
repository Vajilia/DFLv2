"""Owner-facing scouting reports stay spoiler-free; detail never lands inside the repository."""
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, "tools", "scouting_study.py")
KEYS = {"analysis", "owner_targets", "mechanism_effective", "broadly_satisfies_objectives", "evidence", "more_testing_needed", "recommend_adoption"}


def league(path, seed, mult, win, years=8, rng=None):
    rows = []
    for y in range(years):
        w = max(0, min(17, round(rng.gauss(win * 17, 2))))
        rows.append({"year": 2030 + y, "played": True, "gap": 0.0, "league_sd_winpct": 0.2, "champion": rng.random() < 0.07, "playoffs": rng.random() < win - 0.1, "w": w, "l": 17 - w, "t": 0})
    with open(path, "w") as f:
        json.dump({"seed": seed, "mult": mult, "years": years, "rows": rows}, f)


def report(d, analysis="pooled-exploratory", extra=()):
    files = [os.path.join(d, f) for f in sorted(os.listdir(d))]
    return subprocess.run([sys.executable, "-I", TOOL, "report", *files, "--analysis", analysis, *extra], capture_output=True, text=True)


class T(unittest.TestCase):
    def build(self, n, treated_win, control_win=0.55, seed0=1):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        rng = random.Random(5)
        for s in range(seed0, seed0 + n):
            league(os.path.join(d.name, "m1.0-s%d.json" % s), s, 1.0, control_win, rng=rng)
            league(os.path.join(d.name, "m0.5-s%d.json" % s), s, 0.5, treated_win, rng=rng)
        return d.name

    def test_output_has_exactly_the_owner_answers_and_no_numbers(self):
        r = report(self.build(12, 0.56))
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual(set(out), KEYS)
        self.assertIsNone(re.search(r"\d+\.\d|%", r.stdout), "no decimals or percentages may be printed")
        self.assertEqual(r.stderr, "")

    def test_clear_large_advantage_is_not_called_inconclusive(self):
        out = json.loads(report(self.build(30, 0.80)).stdout)
        self.assertIn(out["mechanism_effective"], ("excessive", "effective", "insufficient"))
        self.assertNotEqual(out["mechanism_effective"], "inconclusive")

    def test_no_difference_with_enough_seeds_is_ineffective_and_few_seeds_is_inconclusive(self):
        self.assertEqual(json.loads(report(self.build(60, 0.55)).stdout)["mechanism_effective"], "ineffective")
        self.assertEqual(json.loads(report(self.build(3, 0.55)).stdout)["mechanism_effective"], "inconclusive")

    def test_adoption_never_recommended_while_inconclusive(self):
        out = json.loads(report(self.build(3, 0.55)).stdout)
        self.assertEqual(out["recommend_adoption"], "no")
        self.assertEqual(out["more_testing_needed"], "yes")

    def test_detail_cannot_be_written_inside_the_repository(self):
        r = report(self.build(4, 0.55), extra=("--detail-out", os.path.join(ROOT, "docs", "leak.json")))
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(ROOT, "docs", "leak.json")))

    def test_analysis_label_is_required(self):
        d = self.build(2, 0.55)
        files = [os.path.join(d, f) for f in sorted(os.listdir(d))]
        self.assertNotEqual(subprocess.run([sys.executable, "-I", TOOL, "report", *files], capture_output=True).returncode, 0)

    def test_no_restricted_or_study_data_is_tracked_by_git(self):
        tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
        self.assertEqual([t for t in tracked if t.startswith(("restricted/", "study_data/", "private/")) or re.search(r"stage\d+_?(results|report)", t, re.I)], [])


class Dependence(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        sys.argv = ["x"]
        import scouting_study as X
        self.X = X

    def test_titles_clustered_in_one_league_get_a_wider_interval_than_independent_seasons(self):
        counts = [(6, 6)] + [(0, 6)] * 23                      # one league won every year; the other 23 never did
        lo, hi = self.X.cluster_rate_ci(counts)
        _, ehi = self.X._binom_ci(6, 144)
        self.assertGreater(hi, ehi, "treating 144 seasons as independent would overstate the precision")

    def test_interval_is_never_narrower_than_the_exact_independent_one(self):
        counts = [(1, 6)] * 4 + [(0, 6)] * 20
        lo, hi = self.X.cluster_rate_ci(counts)
        elo, ehi = self.X._binom_ci(4, 144)
        self.assertLessEqual(lo, elo)
        self.assertGreaterEqual(hi, ehi)

    def test_title_band_is_5_to_9_percent_and_the_strict_reading_is_still_available(self):
        m = self.X.title_mark
        self.assertEqual(m(0.055, 0.085, "owner-2026-12-10b"), "yes")
        self.assertEqual(m(0.01, 0.045, "owner-2026-12-10b"), "no")
        self.assertEqual(m(0.10, 0.15, "owner-2026-12-10b"), "no")
        self.assertEqual(m(0.03, 0.08, "owner-2026-12-10b"), "undetermined")
        self.assertEqual(m(0.01, 0.065, "owner-2026-12-10a"), "no")            # strict reading: an interval that misses 7% is a miss
        self.assertEqual(m(0.01, 0.065, "owner-2026-12-10b"), "undetermined")

    def test_league_constant_series_show_high_intraclass_correlation(self):
        rows = lambda wins: [{"played": True, "w": wins, "l": 17 - wins, "t": 0} for _ in range(8)]
        arm = {s: rows(4 + 2 * (s % 6)) for s in range(12)}
        d = self.X._dependence(arm, list(arm))
        self.assertGreater(d["icc_winpct"], 0.9)

    def test_win_target_uses_an_interval_over_leagues_not_a_point_estimate(self):
        # a handful of leagues cannot show the target is missed or met: the answer must not be a definite yes
        import json as _j
        r = report(self.build_small())
        self.assertNotEqual(_j.loads(r.stdout)["broadly_satisfies_objectives"], "yes")

    def build_small(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        rng = random.Random(9)
        for s in range(1, 5):
            league(os.path.join(d.name, "m1.0-s%d.json" % s), s, 1.0, 0.55, rng=rng)
            league(os.path.join(d.name, "m0.5-s%d.json" % s), s, 0.5, 0.55, rng=rng)
        return d.name


if __name__ == "__main__":
    unittest.main()

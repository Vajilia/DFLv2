"""The calibration tool's target arithmetic (no simulation)."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.argv = ["x"]
import prep_calibration as C  # noqa: E402


class T(unittest.TestCase):
    def test_extras_follow_the_net_margin_reading(self):
        self.assertEqual(C.extras(1.5), {"home": 2.5, "away": 3.5, "neutral": 2.0})
        self.assertEqual(C.extras(1.0), {"home": 3.0, "away": 3.0, "neutral": 2.0})

    def test_balanced_regular_season_average_is_three_points_whatever_home_field_is(self):
        for h in (0.5, 1.0, 1.5, 3.0):
            e = C.extras(h)
            self.assertAlmostEqual((e["home"] + h + e["away"] - h) / 2, 3.0)          # net home margin h+extra... equals the owner's +4 and +2
            self.assertAlmostEqual((C.NET_TARGET["home"] + C.NET_TARGET["away"]) / 2, 3.0)

    def test_balanced_mechanism_splits_the_edge_evenly(self):
        self.assertEqual(C.MECH["bal"](0.8), (0.4, 0.4))
        self.assertEqual(C.MECH["off"](0.8), (0.8, 0.0))
        self.assertEqual(C.MECH["def"](0.8), (0.0, 0.8))

    def test_realistic_tiers_stay_inside_the_per_coach_cap(self):
        for t in C.TIER_SETS["realistic"]:
            self.assertLessEqual(abs((t - 60) / 40.0), 0.5)

    def test_cap_counters_are_readable(self):
        self.assertEqual(set(C._cap()), {"plays", "intended", "effective"})


if __name__ == "__main__":
    unittest.main()

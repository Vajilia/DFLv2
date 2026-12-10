"""The weekly presentation schedule (src/dflsite/schedule.py): soft and hard gates, minimums, no leakage of unreleased durations."""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from dflsite import schedule as S  # noqa: E402

WEEK = {"1satA": [24.0, 31.0], "2satN": [26.0, 25.0], "3sunM": [28.0] * 6, "4sunA": [27.0] * 6, "5sunE": [25.0, 33.0, 26.0, 26.0, 27.0, 28.0], "6mon": [29.0, 41.0]}


class Gates(unittest.TestCase):
    def test_soft_gate_starts_after_the_minimum_plus_a_transition_even_with_games_running(self):
        p = S.plan_week(WEEK)["groups"]
        self.assertEqual(p["1satA"]["start"], 0.0)
        self.assertEqual(p["2satN"]["start"], 21.0)
        self.assertLess(p["2satN"]["start"], p["1satA"]["end"])               # games of the earlier group are still in progress
        self.assertEqual(p["4sunA"]["start"], p["3sunM"]["start"] + 21.0)
        self.assertEqual(p["5sunE"]["start"], p["4sunA"]["start"] + 21.0)

    def test_hard_gate_waits_for_every_started_game_and_the_activities(self):
        plan = S.plan_week(WEEK, {"2satN": 10.0, "5sunE": 5.0})
        p = plan["groups"]
        latest_sat = max(p["1satA"]["end"], p["2satN"]["end"])
        self.assertEqual(p["3sunM"]["start"], latest_sat + 10.0 + 1.0)
        latest_sun = max(p[g]["end"] for g in ("3sunM", "4sunA", "5sunE"))
        self.assertEqual(p["6mon"]["start"], latest_sun + 5.0 + 1.0)
        self.assertEqual(plan["next_start"], p["6mon"]["end"] + 1.0)            # no 'week' activity passed: none invented

    def test_a_long_game_pushes_every_later_hard_gate(self):
        base = S.plan_week(WEEK)["groups"]["3sunM"]["start"]
        longer = dict(WEEK, **{"1satA": [24.0, 95.0]})
        self.assertGreater(S.plan_week(longer)["groups"]["3sunM"]["start"], base)
        self.assertEqual(S.plan_week(longer)["groups"]["3sunM"]["start"], 95.0 + 1.0)

    def test_a_long_game_does_not_move_a_soft_gate(self):
        longer = dict(WEEK, **{"1satA": [24.0, 95.0]})
        self.assertEqual(S.plan_week(longer)["groups"]["2satN"]["start"], 21.0)

    def test_missing_groups_are_skipped_and_gates_follow_the_neighbours(self):
        w = {"2satN": [25.0], "4sunA": [25.0]}
        p = S.plan_week(w)["groups"]
        self.assertEqual(p["2satN"]["start"], 0.0)
        self.assertEqual(p["4sunA"]["start"], 25.0 + 1.0)                      # a hard gate lies between them
        self.assertEqual(p["4sunA"]["gate"], "hard")

    def test_the_week_boundary_is_a_hard_gate(self):
        s = S.plan_season([WEEK, WEEK], {"week": 30.0})
        w0, w1 = s["weeks"]
        self.assertEqual(w1["groups"]["1satA"]["start"], w0["week_end"] + 30.0 + 1.0)

    def test_no_game_may_be_presented_under_the_minimum(self):
        with self.assertRaises(ValueError):
            S.plan_week({"1satA": [19.9]})


class Pacing(unittest.TestCase):
    def test_movement_is_never_changed_only_pacing_is_stretched(self):
        self.assertAlmostEqual(S.presentation_minutes(398.0, 174, 6.34), (398 + 174 * 6.34) / 60, places=6)
        self.assertEqual(S.presentation_minutes(100.0, 10, 6.34), 20.0)          # stretched to the minimum, by pacing alone
        self.assertGreater(S.presentation_minutes(398.0, 174, 40.0), 100.0)      # no maximum


class NoLeak(unittest.TestCase):
    def test_unreleased_durations_never_appear_in_the_public_view(self):
        a = S.plan_week(WEEK)
        changed = dict(WEEK, **{"3sunM": [28.0, 28.0, 28.0, 28.0, 28.0, 80.0], "6mon": [29.0, 120.0]})
        b = S.plan_week(changed)
        for now in (0.0, 5.0, 20.9, 30.0):                                        # all before Sunday morning has started in either plan
            self.assertEqual(S.public_view(a, now), S.public_view(b, now), now)

    def test_pending_groups_carry_no_time(self):
        for now in (0.0, 10.0):
            for g in S.public_view(S.plan_week(WEEK), now):
                if g["status"] == "pending":
                    self.assertEqual(set(g), {"group", "status"})

    def test_a_game_end_appears_only_once_it_has_happened(self):
        v = S.public_view(S.plan_week(WEEK), 25.0)
        first = v[0]["games"]
        self.assertEqual([x["ended"] for x in first], [True, False])
        self.assertNotIn("end", first[1])
        self.assertEqual(json.dumps(first[0], sort_keys=True), json.dumps({"ended": True, "end": 24.0}, sort_keys=True))


if __name__ == "__main__":
    unittest.main()

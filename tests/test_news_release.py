"""When a story may be public: never before any game at or before its step (src/dflnews/release.py)."""
import os
import sys
import unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from dflnews import release as R  # noqa: E402

GS = {"a": "S001-W01-1satA", "b": "S001-W01-2satN", "c": "S001-W01-3sunM", "d": "S001-W02-1satA"}
GR = {"a": 100, "b": 900, "c": 1700, "d": 5000}


class Release(unittest.TestCase):
    def test_times_never_decrease_and_follow_the_latest_game_at_or_before(self):
        t = R.step_release_times(GS, GR)
        self.assertEqual([t[s] for s in sorted(t)], [100, 900, 1700, 5000])

    def test_a_game_that_ends_late_holds_back_the_steps_after_it(self):
        gr = dict(GR, a=2000)                                     # the first game overran past later games' releases
        t = R.step_release_times(GS, gr)
        self.assertEqual([t[s] for s in sorted(t)], [2000, 2000, 2000, 5000])

    def test_a_step_without_games_inherits_the_last_game_before_it(self):
        t = R.step_release_times(GS, GR, extra_steps=["S001-W02-0pre", "S001-W01-7post"])
        self.assertEqual(t["S001-W01-7post"], 1700)
        self.assertEqual(t["S001-W02-0pre"], 1700)
        self.assertEqual(R.item_release_s("S001-W01-4sunA", t), 1700)
        self.assertEqual(R.item_release_s("S000-W01-0pre", t), 0)

    def test_raise_to_moves_a_step_and_everything_after_it(self):
        t = R.step_release_times(GS, GR, extra_steps=["S001-W01-7post"])
        t2 = R.raise_to(t, "S001-W01-7post", 3000)
        self.assertEqual(t2["S001-W01-7post"], 3000)
        self.assertEqual(t2["S001-W02-1satA"], 5000)
        self.assertEqual(t2["S001-W01-3sunM"], 1700)

    def test_a_missing_release_time_is_an_error(self):
        with self.assertRaises(KeyError):
            R.step_release_times(GS, {"a": 1})

    def test_check_finds_an_item_scheduled_before_a_game_it_may_use(self):
        items = [("s1", "S001-W01-2satN"), ("s2", "S001-W01-3sunM")]
        bad = R.check(items, GS, GR, {"s1": 900, "s2": 1000}.get)
        self.assertEqual([(b[0], b[4]) for b in bad], [("s2", "c")])
        self.assertEqual(R.check(items, GS, GR, {"s1": 900, "s2": 1700}.get), [])


if __name__ == "__main__":
    unittest.main()

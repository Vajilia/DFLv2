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


class Surfaces(unittest.TestCase):
    TX = {"S001-W01-0pre": 50, "S001-W02-0pre": 4000}                 # the transactions surface: through week 1's activity at 50 s, through week 2's at 4000 s

    def setUp(self):
        self.t = R.step_release_times(GS, GR, extra_steps=["S001-W01-0pre", "S001-W02-0pre"])

    def test_a_surface_covers_a_step_from_the_earliest_horizon_that_reaches_it(self):
        self.assertEqual(R.cover_time(self.TX, "S001-W01-0pre"), 50)
        self.assertEqual(R.cover_time(self.TX, "S001-W01-3sunM"), 4000)     # beyond week 1's horizon: only the later one reaches it
        self.assertIsNone(R.cover_time(self.TX, "S001-W03-0pre"))
        self.assertIsNone(R.cover_time({}, "S001-W01-0pre"))

    def test_a_late_surface_delays_the_item_and_a_missing_one_holds_it(self):
        sec, held = R.item_release_with_surfaces("S001-W01-3sunM", self.t, {"transactions": self.TX})
        self.assertEqual((sec, held), (4000, []))                     # games alone would say 1700
        sec, held = R.item_release_with_surfaces("S001-W01-3sunM", self.t, {"transactions": {}})
        self.assertEqual((sec, held), (None, ["transactions"]))
        late = {"S001-W01-0pre": 9000, "S001-W02-0pre": 9500}
        self.assertEqual(R.item_release_with_surfaces("S001-W01-0pre", self.t, {"transactions": late})[0], 9000)

    def test_an_empty_playoff_week_with_no_later_game_is_covered_by_the_surface_not_by_a_game(self):
        t = R.step_release_times(GS, GR, extra_steps=["S001-W20-0pre"])        # no game in or after week 20
        self.assertEqual(R.item_release_s("S001-W20-0pre", t), 5000)           # games give only the previous floor
        self.assertIsNone(R.item_release_with_surfaces("S001-W20-0pre", t, {"transactions": self.TX})[0])
        tx = dict(self.TX, **{"S001-W20-0pre": 7000})
        self.assertEqual(R.item_release_with_surfaces("S001-W20-0pre", t, {"transactions": tx})[0], 7000)

    def test_a_required_surface_that_the_caller_leaves_out_holds_the_item_and_fails_the_check(self):
        self.assertEqual(R.item_release_with_surfaces("S001-W01-0pre", self.t, {}, required=("transactions",)), (None, ["transactions"]))
        self.assertEqual(R.item_release_with_surfaces("S001-W01-0pre", self.t, {"transactions": self.TX}, required=("transactions",))[0], 50)
        bad = R.check_surfaces([("s1", "S001-W01-0pre")], {}, {"s1": 60}.get, required=("transactions",))
        self.assertEqual([(b[0], b[3]) for b in bad], [("s1", "transactions")])
        self.assertEqual(R.check_surfaces([("s1", "S001-W01-0pre")], {}, {"s1": 60}.get), [])        # (without `required` an absent key is not checked: the caller must name it)

    def test_check_surfaces_flags_an_item_scheduled_before_the_surface_covers_it(self):
        items = [("s1", "S001-W01-0pre"), ("s2", "S001-W02-0pre"), ("s3", "S001-W03-0pre")]
        bad = R.check_surfaces(items, {"transactions": self.TX}, {"s1": 60, "s2": 3000, "s3": None}.get)
        self.assertEqual([(b[0], b[3]) for b in bad], [("s2", "transactions")])       # s3 is held: not a violation
        bad = R.check_surfaces(items, {"transactions": self.TX}, {"s1": 60, "s2": 4000, "s3": 9999}.get)
        self.assertEqual([b[0] for b in bad], ["s3"])                 # scheduled while no horizon reaches its step

    def test_a_delayed_game_in_an_earlier_week_blocks_later_items_even_when_the_surface_is_ready(self):
        gr = dict(GR, a=8000)                                         # week 1's first game is the straggler
        t = R.step_release_times(GS, gr, extra_steps=["S001-W02-0pre"])
        tx = {"S001-W02-0pre": 100}
        sec, _ = R.item_release_with_surfaces("S001-W02-0pre", t, {"transactions": tx})
        self.assertEqual(sec, 8000)


if __name__ == "__main__":
    unittest.main()

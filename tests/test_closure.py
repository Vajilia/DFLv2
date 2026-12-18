"""The closed part of the journal: what no outstanding event can still add to or change (src/dflsite/closure.py)."""
import os
import sys
import unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from dflsite import closure as C  # noqa: E402
from dflsite import journal as J  # noqa: E402
from dflsite import journal_games as JG  # noqa: E402

MAPS = JG.week_maps(os.path.join(ROOT, "data", "season1"))
PLAN = ["offseason_open", "waivers_clear", "week_1", "tour_round_1", "week_2", "week_3", "week_4", "tour_round_2", "break_5", "week_5", "week_6", "week_7", "tour_round_3", "week_8",
        "trade_close", "week_9", "wild_card", "divisional", "conference_championships", "ambassador_bowl", "coronation", "year_close"]


def rows(*steps):
    return [{"n": i + 1, "step": s, "kind": "transaction", "season": 1, "data": {"i": i}} for i, s in enumerate(steps)]


class Closure(unittest.TestCase):
    def test_the_tour_round_keeps_its_week_open_until_it_is_committed(self):
        self.assertEqual(C.closed_below(1, PLAN, 3, MAPS), "S001-W01-0pre")        # week_1 committed, tour_round_1 (also week 1) outstanding
        self.assertEqual(C.closed_below(1, PLAN, 4, MAPS), "S001-W02-0pre")        # now week 1 is closed

    def test_the_closure_never_moves_back_over_the_whole_season(self):
        seen = [C.closed_below(1, PLAN, k, MAPS) for k in range(len(PLAN) + 1)]
        self.assertEqual(seen, sorted(seen))
        self.assertEqual(seen[-1], "S002-W00-0pre")                                 # the season is closed through its end, empty steps included
        self.assertEqual(seen[0], "S001-W00-0pre")                                  # nothing committed: nothing of the season is closed

    def test_an_event_without_a_week_of_its_own_acts_on_the_clock_of_the_events_before_it(self):
        self.assertIsNone(C.event_week("trade_close", MAPS))
        k = PLAN.index("trade_close")
        self.assertEqual(C.closed_below(1, PLAN, k, MAPS), "S001-W09-0pre")        # week_8 (calendar week 9) is the clock; trade_close may still add there
        self.assertEqual(C.closed_below(1, PLAN, k + 1, MAPS), "S001-W10-0pre")

    def test_an_unknown_event_name_is_an_error_not_a_guess(self):
        plan = PLAN[:3] + ["mystery_event"] + PLAN[3:]
        with self.assertRaises(C.ClosureError):
            C.closed_below(1, plan, 3, MAPS)
        with self.assertRaises(C.ClosureError):
            C.closed_below(1, PLAN[:3] + ["week_x"] + PLAN[3:], 3, MAPS)

    def test_a_missing_calendar_entry_is_an_error_even_for_an_event_far_ahead(self):
        num, tour, post = MAPS
        no_tour1 = (num, {k: v for k, v in tour.items() if k != 1}, post)
        with self.assertRaises(C.ClosureError):
            C.closed_below(1, PLAN, 3, no_tour1)                       # the Tour's week 1 entry is gone: the clock must not stand in for it
        no_bowl = (num, tour, {k: v for k, v in post.items() if k != "bowl"})
        with self.assertRaises(C.ClosureError):
            C.closed_below(1, PLAN, 3, no_bowl)
        with self.assertRaises(C.ClosureError):
            C.closed_below(1, PLAN, 3, MAPS, breaks={11, 17})            # break_5 is not a break week in this calendar

    def test_committed_must_be_within_the_plan(self):
        for bad in (-1, len(PLAN) + 1, 1.5, None):
            with self.assertRaises(C.ClosureError):
                C.closed_below(1, PLAN, bad, MAPS)

    def test_only_the_trade_deadline_borrows_the_clock(self):
        self.assertEqual(C.CLOCK_EVENTS, ("trade_close",))

    def test_advance_refuses_a_regression(self):
        self.assertEqual(C.advance(None, "S001-W02-0pre"), "S001-W02-0pre")
        self.assertEqual(C.advance("S001-W02-0pre", "S001-W02-0pre"), "S001-W02-0pre")
        with self.assertRaises(J.JournalError):
            C.advance("S001-W03-0pre", "S001-W02-0pre")

    def test_the_inclusive_horizon_is_the_last_step_before_b_and_never_b(self):
        self.assertEqual(C.inclusive_horizon("S001-W06-0pre"), "S001-W05-7post")
        self.assertEqual(C.inclusive_horizon("S001-W98-0pre"), "S001-W97-7post")          # the Bowl's rings are in, the year close is out
        self.assertEqual(C.inclusive_horizon("S002-W00-0pre"), "S001-W98-7post")          # a finished season is closed through its last step
        self.assertIsNone(C.inclusive_horizon("S001-W00-0pre"))                           # nothing closed yet
        with self.assertRaises(C.ClosureError):
            C.inclusive_horizon("S001-W06-2satN")
        for b in ("S001-W01-0pre", "S001-W02-0pre", "S001-W10-0pre"):
            self.assertLess(C.inclusive_horizon(b), b)

    def test_the_closed_slice_digest_sees_every_kind_of_change(self):
        base = rows("S001-W00-0pre", "S001-W00-0pre", "S001-W01-0pre", "S001-W01-2satN")
        n, d = C.closed_slice_digest(base, "S001-W01-0pre")
        self.assertEqual(n, 2)
        self.assertEqual(C.closed_slice_digest(base[:3] + [dict(base[3], data={"i": 99})], "S001-W01-0pre"), (n, d))          # a change above the line is not the slice's business
        changed = [dict(base[0], data={"i": 7})] + base[1:]                                                                  # a corrected early identity (negative control)
        self.assertNotEqual(C.closed_slice_digest(changed, "S001-W01-0pre")[1], d)
        late = [base[0], dict(base[0], n=2, data={"i": 5}), base[1]] + base[2:]                                              # a late row at an already closed step
        self.assertNotEqual(C.closed_slice_digest(late, "S001-W01-0pre"), (n, d))
        dup = [base[0], base[0]] + base[1:]                                                                                  # a duplicate
        self.assertNotEqual(C.closed_slice_digest(dup, "S001-W01-0pre"), (n, d))
        self.assertNotEqual(C.closed_slice_digest(base[1:], "S001-W01-0pre"), (n, d))                                        # a missing row


if __name__ == "__main__":
    unittest.main()

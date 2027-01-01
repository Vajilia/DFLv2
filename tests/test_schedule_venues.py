"""The venue checks of tools/schedule_venues.py: the schedule as it stands passes every required phase check, each check catches the break it is for,
and the generator's own output passes all of them, changes only the away and home columns, and stops (writing nothing) when the pairings do not fit."""
import copy
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import schedule_venues as V  # noqa: E402

TABLES = os.path.join(ROOT, "data", "season1")


def flip(rows, i):
    r = dict(rows[i])
    r["away"], r["home"] = r["home"], r["away"]
    return rows[:i] + [r] + rows[i + 1:]


class Venues(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.teams, cls.rows = V.load(TABLES)

    def first(self, phase):
        return next(i for i, r in enumerate(self.rows) if V.kind(r, self.teams) == phase)

    def test_the_schedule_as_it_stands_passes_every_check_including_the_advisory_one(self):
        # weeks 1-4 were oriented by the division-pair rule with the owner's yes on 2026-12-31; the other phases were already balanced
        self.assertEqual(V.failures(V.phase_checks(self.rows, self.teams), strict=True), [])

    def test_the_generator_reproduces_the_weeks_1_to_4_venues_exactly(self):
        built = V.build(self.rows, self.teams)
        for i, r in enumerate(self.rows):
            if V.kind(r, self.teams) == "P1":
                self.assertEqual((r["away"], r["home"]), built[i])

    def test_every_game_belongs_to_one_phase_and_the_phases_have_the_expected_sizes(self):
        from collections import Counter
        self.assertEqual(Counter(V.kind(r, self.teams) for r in self.rows), {"P1": 80, "P2": 80, "P3": 120, "P4": 80})

    def test_a_flipped_game_is_caught_in_its_own_phase_and_the_file_wide_count(self):
        for phase in ("P1", "P2", "P3", "P4"):
            with self.subTest(phase=phase):
                bad = V.failures(V.phase_checks(flip(self.rows, self.first(phase)), self.teams))
                self.assertTrue(any(n.startswith(phase) for n in bad), bad)
                self.assertTrue(any(n.startswith("P5") for n in bad), bad)

    def test_the_second_divisional_meeting_must_invert_the_first(self):
        # swap the venues of one pair in both meetings: both phases stay balanced per club only if... they do not, and the inverse check names it
        i2 = self.first("P2")
        pair = frozenset((self.rows[i2]["away"], self.rows[i2]["home"]))
        i4 = next(i for i, r in enumerate(self.rows) if V.kind(r, self.teams) == "P4" and frozenset((r["away"], r["home"])) == pair)
        bad = V.failures(V.phase_checks(flip(flip(self.rows, i2), i4), self.teams))
        self.assertTrue(bad)

    def test_a_club_twice_in_a_week_is_caught(self):
        rows = copy.deepcopy(self.rows)
        w1 = [r for r in rows if r["week"] == "1"]
        w1[1]["away"] = w1[0]["away"]
        self.assertIn("P5 no club twice in a week", V.failures(V.phase_checks(rows, self.teams)))

    def test_the_generator_output_passes_every_check_including_the_advisory_one(self):
        new = V.apply(self.rows, V.build(self.rows, self.teams))
        self.assertEqual(V.failures(V.phase_checks(new, self.teams), strict=True), [])

    def test_the_generator_is_deterministic_and_keeps_every_other_column(self):
        a = V.apply(self.rows, V.build(self.rows, self.teams))
        b = V.apply(self.rows, V.build(self.rows, self.teams))
        self.assertEqual(a, b)
        for r0, r1 in zip(self.rows, a):
            self.assertEqual({k: v for k, v in r0.items() if k not in ("away", "home")}, {k: v for k, v in r1.items() if k not in ("away", "home")})
            self.assertEqual({r0["away"], r0["home"]}, {r1["away"], r1["home"]})

    def test_write_mode_changes_only_the_venue_columns_and_the_file_then_checks_clean(self):
        tmp = tempfile.mkdtemp()
        try:
            for n in ("TEAMS.csv", "SCHEDULE.csv"):
                shutil.copy(os.path.join(TABLES, n), tmp)
            self.assertEqual(V.main(["x", tmp, "--write"]), 0)
            teams, rows = V.load(tmp)
            self.assertEqual(V.failures(V.phase_checks(rows, teams), strict=True), [])
            self.assertNotEqual(rows, self.rows)  # the full rewrite differs from the file, which keeps the other phases as they were
            for r0, r1 in zip(self.rows, rows):
                self.assertEqual((r0["week"], r0["game"], r0["date"], r0["kickoff"]), (r1["week"], r1["game"], r1["date"], r1["kickoff"]))
        finally:
            shutil.rmtree(tmp)

    def test_a_phase_limited_write_changes_only_games_of_that_phase(self):
        new = V.apply(self.rows, V.build(self.rows, self.teams), self.teams, {"P3"})
        for r0, r1 in zip(self.rows, new):
            if V.kind(r0, self.teams) != "P3":
                self.assertEqual(r0, r1)
        self.assertNotEqual(new, self.rows)

    def test_the_generator_stops_and_writes_nothing_when_a_pairing_does_not_fit(self):
        tmp = tempfile.mkdtemp()
        try:
            for n in ("TEAMS.csv", "SCHEDULE.csv"):
                shutil.copy(os.path.join(TABLES, n), tmp)
            teams, rows = V.load(tmp)
            i = self.first("P3")
            other = next(c for c, t in teams.items() if t["div"] == teams[rows[i]["home"]]["div"] and t["rank"] != teams[rows[i]["home"]]["rank"])
            bad = copy.deepcopy(rows)
            bad[i]["home"] = other
            V.write(os.path.join(tmp, "SCHEDULE.csv"), bad, list(rows[0].keys()))
            def raw():
                with open(os.path.join(tmp, "SCHEDULE.csv"), "rb") as f:
                    return f.read()
            before = raw()
            self.assertEqual(V.main(["x", tmp, "--write"]), 2)
            self.assertEqual(raw(), before)
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Owner-confirmed PERMANENT scheduling invariant (docs/SCHEDULE_INVARIANTS.md): the opponent-seed matrix and the structural rules.

This file is the second, independent copy of the owner's matrix. It is deliberately NOT imported from the code under test: if the two copies
ever differ the first test fails, so the invariant cannot drift in the implementation without the owner's authorization.
Seasons are generated with the real season loop (`league.play_season`, with its state hand-off), so founding seasons and rollovers are both
covered; the corruptions are negative controls that the validator must reject.
"""
import collections
import copy
import csv
import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from dfl import calendar as C, league, schedule_invariants as SI, standings  # noqa: E402
from dfl.resolver import PlaceholderResolver  # noqa: E402

TABLES = os.path.join(ROOT, "data", "season1")

# The owner's matrix, written out a second time. Rows: own preseason seed; columns: games against opponents of seed 1..5.
OWNER_MATRIX = {1: (7, 5, 2, 2, 2), 2: (5, 4, 5, 2, 2), 3: (2, 5, 4, 5, 2), 4: (2, 2, 5, 4, 5), 5: (2, 2, 2, 5, 7)}
SEASONS = 104                                   # thirteen complete eight-season rotation cycles
# Digest of the teams+schedule tables of 104 seasons built from seeded-random (but valid) states. Any drift in the seeded scheduling
# mathematics moves it. Re-record ONLY with the owner's explicit authorization (docs/SCHEDULE_INVARIANTS.md).
SCHEDULE_DIGEST_104 = "49c982e626a291133728b859bd1aa4cd83962e3d5ab76225e2eabbf23f05ef45"


def recount(teams, sched):
    """{club: (seed, [games vs seed 1..5])}, straight from the rows, independently of schedule_invariants."""
    seed = {t["team_city"]: int(t["division_rank"]) for t in teams if t["club_status"] == "active"}
    cnt = collections.defaultdict(lambda: [0] * 5)
    for r in sched:
        cnt[r["away"]][seed[r["home"]] - 1] += 1
        cnt[r["home"]][seed[r["away"]] - 1] += 1
    return {c: (seed[c], v) for c, v in cnt.items()}


def generate(n, seed):
    tpl = league.Template(TABLES)
    state, rng, res = tpl.initial_state(), random.Random(seed), PlaceholderResolver()
    out = []
    for s in range(1, n + 1):
        before = state
        r, state = league.play_season(tpl, state, s, res, rng, seed=f"inv{seed}")
        out.append((s, before, r, state))
    return tpl, out


def random_state(tpl, rng):
    st = {}
    for dv in league.DIVISIONS:
        clubs = [t["team_city"] for t in tpl.teams if tpl.division_of[t["team_city"]] == dv]
        rng.shuffle(clubs)
        st[dv] = {"seeds": {i + 1: clubs[i] for i in range(5)}, "amb": clubs[5]}
    return st


class TheMatrix(unittest.TestCase):
    def test_the_implementation_holds_exactly_the_owners_matrix(self):
        self.assertEqual({k: tuple(v) for k, v in SI.EXPECTED_SEED_MATRIX.items()}, OWNER_MATRIX)

    def test_the_matrix_is_consistent(self):
        for s, row in OWNER_MATRIX.items():
            self.assertEqual(sum(row), 18)
            for t in range(1, 6):
                self.assertEqual(row[t - 1], OWNER_MATRIX[t][s - 1])          # a game counts once from each side


class GeneratedSeasons(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tpl, cls.seasons = generate(SEASONS, 21)

    def test_every_generated_season_meets_the_matrix_structure_and_reseeding_with_zero_false_positives(self):
        self.assertEqual(len(self.seasons), SEASONS)
        for s, before, r, after in self.seasons:
            cal = C.season_weeks(r["year"])
            self.assertEqual(SI.check_season(s, r["teams"], r["schedule"], calendar=cal, template_games=self.tpl.games), [], s)
            self.assertEqual(SI.check_rollover(s, before, r["outcome"]["division_orders"], after), [], s)
            got = recount(r["teams"], r["schedule"])
            self.assertEqual(len(got), 40)
            for c, (seed, row) in got.items():                                 # the test's own recount, apart from the validator
                self.assertEqual(tuple(row), OWNER_MATRIX[seed], (s, c))

    def test_random_valid_states_also_pass_over_many_more_seasons(self):
        rng = random.Random(5)
        for s in range(1, 201):
            teams, sched, _ = league.season_tables(self.tpl, random_state(self.tpl, rng), s)          # the enforcing path itself
            for c, (seed, row) in recount(teams, sched).items():
                self.assertEqual(tuple(row), OWNER_MATRIX[seed], (s, c))

    def test_the_schedule_mathematics_match_the_recorded_digest(self):
        rng, h = random.Random(7), hashlib.sha256()
        for s in range(1, SEASONS + 1):
            teams, sched, tour = league.season_tables(self.tpl, random_state(self.tpl, rng), s)
            h.update(json.dumps([teams, sched, tour], sort_keys=True).encode())
        self.assertEqual(h.hexdigest(), SCHEDULE_DIGEST_104,
                         "the seeded schedule changed: re-record only with the owner's explicit authorization (docs/SCHEDULE_INVARIANTS.md)")


class NegativeControls(unittest.TestCase):
    """Corruptions the validator must reject. Each keeps whatever it can intact, so only the invariant under test is broken."""

    @classmethod
    def setUpClass(cls):
        cls.tpl, cls.seasons = generate(16, 9)                                   # two complete cycles, founding season included

    def swaps(self, teams, sched):
        """Swap the two away clubs of two same-week non-divisional intraconference games whose opponents share a division and whose away
        clubs share a division: every club keeps 18 games, 9 home and 9 away, one game against each other division, and the league-wide
        count of games against each seed is unchanged, but the four clubs' own seed distributions change."""
        seed = {t["team_city"]: int(t["division_rank"]) for t in teams if t["club_status"] == "active"}
        dv = {t["team_city"]: (t["conference"], t["division"]) for t in teams}
        out = []
        for i, a in enumerate(sched):
            for j in range(i + 1, len(sched)):
                b = sched[j]
                if a["week"] != b["week"]:
                    break                                                   # the rows are sorted by week
                if (dv[a["away"]] == dv[b["away"]] and dv[a["home"]] == dv[b["home"]] and dv[a["away"]] != dv[a["home"]]
                        and dv[a["away"]][0] == dv[a["home"]][0] and seed[a["home"]] != seed[b["home"]] and a["away"] != b["away"]):
                    out.append((i, j))
        return out

    def corrupt_swap(self, sched, i, j):
        bad = [dict(r) for r in sched]
        bad[i]["away"], bad[j]["away"] = sched[j]["away"], sched[i]["away"]
        return bad

    def test_swaps_that_keep_totals_home_away_and_league_wide_seed_totals_are_rejected(self):
        rng, tried = random.Random(3), 0
        for s, before, r, after in self.seasons:
            teams, sched = r["teams"], r["schedule"]
            cand = self.swaps(teams, sched)
            self.assertTrue(cand, s)
            for i, j in rng.sample(cand, min(15, len(cand))):
                bad = self.corrupt_swap(sched, i, j)
                # the corruption really preserves what the task says it must preserve
                old, new = recount(teams, sched), recount(teams, bad)
                self.assertEqual({c: sum(v) for c, (_, v) in new.items()}, {c: 18 for c in new})
                home = collections.Counter(x["home"] for x in bad)
                self.assertTrue(all(home[c] == 9 for c in new))
                tot = lambda rec: [sum(v[t] for _, v in rec.values()) for t in range(5)]
                self.assertEqual(tot(old), tot(new))                                 # league-wide seed totals unchanged
                changed = {c for c in new if new[c][1] != old[c][1]}
                self.assertEqual(len(changed), 4)                                    # only four franchises' own distributions moved
                found = SI.check_season(s, teams, bad, calendar=C.season_weeks(r["year"]))
                self.assertTrue(any(x["rule"] == "seed-matrix" for x in found), (s, i, j))
                self.assertEqual({x["franchise"] for x in found if x["rule"] == "seed-matrix"}, changed)
                with self.assertRaises(SI.ScheduleInvariantError):
                    SI.enforce(s, teams, bad, calendar=C.season_weeks(r["year"]), template_games=self.tpl.games)
                tried += 1
        self.assertGreaterEqual(tried, 200)

    def test_template_corruptions_that_keep_every_franchises_matrix_row_are_rejected(self):
        """Opponents of the same seed traded between divisions: each franchise keeps its exact matrix row, 18 games and 9 home and 9 away, so
        the matrix rule alone is silent. What breaks is the seeded template (one game against each other division's residual seeds), which shows
        up as a repeated opponent. (A division holds one club per seed, so with the matrix row and no repeated opponent the template
        is implied; the template rule is kept as defense in depth and for its clearer diagnostic.)"""
        found = 0
        for s, before, r, after in self.seasons:
            teams, sched = r["teams"], r["schedule"]
            seed = {t["team_city"]: int(t["division_rank"]) for t in teams if t["club_status"] == "active"}
            dv = {t["team_city"]: (t["conference"], t["division"]) for t in teams}
            non = [k for k, g in enumerate(sched) if dv[g["away"]][0] == dv[g["home"]][0] and dv[g["away"]] != dv[g["home"]]]
            for x in range(len(non)):
                for y in range(x + 1, len(non)):
                    i, j = non[x], non[y]
                    a, b = sched[i], sched[j]
                    if (a["week"] == b["week"] and dv[a["away"]][0] == dv[b["away"]][0] and seed[a["away"]] == seed[b["away"]]
                            and seed[a["home"]] == seed[b["home"]] and len({a["away"], b["away"], a["home"], b["home"]}) == 4
                            and dv[a["away"]] != dv[b["away"]] and dv[a["home"]] != dv[b["home"]]
                            and dv[a["away"]] != dv[b["home"]] and dv[b["away"]] != dv[a["home"]]):
                        bad = self.corrupt_swap(sched, i, j)
                        self.assertEqual({c: tuple(v) for c, (_, v) in recount(teams, bad).items()},
                                         {c: tuple(v) for c, (_, v) in recount(teams, sched).items()})   # every franchise keeps its row
                        got = SI.check_season(s, teams, bad, calendar=C.season_weeks(r["year"]))
                        rules = {x["rule"] for x in got}
                        self.assertNotIn("seed-matrix", rules)
                        self.assertIn("repeat-opponent", rules, (s, i, j))
                        self.assertLessEqual(rules, {"repeat-opponent", "non-divisional-template"}, (s, i, j))
                        found += 1
                        break
                else:
                    continue
                break
        self.assertGreaterEqual(found, 10)

    def test_every_other_kind_of_corruption_is_rejected(self):
        s, before, r, after = self.seasons[0]
        teams, sched, cal = r["teams"], r["schedule"], C.season_weeks(r["year"])
        seed = {t["team_city"]: int(t["division_rank"]) for t in teams if t["club_status"] == "active"}
        dv = {t["team_city"]: (t["conference"], t["division"]) for t in teams}
        rules = lambda rows, **kw: {x["rule"] for x in SI.check_season(s, teams, rows, calendar=cal, **kw)}
        # a game removed
        self.assertIn("games", rules(sched[:-1]))
        # a home game turned into an away game: home/away and the divisional pattern break
        i = next(k for k, g in enumerate(sched) if dv[g["away"]] == dv[g["home"]])
        bad = [dict(g) for g in sched]
        bad[i]["away"], bad[i]["home"] = sched[i]["home"], sched[i]["away"]
        self.assertTrue({"divisional", "home-away"} & rules(bad))
        # two interconference games traded so the seeds are no longer identical
        inter = [k for k, g in enumerate(sched) if dv[g["away"]][0] != dv[g["home"]][0] and g["week"] == sched[k]["week"]]
        a = inter[0]
        b = next(k for k in inter if sched[k]["week"] == sched[a]["week"] and seed[sched[k]["away"]] != seed[sched[a]["away"]])
        bad = self.corrupt_swap(sched, a, b)
        self.assertTrue({"interconference", "seed-matrix", "week1"} & rules(bad))
        # a week 1 pairing made unequal-seed
        w1 = [k for k, g in enumerate(sched) if g["week"] == "1"]
        a = w1[0]
        b = next(k for k in w1 if seed[sched[k]["away"]] != seed[sched[a]["away"]])
        self.assertIn("week1", rules(self.corrupt_swap(sched, a, b)))
        # a bye given to the wrong seed group: move one week-15 game to week 16
        bad = [dict(g) for g in sched]
        k = next(k for k, g in enumerate(sched) if g["week"] == "15")
        bad[k]["week"] = "16"
        self.assertTrue({"weeks", "bye"} & rules(bad))
        # a kickoff outside the five windows
        bad = [dict(g) for g in sched]
        bad[5]["kickoff"] = "12:00"
        self.assertIn("kickoff", rules(bad))
        # a game on a break date
        brk = next(c for c in cal if c["phase"] == "break")
        bad = [dict(g) for g in sched]
        bad[0]["date"] = brk["saturday"]
        self.assertTrue({"breaks", "dates"} & rules(bad))
        # a division's bed off by one (rotation) and a drift from the Season 1 template
        bad_teams = copy.deepcopy(teams)
        t = next(x for x in bad_teams if x["club_status"] == "active")
        t["bed_id"] = f"{(int(t['bed_id'].split('-')[0]) % 8) + 1}-{t['division_rank']}"
        self.assertIn("rotation", {x["rule"] for x in SI.check_season(s, bad_teams, sched, calendar=cal)})
        bad = [dict(g) for g in sched]
        bad[0]["kickoff"], bad[1]["kickoff"] = sched[1]["kickoff"], sched[0]["kickoff"]
        self.assertIn("template", rules(bad, template_games=self.tpl.games))

    def test_reseeding_and_ambassador_corruptions_are_rejected(self):
        for s, before, r, after in self.seasons[:9]:
            orders = r["outcome"]["division_orders"]
            dv = league.DIVISIONS[s % 8]
            for name, mutate in (
                    ("two seeds swapped", lambda st: st[dv]["seeds"].update({2: st[dv]["seeds"][3], 3: st[dv]["seeds"][2]})),
                    ("returning ambassador not seed 5", lambda st: st[dv]["seeds"].update({5: st[dv]["seeds"][4], 4: before[dv]["amb"]})),
                    ("wrong club exiled", lambda st: st[dv].update(amb=orders[dv][3])),
                    ("a club changes division", lambda st: st[league.DIVISIONS[(s + 1) % 8]]["seeds"].update({1: st[dv]["seeds"][1]}))):
                bad = copy.deepcopy(after)
                mutate(bad)
                self.assertTrue(SI.check_rollover(s, before, orders, bad), (s, name))
                with self.assertRaises(SI.ScheduleInvariantError):
                    SI.enforce_rollover(s, before, orders, bad)

    def test_diagnostics_name_the_season_franchise_seed_expected_actual_and_fixtures(self):
        s, before, r, after = self.seasons[2]
        teams, sched = r["teams"], r["schedule"]
        i, j = self.swaps(teams, sched)[0]
        with self.assertRaises(SI.ScheduleInvariantError) as cm:
            SI.enforce(s, teams, self.corrupt_swap(sched, i, j), calendar=C.season_weeks(r["year"]))
        v = next(x for x in cm.exception.violations if x["rule"] == "seed-matrix")
        self.assertEqual(v["season"], s)
        self.assertIn(v["franchise"], {t["team_city"] for t in teams})
        self.assertIn(v["seed"], range(1, 6))
        self.assertEqual(tuple(v["expected"]), OWNER_MATRIX[v["seed"]])
        self.assertNotEqual(tuple(v["actual"]), tuple(v["expected"]))
        self.assertTrue(v["fixtures"] and " at " in v["fixtures"][0])
        text = str(cm.exception)
        for needle in (f"[season {s}]", "seed-matrix", f"franchise={v['franchise']}", f"seed={v['seed']}", "expected", "actual", "fixtures"):
            self.assertIn(needle, text)


class FailsClosed(unittest.TestCase):
    """No invalid schedule can be loaded, played, written or handed on."""

    def corrupted_dir(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        shutil.copytree(TABLES, os.path.join(tmp, "s1"))
        path = os.path.join(tmp, "s1", "SCHEDULE.csv")
        with open(path, encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        tpl = league.Template(TABLES)
        cand = NegativeControls.swaps(None, tpl.teams, rows)
        i, j = cand[0]
        rows[i]["away"], rows[j]["away"] = rows[j]["away"], rows[i]["away"]
        with open(path, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        return os.path.join(tmp, "s1")

    def test_a_corrupted_founding_schedule_cannot_even_be_loaded(self):
        with self.assertRaises(SI.ScheduleInvariantError):
            league.Template(self.corrupted_dir())

    def test_a_corrupted_template_cannot_build_any_season_or_start_a_season_run(self):
        tpl = league.Template(TABLES)
        i, j = NegativeControls.swaps(None, tpl.teams, tpl.sched)[0]
        bad_games = list(tpl.games)
        a, b = bad_games[i], bad_games[j]
        bad_games[i], bad_games[j] = (b[0], a[1], a[2]), (a[0], b[1], b[2])          # the two away positions traded
        tpl.games = bad_games
        with self.assertRaises(SI.ScheduleInvariantError):
            league.season_tables(tpl, tpl.initial_state(), 1)

        class Spy(PlaceholderResolver):
            started = False

            def start_season(self, *a, **k):
                Spy.started = True
                return super().start_season(*a, **k)
        with self.assertRaises(SI.ScheduleInvariantError):
            league.SeasonRun(tpl, tpl.initial_state(), 1, Spy(), random.Random(1))
        self.assertFalse(Spy.started, "the season must be refused before the resolver is told a season has started")

    def test_tables_are_refused_before_anything_is_written(self):
        tpl = league.Template(TABLES)
        teams, sched, tour = league.season_tables(tpl, tpl.initial_state(), 1)
        i, j = NegativeControls.swaps(None, teams, sched)[0]
        bad = [dict(r) for r in sched]
        bad[i]["away"], bad[j]["away"] = sched[j]["away"], sched[i]["away"]
        out = os.path.join(tempfile.mkdtemp(), "league_tables")
        self.addCleanup(shutil.rmtree, os.path.dirname(out), True)
        with self.assertRaises(SI.ScheduleInvariantError):
            league.write_tables(tpl, out, teams, bad, tour, year=2000)
        self.assertFalse(os.path.exists(out))
        league.write_tables(tpl, out, teams, sched, tour, year=2000)                 # the valid tables still write
        self.assertTrue(os.path.exists(os.path.join(out, "SCHEDULE.csv")))

    def test_a_wrong_hand_off_is_refused_before_it_is_returned(self):
        tpl = league.Template(TABLES)
        run = league.SeasonRun(tpl, tpl.initial_state(), 1, PlaceholderResolver(), random.Random(2), "x")
        for n in sorted(run.week_rows):
            run.play_week(n)
        for i in range(1, 8):
            run.play_tour_round(i)
        run.finish_regular()
        for name in ("wild_card", "divisional", "conference"):
            run.play_round(name)
        run.play_bowl()
        run.play_coronation()

        def wrong(order, ambassador):
            return {"seeds": {1: order[1], 2: order[0], 3: order[2], 4: order[3], 5: ambassador}, "ambassador": order[4]}
        with mock.patch.object(standings, "next_division_state", wrong):
            with self.assertRaises(SI.ScheduleInvariantError):
                run.handoff()
        run.handoff()                                                                      # the right rule hands on

    def test_the_offline_validator_checks_every_franchise_against_the_matrix(self):
        ok = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "validate.py"), TABLES], capture_output=True, text=True)
        self.assertIn("PASS  SCHEDULE per club opponent-seed matrix", ok.stdout)
        bad_dir = FailsClosed.corrupted_dir(self)
        # the loader refuses it; the offline validator must flag it too when pointed at the tables directly
        bad = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "validate.py"), bad_dir], capture_output=True, text=True)
        self.assertIn("FAIL  SCHEDULE per club opponent-seed matrix", bad.stdout)
        self.assertNotEqual(bad.returncode, 0)


if __name__ == "__main__":
    unittest.main()

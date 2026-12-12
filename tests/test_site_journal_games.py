"""Game rows in the public journal (src/dflsite/journal_games.py): kickoff groups, week mapping, step order, public-only content, isolation."""
import copy
import gzip
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from dflsite import journal as J  # noqa: E402
from dflsite import journal_games as G  # noqa: E402

with gzip.open(os.path.join(ROOT, "tests", "fixtures", "stats_v1", "games.json.gz")) as _f:
    GAMES = json.loads(_f.read())
DATA = os.path.join(ROOT, "data", "season1")
MAPS = G.week_maps(DATA)
NAMES = sorted({g[s] for g in GAMES for s in ("home", "away")})
TEAMS = {n: {"abbr": "T%02d" % i, "name": n + " Test", "colors": ["#111111"]} for i, n in enumerate(NAMES)}
IDENT = {int(pid): {"name": "Player %s" % pid, "pos": "QB"} for g in GAMES for pid in g["players"]}


def journal(games=GAMES):
    return G.from_archive_games(games, TEAMS, IDENT, MAPS)


class Slots(unittest.TestCase):
    def test_kickoff_groups(self):
        cases = [("2000-07-01", "13:00", "1satA"), ("2000-07-01", "17:30", "2satN"), ("2000-07-02", "10:00", "3sunM"),
                 ("2000-07-02", "13:00", "4sunA"), ("2000-07-02", "17:30", "5sunE"), ("2000-07-03", "17:30", "6mon")]
        for d, k, want in cases:
            self.assertEqual(G.slot_of(d, k), want)

    def test_midweek_is_unmapped(self):
        with self.assertRaises(G.UnmappedGame):
            G.slot_of("2000-07-05", "17:30")

    def test_postseason_is_unmapped_not_guessed(self):
        rec = dict(GAMES[0], kind="playoff", gid="S001/po:r1:g01")
        with self.assertRaises(G.UnmappedGame):
            G.step_of(rec, MAPS)


    def test_postseason_rounds_take_their_weeks_from_the_calendar_notes(self):
        base = dict(GAMES[0], season=1, date="2000-12-03", kickoff=None)
        want = {"S001/po:Eastern:wild_card:s6v3": ("playoff", 23), "S001/po:Western:divisional:s3v2": ("playoff", 24), "S001/po:Eastern:conference:s5v3": ("playoff", 25),
                "S001/bowl": ("bowl", 26), "S001/coronation": ("coronation", 27)}
        for gid, (kind, week) in want.items():
            rec = dict(base, kind=kind, gid=gid)
            self.assertEqual(G.step_of(rec, MAPS), "S001-W%02d-4sunA" % week)

    def test_postseason_game_with_a_kickoff_uses_its_kickoff_group(self):
        rec = dict(GAMES[0], season=1, date="2000-12-24", kickoff="12:00", kind="bowl", gid="S001/bowl")
        self.assertEqual(G.step_of(rec, MAPS), "S001-W26-4sunA")
        rec = dict(rec, kickoff="18:00")
        self.assertEqual(G.step_of(rec, MAPS), "S001-W26-5sunE")


class Rows(unittest.TestCase):
    def test_one_row_per_game_in_step_order(self):
        rows = journal().rows
        self.assertEqual(len(rows), len(GAMES))
        steps = [r["step"] for r in rows]
        self.assertEqual(steps, sorted(steps))
        self.assertTrue(all(r["kind"] == "game" for r in rows))

    def test_steps_use_the_calendar_week(self):
        steps = {r["data"]["gid"]: r["step"] for r in journal().rows}
        self.assertEqual(steps["S001/reg:w01:g01"], J.step_id(1, 1, "2satN"))
        self.assertEqual(steps["S001/reg:w01:g04"], J.step_id(1, 1, "3sunM"))
        self.assertEqual(steps["S002/reg:w01:g16"], J.step_id(2, 1, "4sunA"))

    def test_rows_hold_only_the_public_box_score(self):
        for r in journal().rows:
            want = J.DATA_KEYS["game"] if r["data"]["game_kind"] in ("playoff", "bowl", "coronation") else J.DATA_KEYS["game"] - {"round"}
            self.assertEqual(set(r["data"]), want)
            self.assertEqual(r["data"]["box"]["gid"], r["data"]["box"]["gid"])
            self.assertNotIn("traces", json.dumps(r["data"]))

    def test_deterministic(self):
        self.assertEqual(journal().digest(), journal().digest())
        self.assertEqual(journal(list(reversed(GAMES))).digest(), journal().digest())


class Rounds(unittest.TestCase):
    def test_round_is_read_from_the_game_id(self):
        for gid, kind, want in (("S001/po:Eastern:wild_card:s6v3", "playoff", "wild_card"), ("S002/po:West:conference:s1v2", "playoff", "conference"),
                                ("S001/bowl", "bowl", "bowl"), ("S001/coronation", "coronation", "coronation"), ("S001/reg:w01:g01", "regular", None), ("S001/tour:r1:g01", "tour", None)):
            self.assertEqual(G.round_of({"gid": gid, "kind": kind}), want)


class Isolation(unittest.TestCase):
    def test_a_later_game_does_not_change_the_horizon_before_it(self):
        full = journal()
        altered = copy.deepcopy(GAMES)
        for g in altered:
            if g["gid"] == "S002/reg:w01:g16":
                g["score"] = [[99, 0]] + g["score"][1:] if g["score"] else g["score"]
        other = journal(altered)
        cut = J.step_id(2, 1, "3sunM")
        self.assertEqual(full.upto(cut), other.upto(cut))


if __name__ == "__main__":
    unittest.main()

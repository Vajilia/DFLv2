"""tools/century_check.py on a tiny synthetic archive: a clean one passes, and each injected inconsistency is found."""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import century_check as C  # noqa: E402


def team(points, td=0, fg=0, pat=0, two=0, saf=0, **kw):
    d = dict(points=points, td=td, fg_made=fg, pat_made=pat, two_made=two, safeties=saf, plays=60, pass_yds=100, rush_yds=50, comp=10, pass_att=20, rush_att=20, sacks=1, ints=1)
    d.update(kw)
    return d


def game(gid, season, seq, date, kind="regular", mutate=None):
    rec = {"gid": gid, "season": season, "kind": kind, "home": "H", "away": "A", "date": date, "engine": "play", "neutral": False, "tie": False, "winner": "H", "score": [31, 17],
           "stats": [team(31, td=4, fg=1, pat=4), team(17, td=2, fg=1, pat=2)],
           "players": {"1": {"pass_yds": 200, "rush_yds": 100, "comp": 20, "att": 40, "car": 40, "sack": 2, "int": 2, "fg_made": 2, "rec": 20}}}
    if mutate:
        mutate(rec)
    return (gid, season, seq, kind, zlib.compress(json.dumps(rec).encode()), 0)


def archive(games):
    path = os.path.join(tempfile.mkdtemp(), "a.archive")
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE games (game_id TEXT PRIMARY KEY, season INTEGER, seq INTEGER, kind TEXT, payload BLOB, n_traces INTEGER)")
    db.execute("CREATE TABLE traces (game_id TEXT, play_i INTEGER, payload BLOB)")
    db.executemany("INSERT INTO games VALUES (?,?,?,?,?,?)", games)
    db.commit()
    db.close()
    return path


def run(games):
    out = os.path.join(tempfile.mkdtemp(), "r.json")
    C.main(["--archive", archive(games), "--out", out])
    return json.load(open(out))


class Check(unittest.TestCase):
    def base(self):
        return [game(f"S00{s}/reg:w01:g0{g}", s, 10 * s + g, f"200{s}-09-0{g}") for s in (1, 2) for g in (1, 2)]

    def setUp(self):
        sys.stdout = open(os.devnull, "w")
        self.addCleanup(lambda: setattr(sys, "stdout", sys.__stdout__))

    def test_clean_passes(self):
        self.assertTrue(run(self.base())["ok"])

    def test_injected_defects_are_found(self):
        def bad(f):
            return lambda r: f(r)
        cases = {
            "score_vs_team_points": lambda r: r.__setitem__("score", [30, 17]),
            "points_rule": lambda r: r["stats"][0].update(td=3),
            "winner": lambda r: r.__setitem__("winner", "A"),
            "player_lines_vs_team": lambda r: r["players"]["1"].update(pass_yds=201),
        }
        for key, f in cases.items():
            g = self.base()
            g[1] = game("S001/reg:w01:g02", 1, 12, "2001-09-02", mutate=f)
            rep = run(g)
            self.assertIn(key, rep["problems"], key)
            self.assertFalse(rep["ok"])
        g = self.base()
        g[1] = game("S001/reg:w01:g02", 1, 12, "2001-08-01")
        self.assertIn("date_back", run(g)["problems"])
        g = self.base()[:2] + [game("S003/reg:w01:g01", 3, 31, "2003-09-01")]
        self.assertIn("season_gap", run(g)["problems"])




class Trend(unittest.TestCase):
    def test_a_league_that_settled_shows_a_whole_slope_and_a_flat_second_half(self):
        import century_check as C
        v = [100 + min(i, 20) * 0.1 for i in range(48)]
        t = C.trend(v)
        self.assertGreater(t["whole"]["slope_per_season"], 0.02)
        self.assertEqual(t["second_half"]["slope_per_season"], 0.0)
        self.assertEqual(len(t["blocks_of_5"]), 10)

    def test_a_series_that_keeps_moving_shows_it_in_the_second_half(self):
        import century_check as C
        t = C.trend([100 + i * 0.05 for i in range(48)])
        self.assertAlmostEqual(t["second_half"]["slope_per_season"], 0.05, places=4)


if __name__ == "__main__":
    unittest.main()

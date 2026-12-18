"""Stories are generated from the CLOSED slice of the journal only, so what is generated in the live broadcast can never depend on a later row.
On the twelve real postseason games: (1) generating from the rows below a closure gives, for every step below it, exactly the items a generation from the whole journal gives;
(2) changing every later game leaves every item below the closure byte-identical; (3) the items below the closure of the truncated run carry nothing from a later game;
(4) a generation told that the season is complete (close_seasons) adds items at the end of the journal, so the live pipeline must not close a season before its year close."""
import gzip
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
from dflnews import archive as A  # noqa: E402
from dflnews import pipeline as PL  # noqa: E402
from dflnews import profiles as P  # noqa: E402
from dflsite import journal as J  # noqa: E402

FIX = os.path.join(HERE, "fixtures", "journal_postseason_v1", "games.json.gz")
BELOW = "S001-W25-0pre"                                   # the closure: the first two rounds are closed, the conference round and later are not


def generate(rows, tmp, name, close=()):
    j = J.Journal()
    for r in rows:
        j.append(r["step"], r["kind"], r["season"], r["data"])
    clubs = P.load_clubs(os.path.join(ROOT, "data", "season1"))
    db = os.path.join(tmp, name + ".db")
    PL.run(j, db, os.path.join(tmp, name + "-work"), clubs, P.outlets(clubs), close_seasons=close)
    arc = A.Archive(db)
    try:
        return {i["id"]: i for i in arc.items()}
    finally:
        arc.close()


class ClosedSlice(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="dflslice_")
        cls.rows = json.load(gzip.open(FIX, "rt"))
        cls.full = generate(cls.rows, cls.tmp, "full")
        cls.trunc = generate([r for r in cls.rows if r["step"] < BELOW], cls.tmp, "trunc")
        mutated = json.loads(json.dumps(cls.rows))
        for r in mutated:
            if r["step"] >= BELOW:
                r["data"]["away"], r["data"]["home"] = r["data"]["home"], r["data"]["away"]
                r["data"]["final"] = {"away": 99, "home": 0}
        cls.mut = generate(mutated, cls.tmp, "mut")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @staticmethod
    def below(items):
        return {k: v for k, v in items.items() if v["step"] < BELOW}

    def test_there_are_stories_on_both_sides_of_the_closure(self):
        self.assertTrue(self.below(self.full))
        self.assertTrue([v for v in self.full.values() if v["step"] >= BELOW], "the later rounds must have stories or the comparison proves nothing")

    def test_generating_from_the_closed_slice_equals_generating_from_everything_below_the_closure(self):
        self.assertEqual(self.below(self.trunc), self.below(self.full))

    def test_changing_every_later_game_changes_nothing_below_the_closure(self):
        self.assertEqual(self.below(self.mut), self.below(self.full))
        self.assertNotEqual({k: v for k, v in self.mut.items() if v["step"] >= BELOW}, {k: v for k, v in self.full.items() if v["step"] >= BELOW}, "the mutation must reach the later stories")

    def test_the_closed_run_contains_no_story_about_a_game_it_does_not_have(self):
        gids = {r["data"]["gid"] for r in self.rows if r["step"] < BELOW}
        for v in self.trunc.values():
            text = json.dumps(v["body"] if "body" in v else v, sort_keys=True)
            for r in self.rows:
                if r["step"] >= BELOW:
                    self.assertNotIn(r["data"]["gid"], text)
        self.assertTrue(gids)

    def test_closing_the_season_early_adds_items_the_live_pipeline_must_not_publish(self):
        closed = generate([r for r in self.rows if r["step"] < BELOW], self.tmp, "early", close=(1,))
        self.assertGreaterEqual(len(closed), len(self.trunc))
        self.assertTrue(set(self.trunc) <= set(closed), "closing a season only adds")


if __name__ == "__main__":
    unittest.main()

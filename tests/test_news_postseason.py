"""Postseason stories (src/dflnews) on real postseason games: the twelve postseason box scores of season 1 of a disposable play-level league (fixtures/journal_postseason_v1).
Each recap names the round and says only what the round settled, every such claim traces to the game row, and the Bowl's All-Star sides keep their names."""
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
from dflnews import engine as E  # noqa: E402
from dflnews import pipeline as PL  # noqa: E402
from dflnews import profiles as P  # noqa: E402
from dflsite import journal as J  # noqa: E402

FIX = os.path.join(HERE, "fixtures", "journal_postseason_v1", "games.json.gz")
TMP = tempfile.mkdtemp(prefix="dflpost_")
ITEMS, GAMES = [], {}


def setUpModule():
    rows = json.load(gzip.open(FIX, "rt"))
    j = J.Journal()
    for r in rows:
        j.append(r["step"], r["kind"], r["season"], r["data"])
    for r in j.rows:
        GAMES[r["data"]["gid"]] = r["data"]
    clubs = P.load_clubs(os.path.join(ROOT, "data", "season1"))
    PL.run(j, os.path.join(TMP, "n.db"), os.path.join(TMP, "work"), clubs, P.outlets(clubs), close_seasons=())
    arc = A.Archive(os.path.join(TMP, "n.db"))
    ITEMS.extend(arc.items())
    arc.close()


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def recaps():
    return [i for i in ITEMS if i["kind"] == "recap"]


class Postseason(unittest.TestCase):
    def test_every_game_has_a_league_recap_naming_its_round(self):
        league = {i["subject"]["gid"]: i for i in recaps() if i["outlet"] == "league"}
        self.assertEqual(set(league), set(GAMES))
        for gid, it in league.items():
            self.assertIn(E.ROUND_LABEL[GAMES[gid]["round"]], it["text"], gid)

    def test_what_the_round_settled(self):
        for it in recaps():
            d = GAMES[it["subject"]["gid"]]
            if d["round"] == "coronation":
                self.assertIn("Diamond Coronation champions", it["text"])
            elif d["round"] == "bowl":
                self.assertNotIn("eliminated", it["text"])
                self.assertNotIn("champions", it["text"])
            else:
                self.assertIn("eliminated", it["text"])

    def test_round_claims_trace_to_the_game_row(self):
        n = 0
        for it in recaps():
            d = GAMES[it["subject"]["gid"]]
            for c in it["claims"]:
                for s in c.get("src", []):
                    if s["t"] == "game":
                        n += 1
                        self.assertEqual(c["vals"][0], d[s["path"]])
        self.assertGreater(n, 12)

    def test_no_regular_season_wording_about_records(self):
        for it in recaps():
            self.assertNotIn("improved to", it["text"])
            self.assertNotIn("fell to", it["text"])

    def test_the_bowl_keeps_its_all_star_names(self):
        bowl = [i for i in recaps() if i["subject"]["gid"].endswith("/bowl") and i["outlet"] == "league"][0]
        d = GAMES[bowl["subject"]["gid"]]
        self.assertIn("All-Stars", d["home"])
        self.assertIn(d["home"], bowl["text"])
        self.assertIn(d["away"], bowl["text"])
        self.assertNotIn("None", bowl["text"])

    def test_postseason_weeks_are_reviewed(self):
        weekly = [i for i in ITEMS if i["kind"] == "weekly"]
        self.assertEqual({i["week"] for i in weekly if i["outlet"] == "league"}, {23, 24, 25, 26, 27})
        for it in weekly:
            self.assertNotIn("lead the division", it["text"])
            for c in it["claims"]:
                self.assertEqual(c["src"][0]["t"], "game")
                self.assertEqual(c["vals"][0], GAMES[c["src"][0]["gid"]]["round"])
                self.assertEqual(c["vals"][1:], [GAMES[c["src"][0]["gid"]]["final"][s] for s in ("home", "away")] if GAMES[c["src"][0]["gid"]]["final"]["home"] > GAMES[c["src"][0]["gid"]]["final"]["away"] else [GAMES[c["src"][0]["gid"]]["final"][s] for s in ("away", "home")])
        self.assertFalse([i for i in ITEMS if i["kind"] == "prediction"])


if __name__ == "__main__":
    unittest.main()

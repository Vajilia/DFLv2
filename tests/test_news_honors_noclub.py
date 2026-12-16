"""Honors stories when a recipient is recorded with no club (found by the narrative run on a real 35-season league; synthetic leagues never had such rows).
Every club desk and the league desk must write without error, say only what the rows say, and club desks must not mention unclubbed recipients."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
from dflnews import engine as E  # noqa: E402
from dflnews import profiles as P  # noqa: E402

CLUBS = P.load_clubs(os.path.join(ROOT, "data", "season1"))
OUTLETS = P.outlets(CLUBS)
A, B = sorted(CLUBS)[:2]


class Reader:
    def __init__(self, recipients, award="tiara"):
        self.rows = [{"season": 3, "step": "S003-W98-7post", "kind": "award", "data": {"year": 2003, "award": award, "recipients": recipients}}]

    def awards(self):
        return list(self.rows)


def run(recipients, award="tiara"):
    out = {}
    for o in OUTLETS:
        its = E.honors(Reader(recipients, award), o, 3, "S003-W98-7post", {}, CLUBS)
        if its:
            out[o["id"]] = its
    return out


def texts(items):
    return [c["text"] for it in items for c in it["claims"]]


class NoClub(unittest.TestCase):
    def test_mixed_recipients(self):
        recs = [{"club": A, "id": 1, "name": "P One", "pos": "QB"}, {"club": None, "id": 2, "name": "P Two", "pos": "CB"}, {"club": B, "id": 3, "name": "P Three", "pos": "K"}]
        out = run(recs)
        league = texts(out["league"] if "league" in out else next(v for k, v in out.items() if k.startswith("league")))
        self.assertTrue(any("2 recipients from 2 clubs" in t for t in league), league)
        self.assertTrue(any("1 of the 3" in t and "no club on record" in t for t in league), league)
        for k, its in out.items():
            if not k.startswith("league"):
                self.assertFalse(any("no club" in t or "P Two" in t for t in texts(its)), (k, texts(its)))

    def test_only_unclubbed(self):
        out = run([{"club": None, "id": 9, "name": "Solo", "pos": "DT"}], award="tour_ring")
        self.assertEqual([k for k in out if not k.startswith("league")], [])
        league = texts(next(v for k, v in out.items() if k.startswith("league")))
        self.assertEqual(len(league), 1)
        self.assertIn("no club on record", league[0])

    def test_all_clubbed_unchanged(self):
        out = run([{"club": A, "id": 1, "name": "P One", "pos": "QB"}])
        league = texts(next(v for k, v in out.items() if k.startswith("league")))
        self.assertEqual(len(league), 1)
        self.assertNotIn("no club", league[0])


if __name__ == "__main__":
    unittest.main()

"""Experimental institutional-preparation edge: off by default and bit-identical when off; deterministic; correct venue and sign handling."""
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from dfl.characters import Creator  # noqa: E402
from dfl.engine.game import Game, play_game  # noqa: E402
from dfl.engine.squad import Squad  # noqa: E402

_SQ = {}


def squads():
    if not _SQ:
        clubs = ["C00", "C01", "C02", "C03"]
        pop = Creator(3).founding(2001, clubs)
        _SQ.update({c: Squad(c, pop["clubs"][c]["roster"] + pop["clubs"][c]["ps"]) for c in clubs})
    for s in _SQ.values():
        s.out.clear(); s.new_injuries.clear(); s._units = None
        s.prep = None
    return _SQ


def play(h, a, seed, neutral=False, prep=None):
    sq = squads()
    sq[h].prep = prep
    r = play_game(sq[h], sq[a], random.Random(seed), neutral=neutral)
    return r.score, r.stats


ZERO = {v: (0.0, 0.0) for v in ("home", "away", "neutral")}


class T(unittest.TestCase):
    def test_zero_preparation_is_bit_identical_to_none(self):
        for seed in range(12):
            self.assertEqual(play("C00", "C01", seed), play("C00", "C01", seed, prep=ZERO))

    def test_same_seed_same_result_with_preparation_on(self):
        prep = {"home": (0.3, 0.3), "away": (0.4, 0.4), "neutral": (0.2, 0.2)}
        self.assertEqual(play("C00", "C01", 5, prep=prep), play("C00", "C01", 5, prep=prep))

    def test_preparation_changes_play(self):
        prep = {"home": (0.8, 0.8), "away": (0.8, 0.8), "neutral": (0.8, 0.8)}
        self.assertTrue(any(play("C00", "C01", s) != play("C00", "C01", s, prep=prep) for s in range(8)))

    def _game(self, home, away, neutral=False):
        sq = squads()
        return Game(sq[home], sq[away], random.Random(1), neutral=neutral)

    def test_prep_z_sign_and_venue(self):
        sq = squads()
        sq["C00"].prep = {"home": (0.1, 0.2), "away": (0.3, 0.4), "neutral": (0.5, 0.6)}
        g = Game(sq["C00"], sq["C01"], random.Random(1))                  # C00 at home
        self.assertAlmostEqual(g.prep_z(0), 0.1)                           # its own offense, home value
        self.assertAlmostEqual(g.prep_z(1), -0.2)                          # the opponent's offense, reduced by C00's home defensive preparation
        g = Game(sq["C01"], sq["C00"], random.Random(1))                  # C00 away
        self.assertAlmostEqual(g.prep_z(1), 0.3)
        self.assertAlmostEqual(g.prep_z(0), -0.4)
        g = Game(sq["C00"], sq["C01"], random.Random(1), neutral=True)
        self.assertAlmostEqual(g.prep_z(0), 0.5)
        self.assertAlmostEqual(g.prep_z(1), -0.6)
        sq["C00"].prep = None

    def test_unprepared_clubs_have_no_edge(self):
        g = self._game("C02", "C03")
        self.assertEqual((g.prep_z(0), g.prep_z(1)), (0.0, 0.0))

    def test_preparation_never_touches_permanent_attributes_or_scoreboard_directly(self):
        sq = squads()
        before = [(c.identity.id, dict(c.attrs)) for c in sq["C00"].cards.values()]
        sq["C00"].prep = {"home": (0.5, 0.5), "away": (0.5, 0.5), "neutral": (0.5, 0.5)}
        play_game(sq["C00"], sq["C01"], random.Random(2))
        sq["C00"].prep = None
        self.assertEqual(before, [(c.identity.id, dict(c.attrs)) for c in sq["C00"].cards.values()])


if __name__ == "__main__":
    unittest.main()

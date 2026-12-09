"""The Sacramento scouting-advantage option (experiment): off by default, and when on it scales one club's evaluation error and nothing else."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from dfl.year import Universe  # noqa: E402

TABLES = os.path.join(ROOT, "data", "season1")


def league(edge=None):
    u = Universe(TABLES, seed=77, profile="tight", spatial=False, engine=False, scouting_edge=edge)
    return u


class ScoutingEdge(unittest.TestCase):
    def test_default_is_the_shipped_league(self):
        self.assertEqual(league().world.scout_mult, {})
        self.assertEqual(league({}).world.scout_mult, {})
        self.assertEqual(league(None).world.scout_mult, {})

    def test_the_option_scales_only_the_named_clubs_error(self):
        a, b = league(), league({"Sacramento": 0.5})
        self.assertEqual(b.world.scout_mult, {"Sacramento": 0.5})
        a.world.L.year = b.world.L.year
        checked = 0
        for pid, p in list(a.world.L.players.items())[:600]:
            base = a.world.rating[pid] + a.world.tables.scouting_bias.get(p.pos, 0.0)
            for cid in ("Sacramento", "Seattle"):
                va, vb = a.world.view(cid, p), b.world.view(cid, b.world.L.players[pid])
                if cid != "Sacramento":
                    self.assertEqual(va, vb, "another club's view must be identical")
                else:
                    ea, eb = va - base, vb - base
                    # the error keeps its sign (same draw) and scales by the factor, except where the floor on the error stops it: the ratio is in [0.5, 1]
                    self.assertGreaterEqual(eb / ea, 0.5 - 1e-9)
                    self.assertLessEqual(eb / ea, 1.0 + 1e-9)
                    checked += 1
        self.assertGreater(checked, 0)

    def test_a_smaller_factor_never_increases_the_error_scale(self):
        a, b = league(), league({"Sacramento": 0.5})
        n = 0
        for pid, p in list(a.world.L.players.items())[:300]:
            ea = abs(a.world.view("Sacramento", p) - a.world.rating[pid] - a.world.tables.scouting_bias.get(p.pos, 0.0))
            eb = abs(b.world.view("Sacramento", b.world.L.players[pid]) - b.world.rating[pid] - b.world.tables.scouting_bias.get(p.pos, 0.0))
            self.assertLessEqual(eb, ea + 1e-9)
            n += 1
        self.assertGreater(n, 100)


if __name__ == "__main__":
    unittest.main()

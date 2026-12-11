"""The preparation study hook is opt-in, fixed, and leaves the default league untouched."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))


class T(unittest.TestCase):
    def test_default_world_has_no_preparation(self):
        from dfl.ledger.world import World
        self.assertEqual(World.prep, {})

    def test_universe_stores_fixed_preparation_only_when_given(self):
        from dfl.year import Universe
        tables = os.path.join(ROOT, "data", "season1")
        self.assertEqual(Universe(tables, seed=3, spatial=False).world.prep, {})
        u = Universe(tables, seed=3, spatial=False, preparation={"Sacramento": {"home": [0.2, 0.2], "away": [0.3, 0.3], "neutral": [0.1, 0.1]}})
        self.assertEqual(u.world.prep["Sacramento"]["away"], (0.3, 0.3))
        self.assertEqual(Universe.__init__.__defaults__[-1], None)


if __name__ == "__main__":
    unittest.main()

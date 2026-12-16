"""Fixed team attack directions: in every period each club always attacks the same way, the home club attacks right in periods 1 and 3 and left in 2 and 4, and the
away club the opposite (ends are swapped every period). Checked on every game in the checked-in public replay fixtures; the viewer maps positions with the same rule."""
import glob
import json
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


class Directions(unittest.TestCase):
    def test_every_period_has_one_direction_per_club_and_ends_swap(self):
        files = glob.glob(os.path.join(HERE, "fixtures", "playback_v1", "playback", "games", "*.json"))
        self.assertTrue(files)
        seen = 0
        for f in files:
            with open(f) as fh:
                g = json.load(fh)
            dirs = {}
            for p in g["plays"]:
                if "dir" in p and p.get("off"):
                    dirs.setdefault((p["period"], p["off"]), set()).add(p["dir"])
            for (period, side), d in dirs.items():
                self.assertEqual(len(d), 1, (f, period, side, d))
                home_right = period % 2 == 1
                want = (1 if home_right else -1) * (1 if side == "home" else -1)
                self.assertEqual(d, {want}, (f, period, side))
                seen += 1
        self.assertGreaterEqual(seen, 8)


if __name__ == "__main__":
    unittest.main()

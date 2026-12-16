"""A document for a PAST year shows that year's recipients and entrants, never the league's latest year (the journal of a real multiseason league asks for every season)."""
import os
import sys
import unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_honors as T  # noqa: E402
from dflsite import honors as H  # noqa: E402


def two_years():
    u = T.universe(tiara_year=2001, rings_year=2001, eligible=True)
    w = u.world
    w.rings = {4: {2000, 2001}, 5: {2001}, 6: {2000}}
    w.tiaras = {1: {2000}, 2: {2001}, 3: {2001}}
    w.hall["log"] = [{"year": 2000, "scope": ("league",), "pos": "QB", "pid": 9, "kind": "entered"}, {"year": 2001, "scope": ("league",), "pos": "WR", "pid": 3, "kind": "fan"}]
    return u


class HonorsYear(unittest.TestCase):
    def test_default_is_the_latest_year_as_before(self):
        u = two_years()
        self.assertEqual(H.build_part(u, "rings", 1, T.TEAMS)["year"], 2001)
        self.assertEqual(sorted(p["id"] for p in H.build_part(u, "tiara", 1, T.TEAMS)["recipients"] if "id" in p), [2, 3])

    def test_a_past_year_shows_its_own_recipients(self):
        u = two_years()
        r = H.build_part(u, "rings", 1, T.TEAMS, year=2000)
        self.assertEqual((r["year"], sorted(p["id"] for p in r["recipients"] if "id" in p)), (2000, [4, 6]))
        t = H.build_part(u, "tiara", 1, T.TEAMS, year=2000)
        self.assertEqual([p["id"] for p in t["recipients"] if "id" in p], [1])

    def test_a_past_rings_year_never_gets_a_side_from_the_latest_bowl(self):
        u = two_years()
        self.assertEqual(H.build_part(u, "rings", 1, T.TEAMS, year=2001)["side"], "Western All-Stars")
        self.assertIsNone(H.build_part(u, "rings", 1, T.TEAMS, year=2000)["side"])

    def test_halls_and_fan_entrant_are_the_years_own(self):
        u = two_years()
        h0 = H.build_part(u, "halls", 1, T.TEAMS, year=2000)
        self.assertEqual([e["id"] for e in h0["entered_this_year"]], [9])
        h1 = H.build_part(u, "halls", 1, T.TEAMS, year=2001)
        self.assertEqual([e["id"] for e in h1["entered_this_year"]], [3])
        f0 = H.build_part(u, "fan_entrant", 1, T.TEAMS, year=2000)
        self.assertEqual(f0["status"], "none")
        self.assertEqual(H.build_part(u, "fan_entrant", 1, T.TEAMS, year=2001)["entrant"]["id"], 3)

    def test_a_year_with_nothing_recorded_is_not_recorded(self):
        u = two_years()
        for part in ("rings", "tiara"):
            self.assertEqual(H.build_part(u, part, 1, T.TEAMS, year=1999)["status"], "not_recorded")


if __name__ == "__main__":
    unittest.main()

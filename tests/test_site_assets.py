"""Shared asset architecture (src/dflsite/assets.py): fallback identities, owner-approval gate, appearance independent of uniform, direction of play."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from dflsite import assets as A  # noqa: E402
import synth_league as L  # noqa: E402


def feed_teams():
    import csv
    with open(os.path.join(ROOT, "data", "season1", "TEAMS.csv"), newline="") as f:
        return [{"abbr": r["abbr"], "colors": [r["primary_hex"], r["secondary_hex"], r["tertiary_hex"]]} for r in csv.DictReader(f)]


TEAMS = feed_teams()


class Manifest(unittest.TestCase):
    def test_every_club_gets_a_functional_fallback(self):
        m = A.build_manifest(TEAMS)
        self.assertEqual(len(m), 48)
        for e in m.values():
            self.assertEqual(e["status"], "fallback")
            self.assertIsNone(e["logo"])
            self.assertIsNone(e["bowl_uniform"])
            for side in ("home", "away"):
                u = e["uniforms"][side]
                self.assertGreaterEqual(A.contrast(u["body"], u["number"]), 4.5)       # numbers are readable
                self.assertTrue(u["helmetless"])
            self.assertGreaterEqual(A.contrast(e["uniforms"]["home"]["body"], e["uniforms"]["away"]["body"]), 1.5)

    def test_fallback_uses_only_feed_colors_or_neutrals(self):
        allowed = {c.upper() for t in TEAMS for c in t["colors"]} | {"#F2F2F2", "#202020", "#000000", "#FFFFFF"}
        for t, e in zip(TEAMS, A.build_manifest(TEAMS).values()):
            for side in ("home", "away"):
                for k in ("body", "trim"):
                    self.assertIn(e["uniforms"][side][k].upper(), allowed)

    def test_neutral_only_mode_names_no_club_color(self):
        m = A.build_manifest(TEAMS, neutral_only=True)
        colors = {e["uniforms"][s][k] for e in m.values() for s in ("home", "away") for k in ("body", "trim")}
        self.assertTrue(colors <= {"#E8E8E8", "#4A4A4A"})

    def test_an_identity_cannot_be_approved_without_the_owner(self):
        e = A.fallback_club(["#112233", "#AABBCC"])
        e["status"] = "approved"
        with self.assertRaises(A.AssetError):
            A.check_manifest(e)
        e.update(approved_by="owner", approved_on="2027-01-01")
        self.assertEqual(A.check_manifest(e)["status"], "approved")

    def test_schema_is_closed(self):
        e = A.fallback_club(["#112233"])
        e["mascot"] = "none"
        with self.assertRaises(A.AssetError):
            A.check_manifest(e)
        e = A.fallback_club(["#112233"])
        e["uniforms"]["home"]["helmetless"] = False
        with self.assertRaises(A.AssetError):
            A.check_manifest(e)

    def test_clashing_jerseys_make_the_visitors_change(self):
        a = A.fallback_club(["#1F3A93"])
        b = A.fallback_club(["#1F3A93"])
        which = A.choose_sides(a, b)
        self.assertEqual(which[0], "home")
        ua = a["uniforms"]["home"]["body"]
        ub = b["uniforms"][which[1]]["body"]
        self.assertGreaterEqual(A.contrast(ua, ub), A.MIN_CONTRAST)


class Appearance(unittest.TestCase):
    def test_deterministic_and_independent_of_club_and_uniform(self):
        a1 = A.appearance("league-x", 4242)
        self.assertEqual(a1, A.appearance("league-x", 4242))
        m = A.build_manifest(TEAMS)
        s1 = A.render_spec(a1, m["SEA"], "home", 12)
        s2 = A.render_spec(a1, m["MIA"], "away", 88)                         # traded: new club, uniform and number
        self.assertEqual(s1["body"], s2["body"])
        self.assertNotEqual(s1["uniform"], s2["uniform"])
        self.assertNotEqual(s1["number"], s2["number"])
        self.assertFalse(s1["helmet"])

    def test_differs_between_leagues_and_players_and_uses_every_option(self):
        apps = [A.appearance("L", i) for i in range(2000)]
        self.assertNotEqual(A.appearance("L", 1), A.appearance("M", 1))
        self.assertEqual(len({a["skin"] for a in apps}), A.SKIN_TONES)
        self.assertEqual(len({a["hair_style"] for a in apps}), A.HAIR_STYLES)
        self.assertEqual(len({a["hair_color"] for a in apps}), A.HAIR_COLORS)
        self.assertEqual({a["build"] for a in apps}, set(A.BUILDS))
        self.assertTrue(all(0.94 <= a["height_scale"] <= 1.06 for a in apps))

    def test_bowl_uniform_only_when_approved(self):
        e = A.fallback_club(["#112233"])
        a = A.appearance("L", 1)
        self.assertEqual(A.render_spec(a, e, "home", 5, bowl=True)["uniform"], e["uniforms"]["home"])
        e["bowl_uniform"] = {"template": "plain", "body": "#D4AF37", "trim": "#FFFFFF", "number": "#000000", "helmetless": True}
        self.assertEqual(A.render_spec(a, e, "home", 5, bowl=True)["uniform"]["body"], "#D4AF37")

    def test_number_bounds_and_simplified_sprite(self):
        e = A.fallback_club(["#112233"])
        with self.assertRaises(A.AssetError):
            A.render_spec(A.appearance("L", 1), e, "home", 100)
        sp = A.simplified_sprite(A.render_spec(A.appearance("L", 1), e, "away", 7))
        self.assertEqual(set(sp), {"jersey", "trim", "hair", "number"})


class Direction(unittest.TestCase):
    def test_home_attacks_right_and_away_left_for_the_whole_game(self):
        self.assertEqual(A.to_screen(30.0, 10.0, "home"), (30.0, 10.0))
        x, y = A.to_screen(30.0, 10.0, "away")
        self.assertAlmostEqual(x, 70.0)
        self.assertAlmostEqual(y, 160.0 / 3 - 10.0)
        # advancing in the recording (x grows) is moving right for home and left for away, in every period including overtime
        for period in (1, 2, 3, 4, 5):
            self.assertGreater(A.to_screen(40, 20, "home")[0], A.to_screen(30, 20, "home")[0], period)
            self.assertLess(A.to_screen(40, 20, "away")[0], A.to_screen(30, 20, "away")[0], period)

    def test_rotation_is_exact_and_preserves_distances(self):
        pts = [(12.0, 5.0), (47.5, 30.0), (88.0, 50.0)]
        back = [A.to_screen(*A.to_screen(x, y, "away"), "away") for x, y in pts]
        for (x, y), (bx, by) in zip(pts, back):
            self.assertAlmostEqual(x, bx)
            self.assertAlmostEqual(y, by)
        (x1, y1), (x2, y2) = [A.to_screen(x, y, "away") for x, y in pts[:2]]
        self.assertAlmostEqual(((x1 - x2) ** 2 + (y1 - y2) ** 2) ** 0.5, ((pts[0][0] - pts[1][0]) ** 2 + (pts[0][1] - pts[1][1]) ** 2) ** 0.5)

    def test_rotation_keeps_handedness(self):
        # the map must be orientation-preserving (determinant +1 for both sides); a mirror image would give -1 and turn right-handed players left-handed
        for off in ("home", "away"):
            o = A.to_screen(0.0, 0.0, off)
            u = A.to_screen(1.0, 0.0, off)
            v = A.to_screen(0.0, 1.0, off)
            du, dv = (u[0] - o[0], u[1] - o[1]), (v[0] - o[0], v[1] - o[1])
            self.assertAlmostEqual(du[0] * dv[1] - du[1] * dv[0], 1.0)

    def test_bad_side_refused(self):
        with self.assertRaises(A.AssetError):
            A.to_screen(1, 1, "neutral")


if __name__ == "__main__":
    unittest.main()

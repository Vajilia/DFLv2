"""Replay-viewer stagecraft in a real browser, on a real archived game (tests/fixtures/playback_v1): cosmetic between-play movement never changes timing or recorded state, the
contextual graphic appears only once the play that ends a drive has finished, the scoreboard sits top centre inside the picture, full screen has a fallback and Esc leaves it,
and the ticker buttons call back. Needs Playwright."""
import json
import os
import shutil
import tempfile
import unittest

try:
    from playwright.sync_api import sync_playwright
except Exception:                                                  # pragma: no cover
    sync_playwright = None

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PLAYBACK = os.path.join(HERE, "fixtures", "playback_v1", "playback")
ASSETS = os.path.join(ROOT, "site", "assets")
def load(path):
    with open(path) as f:
        return json.load(f)


INDEX = load(os.path.join(PLAYBACK, "index.json"))
G1 = next(e for e in INDEX["games"] if e["id"] == "reg:w01:g01")
GAME = load(os.path.join(PLAYBACK, G1["file"]))
HOLD_S = 1.2


@unittest.skipIf(sync_playwright is None, "Playwright is required")
class Stage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="dflstage_")
        with open(os.path.join(cls.tmp, "game.js"), "w") as f:
            f.write("window.GAME=" + json.dumps(GAME) + ";")
        with open(os.path.join(cls.tmp, "v.html"), "w") as f:
            f.write('<!doctype html><meta charset=utf-8><link rel=stylesheet href="file://%s/base.css"><link rel=stylesheet href="file://%s/playback.css"><body style="max-width:1100px;margin:0 auto"><div id=m></div>'
                    '<script src="game.js"></script><script src="file://%s/stagecraft.js"></script><script src="file://%s/playback.js"></script>'
                    '<script>var v=DFLPlayback.create({base:"x/",entry:{gid:GAME.gid},league:"L",load:function(){return GAME;}});document.getElementById("m").appendChild(v.node);window.V=v;</script>' % (ASSETS, ASSETS, ASSETS, ASSETS))
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def page(self):
        p = self.browser.new_page(viewport={"width": 1100, "height": 900})
        self.errors = []
        p.on("pageerror", lambda e: self.errors.append(str(e)))
        p.goto("file://" + os.path.join(self.tmp, "v.html"))
        p.wait_for_selector(".pb-canvas")
        return p

    def test_cosmetic_movement_does_not_change_timing_or_recorded_state(self):
        i = next(i for i, p in enumerate(GAME["plays"]) if p.get("trace") and i + 1 < len(GAME["plays"]))
        te = GAME["plays"][i]["trace"]["t_end"]
        p = self.page()
        p.evaluate("([i]) => V.goto(i, 0)", [i])
        p.evaluate("t => V.advance(t)", te * 0.5)
        self.assertTrue(p.locator(".pb-between").is_hidden())                       # still within the recorded movement: nothing cosmetic
        p.evaluate("t => V.advance(t)", te * 0.5)
        self.assertTrue(p.locator(".pb-between").is_hidden())
        p.evaluate("V.advance(0.5)")
        p.wait_for_timeout(100)
        self.assertTrue(p.locator(".pb-between").is_visible())                      # after the recording ends, and labelled as not recorded
        self.assertIn("not recorded", p.inner_text(".pb-between"))
        self.assertEqual(p.evaluate("V.state().index"), i)
        p.evaluate("V.advance(%f)" % (HOLD_S - 0.5 - 0.01))
        self.assertEqual(p.evaluate("V.state().index"), i)                           # the hold is exactly as long as before (1.2 s)
        p.evaluate("V.advance(0.02)")
        self.assertEqual(p.evaluate("V.state().index"), i + 1)
        self.assertEqual(self.errors, [])
        p.close()

    def test_drive_summary_only_after_the_ending_play_and_period_start_card(self):
        p = self.page()
        j = next(j for j, x in enumerate(GAME["plays"]) if x["kind"] == "field goal")
        p.evaluate("([j]) => V.goto(j, 0)", [j])
        p.wait_for_timeout(100)
        self.assertIn("drive summary", p.inner_text(".pb-lower").lower())
        k = next(k for k in range(1, len(GAME["plays"])) if GAME["plays"][k]["period"] != GAME["plays"][k - 1]["period"])
        p.evaluate("([k]) => V.goto(k, 0)", [k])
        p.wait_for_timeout(100)
        self.assertIn("start of", p.inner_text(".pb-lower").lower())
        p.evaluate("V.goto(1, 0)")
        p.wait_for_timeout(100)
        self.assertTrue(p.locator(".pb-lower").is_hidden())
        p.close()

    def test_scoreboard_is_top_centre_inside_the_picture(self):
        p = self.page()
        b, s = p.locator(".pb-stage .pb-board").bounding_box(), p.locator(".pb-stage").bounding_box()
        self.assertAlmostEqual(b["x"] + b["width"] / 2, s["x"] + s["width"] / 2, delta=3)
        self.assertLess(b["y"] - s["y"], 20)
        p.close()

    def test_full_screen_falls_back_and_escape_leaves(self):
        p = self.page()
        p.evaluate("document.querySelector('.pb').requestFullscreen = undefined")
        p.click("button[aria-label='Full screen']")
        self.assertIn("pb-full", p.get_attribute(".pb", "class"))
        p.keyboard.press("Escape")
        self.assertNotIn("pb-full", p.get_attribute(".pb", "class"))
        self.assertEqual(self.errors, [])
        p.close()

    def test_tickers_render_and_call_back(self):
        p = self.page()
        self.assertTrue(p.locator(".pb-ticks").is_hidden())
        p.evaluate("""V.setTickers({scores:[{gid:'a',away:'ATL',home:'MON',away_score:7,home_score:3,status:'Q2 4:10'},{gid:'b',away:'DET',home:'CIN',away_score:0,home_score:14,status:''}],
            facts:['One fact.'],onPick:function(g){window.PICK=g;}})""")
        self.assertEqual(p.locator(".pb-tk").count(), 2)
        p.locator(".pb-tk").nth(1).click()
        self.assertEqual(p.evaluate("window.PICK"), "b")
        self.assertIn("One fact.", p.inner_text(".pb-tick.facts"))
        p.evaluate("V.setTickers({scores:[],facts:[]})")
        self.assertTrue(p.locator(".pb-ticks").is_hidden())
        p.close()


if __name__ == "__main__":
    unittest.main()

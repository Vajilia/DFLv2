"""Two viewers at once, phones, and a viewer behind the rehearsal's sign-in: real browsers, a fresh isolated public tree, never the production league (the fixture and server of test_site_broadcast.py).

Thresholds were fixed BEFORE measuring and are not adjusted to the result: no horizontal overflow (0 px), every control a finger must hit at least 24 x 24 CSS px (WCAG 2.2 AA 2.5.8; the
game strip, which was found at 22 px and fixed, must be 44 px), visible text at least 12 px. Measured sizes are printed to stderr for the handoff."""
import base64
import hashlib
import os
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE = str(ROOT / "tests")
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, HERE)
from dflsite import broadcast as B
import test_site_broadcast as TB

OWN = ("test_two_viewers_pause_and_switch_without_touching_each_other_or_the_clock", "test_two_tabs_of_one_browser_keep_their_own_held_views", "test_a_late_second_viewer_is_not_shown_what_a_held_one_has_not_reached",
       "test_a_phone_in_portrait_and_landscape_fits_and_is_usable_by_touch", "test_every_touch_target_is_at_least_24_by_24", "test_the_game_strip_scrolls_to_its_last_game_and_its_buttons_are_44_px_tall", "test_the_viewer_works_behind_the_rehearsals_sign_in_and_shows_nothing_without_it")
USER, PW = "viewer", "throwaway-" + hashlib.sha256(b"two-sessions").hexdigest()[:10]
BASIC = "Basic " + base64.b64encode((USER + ":" + PW).encode()).decode()
G1, G2 = "S901/reg:w01:g01", "S901/reg:w01:g02"
PHONES = ((390, 844, "iPhone-size portrait"), (360, 740, "small Android portrait"), (844, 390, "iPhone-size landscape"))


class TwoSessionsMobile(TB.BroadcastPage):
    @property
    def REQUIRE_BASIC(self):
        return BASIC if self._testMethodName == OWN[6] else None

    def session(self, context=None, **ctx):
        """A viewer in its OWN browser context (own storage), recording its request methods. -> (page, methods)."""
        c = context or self.browser.new_context(**ctx)
        if context is None:
            self.contexts.append(c)
        p = c.new_page()
        methods = set()
        p.on("pageerror", lambda e: self.errors.append(str(e)))
        p.on("request", lambda r: methods.add(r.method))
        p.on("request", lambda r: self.requests.append(r.url))
        self.pages.append(p)
        p.goto(self.url + "#/watch")
        p.wait_for_selector(".broadcast")
        p.wait_for_function("DFL_VIEWER.broadcast().state().position !== null")
        return p, methods

    def setUp(self):
        self.contexts = []
        super().setUp()

    def tearDown(self):
        super().tearDown()
        for c in self.contexts:
            c.close()

    def clock_bytes(self):
        return Path(self.public, "broadcast", "clock.json").read_bytes()

    def at(self, p, i, timeout=15000):
        p.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % i, timeout=timeout)

    def test_two_viewers_pause_and_switch_without_touching_each_other_or_the_clock(self):
        plays, _, length = B.timeline(self.game, 960)
        a, later = plays[5], plays[8]
        self.move(a["t0"] + .5 + B.DELAY_S, "running")
        pa, ma = self.session()
        pb, mb = self.session()
        self.at(pa, a["i"]); self.at(pb, a["i"])
        before = self.clock_bytes()
        pa.get_by_role("button", name="Pause my view", exact=True).click()
        held = pa.evaluate("DFL_VIEWER.broadcast().state().view")
        pa.locator('.bc-game[data-gid="%s"]' % G2).click()
        pa.wait_for_function("document.querySelector('.broadcast').dataset.gid === '%s'" % G2, timeout=10000)
        self.assertEqual(self.clock_bytes(), before, "one viewer pausing and switching games changed the global clock")
        self.assertEqual(pb.locator(".broadcast").get_attribute("data-gid"), G1, "another viewer's game switch moved this viewer")
        self.assertTrue(pb.evaluate("DFL_VIEWER.broadcast().state().follow"))
        self.assertFalse(pb.evaluate("DFL_VIEWER.broadcast().state().held"))
        # the broadcast moves on: the free viewer follows it, the held one does not
        self.move(later["t0"] + .5 + B.DELAY_S, "running")
        self.at(pb, later["i"])
        st = pa.evaluate("DFL_VIEWER.broadcast().state()")
        self.assertTrue(st["held"])
        self.assertAlmostEqual(st["view"], held, places=1)
        self.assertEqual(pa.locator(".broadcast").get_attribute("data-play"), str(a["i"]))
        text_a, text_b = pa.inner_text(".broadcast"), pb.inner_text(".broadcast")
        for k in range(a["i"] + 1, 10):
            self.assertNotIn("FRESH-UNRELEASED-PLAY-%d" % k, text_a)
            self.assertNotIn("FRESH-UNRELEASED-OTHER-%d" % k, text_a)
        for k in range(later["i"] + 1, 10):
            self.assertNotIn("FRESH-UNRELEASED-PLAY-%d" % k, text_b)          # and the free viewer is not ahead of the clock either
        # neither viewer ever sent anything but reads
        self.assertFalse((ma | mb) - {"GET", "HEAD"}, (ma, mb))
        # the held viewer resumes in order and the other is still where the clock is
        pa.get_by_role("button", name="Resume from here", exact=True).click()
        pa.wait_for_function("DFL_VIEWER.broadcast().state().view > %f" % (held + 1.2), timeout=8000)
        self.assertEqual(pb.locator(".broadcast").get_attribute("data-gid"), G1)
        self.assertFalse(pb.evaluate("DFL_VIEWER.broadcast().state().held"))
        self.assertEqual(self.errors, [])

    def test_two_tabs_of_one_browser_keep_their_own_held_views(self):
        plays, _, length = B.timeline(self.game, 960)
        a = plays[5]
        self.move(a["t0"] + .5 + B.DELAY_S, "running")
        p1, _ = self.session()
        self.at(p1, a["i"])
        p1.get_by_role("button", name="Pause my view", exact=True).click()
        held = p1.evaluate("DFL_VIEWER.broadcast().state().view")
        self.move(plays[8]["t0"] + .5 + B.DELAY_S, "running")
        p2, _ = self.session(context=p1.context)                              # a second tab of the same browser profile
        p2.wait_for_timeout(1500)
        names = p2.locator(".bc-controls button").all_inner_texts()
        print("\n[second tab of a held profile offers] %s" % names, file=sys.stderr)      # it restores the profile's saved place (by design) and offers the way back
        p2.get_by_role("button", name="Jump to live", exact=True).first.click()
        p2.wait_for_timeout(1200)
        self.assertIn("At live", p2.locator(".bc-controls").first.inner_text())
        st = p1.evaluate("DFL_VIEWER.broadcast().state()")
        self.assertTrue(st["held"], "the first tab lost its own held view when a second tab opened")
        self.assertAlmostEqual(st["view"], held, places=1)
        self.assertEqual(p1.locator(".broadcast").get_attribute("data-play"), str(a["i"]))
        for k in range(a["i"] + 1, 10):
            self.assertNotIn("FRESH-UNRELEASED-PLAY-%d" % k, p1.inner_text(".broadcast"))
        self.assertEqual(self.errors, [])

    def test_a_late_second_viewer_is_not_shown_what_a_held_one_has_not_reached(self):
        plays, _, length = B.timeline(self.game, 960)
        a = plays[4]
        self.move(a["t0"] + .5 + B.DELAY_S, "running")
        pa, _ = self.session()
        self.at(pa, a["i"])
        pa.get_by_role("button", name="Pause my view", exact=True).click()
        self.move(plays[7]["t0"] + .5 + B.DELAY_S, "running")
        pb, _ = self.session()                                                 # joins late, in its own context: sees the live position, which is as far as anything has been released
        self.at(pb, plays[7]["i"])
        self.assertEqual(pa.locator(".broadcast").get_attribute("data-play"), str(a["i"]))
        for k in range(plays[7]["i"] + 1, 10):
            self.assertNotIn("FRESH-UNRELEASED-PLAY-%d" % k, pb.inner_text(".broadcast"))
            self.assertNotIn("FRESH-UNRELEASED-PLAY-%d" % k, pa.inner_text(".broadcast"))
        released = [r for r in self.requests if "/broadcast/live/" in r and r.rsplit("/", 1)[1].startswith("s")]
        top = max([int(r.rsplit("/s", 1)[1][:4]) for r in released if r.endswith(".json") and r.rsplit("/s", 1)[1][:4].isdigit()] or [0])
        self.assertLessEqual(top, int((plays[7]["t0"] + B.DELAY_S + 2 - self.window_start()) // B.SEG_S) + 1, "a segment beyond the release boundary was requested")
        self.assertEqual(self.errors, [])

    def test_a_phone_in_portrait_and_landscape_fits_and_is_usable_by_touch(self):
        plays, _, length = B.timeline(self.game, 960)
        a = plays[5]
        self.move(a["t0"] + .5 + B.DELAY_S, "running")
        report = []
        for w, h, label in PHONES:
            with self.subTest(label):
                self.move(a["t0"] + .5 + B.DELAY_S, "running")                  # the clock runs on while earlier phones are checked: anchor it at the same play each time
                p, _ = self.session(viewport={"width": w, "height": h}, is_mobile=True, has_touch=True, device_scale_factor=2)
                self.at(p, a["i"])
                over = p.evaluate("Math.max(0, document.documentElement.scrollWidth - window.innerWidth)")
                self.assertEqual(over, 0, "%s: the page scrolls sideways by %s px" % (label, over))
                small = p.evaluate("""() => { const out = []; for (const e of document.querySelectorAll('.broadcast button, .broadcast a, .broadcast [role=button], .bc-game, .bc-controls *')) {
                    const r = e.getBoundingClientRect(), cs = getComputedStyle(e); if (!r.width || !r.height || cs.visibility === 'hidden' || cs.display === 'none') continue;
                    if (!(e.matches('button, a, [role=button], .bc-game') )) continue; out.push([(e.textContent || e.className || e.tagName).trim().slice(0, 24), Math.round(r.width), Math.round(r.height)]); } return out; }""")
                self.assertTrue(small, label + ": no controls found")
                under44 = [x for x in small if x[1] < 44 or x[2] < 44]
                fonts = p.evaluate("""() => { let m = 99; for (const e of document.querySelectorAll('.broadcast *')) { if (!e.childNodes.length) continue; const t = [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
                    const r = e.getBoundingClientRect(), cs = getComputedStyle(e); if (!t || !r.width || cs.visibility === 'hidden' || cs.display === 'none') continue; m = Math.min(m, parseFloat(cs.fontSize)); } return m; }""")
                self.assertGreaterEqual(fonts, 12, "%s: visible text as small as %s px" % (label, fonts))
                # touch: pause, switch game, resume, jump to live: by tap
                p.get_by_role("button", name="Pause my view", exact=True).tap()
                self.assertTrue(p.evaluate("DFL_VIEWER.broadcast().state().held"), label)
                p.locator('.bc-game[data-gid="%s"]' % G2).tap()
                p.wait_for_function("document.querySelector('.broadcast').dataset.gid === '%s'" % G2, timeout=10000)
                self.assertEqual(p.locator(".broadcast").get_attribute("data-play"), str(a["i"]))
                p.get_by_role("button", name="Resume from here", exact=True).tap()
                p.get_by_role("button", name="Jump to live", exact=True).tap()
                self.assertIn("At live", p.locator(".bc-controls").inner_text())
                box = p.locator(".broadcast").bounding_box()
                self.assertLessEqual(box["x"] + box["width"], w + 1, label + ": the broadcast is wider than the screen")
                report.append("%s %dx%d: overflow 0, %d controls, smallest %s, under 44px: %s, smallest text %.0fpx" % (
                    label, w, h, len(small), min((x[1], x[2]) for x in small), [x[0] for x in under44][:6] or "none", fonts))
        print("\n[mobile report]\n  " + "\n  ".join(report), file=sys.stderr)
        self.assertEqual(self.errors, [])

    def test_every_touch_target_is_at_least_24_by_24(self):
        plays, _, length = B.timeline(self.game, 960)
        self.move(plays[5]["t0"] + .5 + B.DELAY_S, "running")
        tiny = []
        for w, h, label in PHONES:
            p, _ = self.session(viewport={"width": w, "height": h}, is_mobile=True, has_touch=True, device_scale_factor=2)
            self.at(p, plays[5]["i"])
            for x in p.evaluate("""() => [...document.querySelectorAll('.broadcast button, .broadcast a, .broadcast [role=button], .bc-game')].map(e => { const r = e.getBoundingClientRect(), cs = getComputedStyle(e);
                return (!r.width || !r.height || cs.visibility === 'hidden' || cs.display === 'none') ? null : [(e.tagName.toLowerCase() + '.' + e.className + ' ' + (e.textContent || '').trim().slice(0, 16)), Math.round(r.width), Math.round(r.height)]; }).filter(Boolean)"""):
                if x[1] < 24 or x[2] < 24:
                    tiny.append((label, *x))
        print("\n[touch targets under 24 px] %s" % tiny, file=sys.stderr)
        self.assertEqual(tiny, [])

    def test_the_game_strip_scrolls_to_its_last_game_and_its_buttons_are_44_px_tall(self):
        """Geometry only: the fixture has two games, so twelve copies of the strip's button stand in for a busy day (they have no handlers; switching itself is covered above)."""
        plays, _, length = B.timeline(self.game, 960)
        self.move(plays[5]["t0"] + .5 + B.DELAY_S, "running")
        for w, h, label in PHONES:
            with self.subTest(label):
                self.move(plays[5]["t0"] + .5 + B.DELAY_S, "running")
                p, _ = self.session(viewport={"width": w, "height": h}, is_mobile=True, has_touch=True, device_scale_factor=2)
                self.at(p, plays[5]["i"])
                r = p.evaluate("""() => { const strip = document.querySelector('.pb-tick'), first = strip.querySelector('.pb-tk');
                    for (let i = 0; i < 12; i++) { const c = first.cloneNode(true); c.dataset.copy = String(i); strip.appendChild(c); }
                    strip.scrollIntoView({block: 'center', inline: 'nearest'}); strip.scrollLeft = strip.scrollWidth; const last = strip.lastElementChild, b = last.getBoundingClientRect(), mid = document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2);
                    return {scrolls: strip.scrollWidth > strip.clientWidth, right: b.right, vw: window.innerWidth, height: first.getBoundingClientRect().height, hit: mid === last || last.contains(mid), page: document.documentElement.scrollWidth - window.innerWidth}; }""")
                self.assertTrue(r["scrolls"], r)
                self.assertLessEqual(r["right"], r["vw"] + 1, "the last game is not reachable: " + str(r))
                self.assertTrue(r["hit"], "something covers the last game: " + str(r))
                self.assertGreaterEqual(r["height"], 44, r)
                self.assertLessEqual(r["page"], 0, "the page itself scrolls sideways: " + str(r))

    def test_the_viewer_works_behind_the_rehearsals_sign_in_and_shows_nothing_without_it(self):
        plays, _, length = B.timeline(self.game, 960)
        a = plays[5]
        self.move(a["t0"] + .5 + B.DELAY_S, "running")
        # without credentials: the sign-in challenge, no viewer, no feed content
        c = self.browser.new_context(); self.contexts.append(c)
        p = c.new_page(); self.pages.append(p)
        r = p.goto(self.url + "#/watch")
        self.assertEqual(r.status, 401)
        self.assertFalse(p.locator(".broadcast").count())
        self.assertNotIn("FRESH-UNRELEASED", p.content())
        wrong = self.browser.new_context(http_credentials={"username": USER, "password": PW + "x"}); self.contexts.append(wrong)
        pw = wrong.new_page(); self.pages.append(pw)
        self.assertEqual(pw.goto(self.url + "#/watch").status, 401)
        self.assertFalse(pw.locator(".broadcast").count())
        self.assertTrue(all(x != BASIC for x in self.seen_auth), "the wrong password was accepted")
        # with the credentials: the browser answers the challenge once, and every viewer request after it carries them (no 401 loop, nothing refused mid-broadcast)
        self.seen_auth.clear()
        ok = self.browser.new_context(http_credentials={"username": USER, "password": PW}); self.contexts.append(ok)
        q = ok.new_page(); self.pages.append(q)
        q.on("pageerror", lambda e: self.errors.append(str(e)))
        q.goto(self.url + "#/watch")
        q.wait_for_selector(".broadcast")
        q.wait_for_function("DFL_VIEWER.broadcast().state().position !== null")
        self.at(q, a["i"])
        q.get_by_role("button", name="Pause my view", exact=True).click()
        self.move(plays[8]["t0"] + .5 + B.DELAY_S, "running")
        q.get_by_role("button", name="Resume from here", exact=True).click()
        q.wait_for_timeout(2500)
        first_ok = self.seen_auth.index(BASIC)
        refused_after = [x for x in self.seen_auth[first_ok:] if x != BASIC]
        self.assertEqual(refused_after, [], "%d requests went out without the credentials after the sign-in was answered" % len(refused_after))
        self.assertGreater(len(self.seen_auth), 8)
        self.assertEqual(self.errors, [])


def load_tests(loader, tests, pattern):
    suite = unittest.TestSuite()
    for name in OWN:
        suite.addTest(TwoSessionsMobile(name))
    return suite


if __name__ == "__main__":
    unittest.main()

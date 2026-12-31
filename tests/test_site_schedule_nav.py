"""Navigation to games: there is no Watch now tab; the Schedule opens on the current week; each game of the current season links into the season broadcast.

Real browser, frozen feeds, no network.
"""
import json
import os
import shutil
import socketserver
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, HERE)

from test_site_home import write_variant, unplayed  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except Exception:                                                  # pragma: no cover
    sync_playwright = None

CURRENT = 3


def mid_season(files):
    """Weeks 1 and 2 are final; week 3 is on air (nothing final yet); later weeks are ahead."""
    files["season.json"].update(complete=False, champion=None, phase="regular season")
    files["playoffs.json"].update(status="not started", champion=None, rounds=[], seeds={}, coronation=None, bowl=None)
    for g in files["schedule.json"]["games"]:
        if g["kind"] == "regular" and g["week"] >= CURRENT:
            unplayed(g)


@unittest.skipIf(sync_playwright is None, "playwright is not installed")
class ScheduleNavigation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import preview_site
        cls.tmp = tempfile.mkdtemp()
        cls.root = os.path.join(cls.tmp, "f")
        write_variant(cls.root, mid_season)
        handler = type("H", (preview_site.Handler,), {"feed_root": cls.root, "site_root": preview_site.SITE})
        socketserver.TCPServer.allow_reuse_address = True
        cls.srv = socketserver.TCPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.port = cls.srv.server_address[1]
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.srv.shutdown()
        cls.srv.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def open(self, route):
        page = self.browser.new_page(viewport={"width": 1000, "height": 900})
        self.errors = []
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.goto(f"http://127.0.0.1:{self.port}/#/{route}")
        page.wait_for_selector("#app h1", timeout=15000)
        return page

    def test_there_is_no_watch_now_tab(self):
        page = self.open("schedule")
        tabs = page.eval_on_selector_all("#tabs a", "els => els.map(e => e.textContent.trim())")
        page.close()
        self.assertNotIn("Watch now", tabs)
        self.assertIn("Schedule", tabs)

    def test_the_schedule_tab_opens_on_the_current_week(self):
        page = self.open("standings")
        page.click("#tabs a[data-route=schedule]")
        page.wait_for_selector("#app .chips.weeks")
        self.assertEqual(page.eval_on_selector("#app .chips.weeks a[aria-current=true]", "e => e.textContent.trim()"), str(CURRENT))
        self.assertIn(f"week {CURRENT}", page.inner_text("#app h2").lower())
        page.close()

    def test_another_week_can_still_be_chosen_and_the_tab_returns_to_the_current_week(self):
        page = self.open("schedule/1")
        self.assertEqual(page.eval_on_selector("#app .chips.weeks a[aria-current=true]", "e => e.textContent.trim()"), "1")
        page.click("#tabs a[data-route=schedule]")
        page.wait_for_function(f"document.querySelector('#app h2') && document.querySelector('#app h2').textContent.indexOf('Week {CURRENT}') === 0")
        page.close()

    def test_games_link_into_the_broadcast_only_for_a_broadcast_feed(self):
        page = self.open("schedule")
        page.wait_for_selector("#app .game")
        self.assertEqual(page.locator("#app a.replay", has_text="Watch").count(), 0)          # a plain feed has no broadcast to open
        page.evaluate("DFL_VIEWER.state.status = Object.assign({}, DFL_VIEWER.state.status, {source: 'broadcast'}); DFL_VIEWER.render()")
        page.wait_for_selector("#app a.replay")
        links = page.eval_on_selector_all("#app a.replay", "els => els.filter(e => e.textContent === 'Watch').map(e => e.getAttribute('href'))")
        page.close()
        self.assertTrue(links)
        self.assertTrue(all(l.startswith("#/watch/S") and "%2Freg%3Aw03%3A" in l for l in links), links)
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main()

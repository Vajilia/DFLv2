"""Capture harness for the 14-step DEMO walkthrough screenshots. Disposable fixture, local stand-in for sign-in, placeholder team names, no owner-season data, no secrets (the code and token boxes are shown empty).

  python3 -I tools/walkthrough_capture.py --out DIR      # writes DIR/*.png (about 30 s)

DEMO ONLY: no broadcaster or monitor runs here; a ticker thread and the harness stand in for the broadcaster (the live-controls recording, tools/walkthrough_live.py, uses the real daemon and monitor).
"""
import json, os, sys, threading, time, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
for p in ('src', 'tools', 'tests'):
    sys.path.insert(0, str(ROOT / p))
import broadcast_demo as D
import test_access_browser as TA
from dflsite import broadcast as B

OUT = None
real_prepare = D.prepare


def placeholder_prepare(store, public, specs, length):
    fx = ROOT / 'tests/fixtures/playback_v1/playback'
    idx = json.loads((fx / 'index.json').read_text())
    full = json.loads((fx / idx['games'][0]['file']).read_text())
    for spec in specs:
        for path in spec.split(':', 1)[1].split(','):
            g = json.loads(Path(path).read_text())
            g['teams'] = {'away': {'abbr': 'DMA', 'name': 'Demo Team A', 'colors': ['#8A8F98', '#3B4048', '#C9CDD3']},
                          'home': {'abbr': 'DMB', 'name': 'Demo Team B', 'colors': ['#6E8B74', '#2F4234', '#BFD3C3']}}
            import copy
            g['plays'] = copy.deepcopy(full['plays'][:100])               # a longer demo game so it is still on the air for the whole walkthrough
            for p in g['plays']:
                p['text'] = 'Demo play %d' % p['i']
            g['final'] = dict(g['plays'][-1]['score'])
            g['winner'] = 'home' if g['final']['home'] > g['final']['away'] else 'away'
            g['tie'] = g['final']['home'] == g['final']['away']
            g['traced_plays'] = sum(bool(p['trace']) for p in g['plays'])
            Path(path).write_text(json.dumps(g))
    return real_prepare(store, public, specs, length)


class Walk(TA.GatedOwner):
    def setUp(self):
        D.prepare = placeholder_prepare
        super().setUp()

    def tearDown(self):
        D.prepare = real_prepare
        super().tearDown()

    def shot(self, page, name):
        page.screenshot(path=str(OUT / (name + '.png')), full_page=True)
        print('shot', name, flush=True)

    def test_walk(self):
        lock = threading.Lock(); stop = threading.Event()
        real_move = self.move
        def locked_move(*a, **k):
            with lock:
                return real_move(*a, **k)
        self.move = locked_move
        def ticker():                                              # DEMO ONLY: stands in for the broadcaster process, which releases coverage as the clock advances
            while not stop.is_set():
                with lock:
                    try:
                        self.bc.tick(time.time())
                    except Exception:
                        pass
                stop.wait(.5)
        threading.Thread(target=ticker, daemon=True).start()
        self.addCleanup(stop.set)
        a = self.show(4)
        self.start_owner()
        o = self.browser.new_page(viewport={'width': 1000, 'height': 900}); self.pages.append(o)
        o.goto(self.ourl + '/'); o.wait_for_selector('input[name=email]')
        self.shot(o, '01_signin_email')
        o.fill('input[name=email]', TA.EMAIL); o.click('button'); o.wait_for_selector('input[name=pin]')
        self.shot(o, '02_signin_code_empty')
        o.fill('input[name=pin]', self.last_pin()); o.click('button'); o.wait_for_selector('#token', timeout=10000)
        self.shot(o, '03_owner_token_empty')
        o.fill('#token', TA.TOKEN); o.click('#auth button'); o.wait_for_selector('#panel', state='visible', timeout=10000)
        self.shot(o, '04_owner_page_unlocked')
        with o.expect_popup() as pop:
            o.click('#openviewer')
        v = pop.value; self.pages.append(v)
        v.on('pageerror', lambda e: self.errors.append('viewer: ' + str(e)))
        v.wait_for_selector('.broadcast', timeout=15000)
        v.wait_for_function('DFL_VIEWER.broadcast().state().position !== null')
        o.wait_for_selector('#pairing:has-text("Paired")', timeout=15000)
        v.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % a['i'], timeout=15000)
        v.wait_for_timeout(1200)
        self.shot(v, '05_watch_now')
        # 3D
        try:
            v.get_by_role('button', name='3D view (beta)', exact=True).click()
            v.wait_for_function("DFL_VIEWER.broadcast().state().renderer === '3d'", timeout=20000)
            v.wait_for_timeout(2500)
            self.shot(v, '06_three_d')
            v.get_by_role('button', name='Standard view', exact=True).click()
            v.wait_for_function("DFL_VIEWER.broadcast().state().renderer === '2d'", timeout=10000)
        except Exception as e:
            print('3D step failed:', type(e).__name__, str(e)[:200], flush=True)
        v.wait_for_timeout(800)
        # hold, switch game
        v.get_by_role('button', name='Pause my view', exact=True).click()
        self.move(a['t0'] + B.DELAY_S + 20, 'running', lease=600)       # the shared broadcast carries on; this view stays
        v.wait_for_timeout(5500)
        self.shot(v, '07_my_view_held_broadcast_moves_on')
        btns = v.locator('.bc-games button')
        print('game buttons', btns.count(), flush=True)
        btns.nth(btns.count() - 1).click()
        v.wait_for_timeout(1500)
        self.shot(v, '08_other_game_same_held_time')
        # shared pause from the owner page
        o.click('#pause'); o.wait_for_timeout(600)
        pos = v.evaluate('DFL_VIEWER.broadcast().state().position')
        self.move(pos, 'paused')                                     # DEMO ONLY: no broadcaster process runs here, so the harness applies the pause to the demo clock as the real broadcaster would
        v.wait_for_timeout(2500)
        self.shot(o, '09a_owner_shared_pause_owner_page')
        self.shot(v, '09b_owner_shared_pause_viewer')
        self.move(pos, 'running', lease=600)                          # DEMO ONLY: and resumes it (the real Resume button needs the monitor's heartbeat, which the demo does not have)
        v.wait_for_timeout(1500)
        # mark
        v.get_by_role('button', name='Mark this moment', exact=True).click()
        v.wait_for_selector('.bc-mark span:text-is("Saved.")', timeout=15000)
        self.assertTrue(self.until(lambda: len(self.notes()) == 1, 10))
        o.wait_for_timeout(1500)
        self.shot(v, '10a_mark_saved_viewer')
        self.shot(o, '10b_mark_saved_owner')
        # resume own view, then live
        v.get_by_role('button', name='Resume from here', exact=True).click()
        v.wait_for_timeout(1800)
        self.shot(v, '11_resumed_where_left_off')
        v.get_by_role('button', name='Jump to live', exact=True).first.click()
        v.wait_for_timeout(1500)
        self.shot(v, '12_back_at_live')
        print('errors', self.errors, flush=True)


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    OUT = Path(ap.parse_args().out).resolve()
    OUT.mkdir(parents=True, exist_ok=True)
    suite = unittest.TestSuite([Walk('test_walk')])
    unittest.TextTestRunner(verbosity=1).run(suite)

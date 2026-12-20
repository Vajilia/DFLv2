"""'Mark this moment': the viewer's position-only bridge, the owner page, and what is saved. Real browsers, a fresh isolated public tree, never the league."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'tests'))
from dflsite import broadcast as B
import owner_control as OCT
import test_site_broadcast as TB

TOKEN = 'owner-token-0123456789abcdef'


class MarkBrowser(TB.BroadcastPage):
    """The broadcast page harness, with an owner page beside it. Only this class's own tests run (the inherited ones belong to test_site_broadcast)."""
    OWNER = True

    def setUp(self):
        super().setUp()
        self.guard = os.path.join(self.tmp.name, 'guard'); os.makedirs(self.guard)
        tf = os.path.join(self.tmp.name, 'owner_token')
        fd = os.open(tf, os.O_WRONLY | os.O_CREAT, 0o600)
        with os.fdopen(fd, 'w') as f:
            f.write(TOKEN + '\n')
        self.token_file = tf
        self.osrv = None

    def tearDown(self):
        if self.osrv:
            self.osrv.shutdown(); self.osrv.server_close()
        super().tearDown()

    def start_owner(self, configure=True, viewer_url=True):
        self.osrv, _ = OCT.build_server(self.store, self.public, self.guard, self.token_file, 0, viewer_url=(self.url + '#/watch') if viewer_url else None, run='')
        threading.Thread(target=self.osrv.serve_forever, daemon=True).start()
        self.ourl = 'http://127.0.0.1:%d' % self.osrv.server_address[1]
        if configure:
            Path(self.tmp.name, 'config.js').write_text('window.DFL_CONFIG={broadcastOnly:true,broadcast:"/broadcast/",ownerOrigin:"%s"};' % self.ourl)

    def owner_page(self):
        p = self.browser.new_page(viewport={'width': 1000, 'height': 900})
        self.pages.append(p)
        p.on('pageerror', lambda e: self.errors.append('owner: ' + str(e)))
        p.goto(self.ourl + '/')
        p.fill('#token', TOKEN)
        p.click('#auth button')
        p.wait_for_selector('#panel', state='visible', timeout=10000)
        return p

    def paired(self, play_pos=None):
        """Owner page opens the viewer in a window of its own and the two pair. Returns (owner, viewer)."""
        o = self.owner_page()
        with o.expect_popup() as pop:
            o.click('#openviewer')
        v = pop.value
        self.pages.append(v)
        v.on('pageerror', lambda e: self.errors.append('viewer: ' + str(e)))
        v.on('request', lambda r: self.requests.append(r.url))
        v.wait_for_selector('.broadcast', timeout=15000)
        v.wait_for_function('DFL_VIEWER.broadcast().state().position !== null')
        o.wait_for_selector('#pairing:has-text("Paired")', timeout=15000)
        return o, v

    def notes(self):
        path = os.path.join(self.store, 'owner_control', 'review', 'notes.jsonl')
        if not os.path.exists(path):
            return []
        with open(path) as f:
            return [json.loads(x) for x in f.read().splitlines()]

    def until(self, fn, secs=10):
        end = time.time() + secs
        while time.time() < end:
            if fn():
                return True
            time.sleep(.1)
        return False

    def show(self, plays_index=4):
        plays, _, _ = B.timeline(self.game, 960)
        a = plays[plays_index]
        self.move(a['t0'] + .5 + B.DELAY_S, 'running', lease=600)
        return a

    # ------------------------------------------------------------------------------------------------------------------------------------------------------------------

    def test_a_mark_records_the_frame_on_screen_whether_the_view_is_held_behind_or_live(self):
        a = self.show()
        self.start_owner()
        o, v = self.paired()
        v.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % a['i'], timeout=15000)
        v.get_by_role('button', name='Mark this moment', exact=True).click()                     # at live
        self.assertTrue(self.until(lambda: len(self.notes()) == 1))
        self.assertEqual((self.notes()[0]['mark']['mode'], self.notes()[0]['mark']['play']), ('live', a['i']))
        v.get_by_role('button', name='Pause my view', exact=True).click()
        st = v.evaluate('DFL_VIEWER.broadcast().state()')
        self.move(a['t0'] + 40, 'running', lease=600)               # the broadcast carries on; the held view does not
        v.wait_for_timeout(1200)
        v.get_by_role('button', name='Mark this moment', exact=True).click()
        self.assertTrue(self.until(lambda: len(self.notes()) == 2), 'saved by the owner page')
        n = self.notes()[1]['mark']
        self.assertEqual((n['gid'], n['play'], n['mode'], n['surface'], n['run'], n['v']), (self.game['gid'], a['i'], 'held', '2d', '', 1))
        self.assertAlmostEqual(n['pos'], st['view'], delta=.06, msg='the viewed position, not the live clock')
        self.assertLess(n['pos'], st['position'] + 30)
        v.wait_for_selector('.bc-mark span:has-text("Saved.")', timeout=10000)
        self.assertFalse(v.locator('.bc-mark-code input').is_visible(), 'a saved mark leaves no stale code box')
        # resumed from here: running behind live
        v.get_by_role('button', name='Resume from here', exact=True).click()
        v.wait_for_timeout(600)
        v.get_by_role('button', name='Mark this moment', exact=True).click()
        self.assertTrue(self.until(lambda: len(self.notes()) == 3))
        self.assertEqual(self.notes()[2]['mark']['mode'], 'behind')
        self.assertLess(self.notes()[2]['mark']['pos'], v.evaluate('DFL_VIEWER.broadcast().state().position') - 5)
        # the finished game, jumping to live: the replay view has no play
        v.get_by_role('button', name='Jump to live', exact=True).click()
        v.wait_for_function("DFL_VIEWER.broadcast().state().play !== undefined", timeout=5000)
        v.wait_for_timeout(800)
        v.get_by_role('button', name='Mark this moment', exact=True).click()
        self.assertTrue(self.until(lambda: len(self.notes()) == 4))
        self.assertEqual((self.notes()[3]['mark']['mode'], self.notes()[3]['mark']['play']), ('final', None))
        self.assertEqual(len({x['mark']['id'] for x in self.notes()}), 4)
        self.assertEqual([e for e in self.errors if 'Failed to load resource' not in e], [])

    def test_the_3d_surface_is_recorded(self):
        a = self.show()
        self.start_owner()
        o, v = self.paired()
        v.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % a['i'], timeout=15000)
        self.three_d(v)
        v.wait_for_function("DFL_VIEWER.broadcast().inspect() && DFL_VIEWER.broadcast().inspect().players.length === 22", timeout=15000)
        v.get_by_role('button', name='Mark this moment', exact=True).click()
        self.assertTrue(self.until(lambda: len(self.notes()) == 1))
        self.assertEqual(self.notes()[0]['mark']['surface'], '3d')

    def test_the_viewer_sends_only_the_position_fields_and_never_holds_anything_else(self):
        self.show(); self.start_owner()
        o, v = self.paired()
        # what the viewer posts to the owner window, captured at the owner end
        o.evaluate("window.__got = []; window.addEventListener('message', e => window.__got.push(JSON.stringify(e.data)))")
        v.wait_for_function("document.querySelector('.broadcast').dataset.play !== undefined", timeout=15000)
        v.get_by_role('button', name='Mark this moment', exact=True).click()
        self.assertTrue(self.until(lambda: len(o.evaluate('window.__got')) >= 1))
        got = [json.loads(x) for x in o.evaluate('window.__got')]
        marks = [g for g in got if g.get('type') == 'mark']
        self.assertEqual(len(marks), 1)
        self.assertEqual(set(marks[0]), {'dfl', 'v', 'type', 'nonce', 'mark'})
        self.assertEqual(set(marks[0]['mark']), {'v', 'run', 'gid', 'play', 'pos', 'mode', 'surface', 'id'})
        import re
        source = (ROOT / 'site/assets/ownerbridge.js').read_text()
        source = re.sub(r'/\*.*?\*/', '', source, flags=re.S)
        source = re.sub(r'//[^\n]*', '', source)                          # comments are not capabilities
        self.assertIsNone(re.search(r'postMessage\([^)]*[\'"]\*[\'"]', source), 'no wildcard target origin')
        self.assertEqual(len(re.findall(r'postMessage\(', source)), 1, 'one place posts, to the one configured origin')
        for word in ('token', 'X-Owner', 'fetch(', 'XMLHttpRequest', 'localStorage', 'sessionStorage', '/api/'):
            self.assertNotIn(word, source, 'the viewer-side bridge has no token, write or storage capability')

    def test_without_pairing_the_button_gives_a_position_code_the_owner_page_accepts_once(self):
        a = self.show(); self.start_owner()
        v = self.page()                                           # opened by hand: no opener, never paired
        v.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % a['i'], timeout=15000)
        v.get_by_role('button', name='Mark this moment', exact=True).click()
        v.wait_for_selector('.bc-mark-code input', state='visible')
        code = v.input_value('.bc-mark-code input')
        self.assertTrue(code.startswith('dflmark1.'))
        self.assertIn('not paired', v.inner_text('.bc-mark').lower())
        self.assertEqual(self.notes(), [])
        o = self.owner_page()
        for _ in range(2):                                         # pasting the same code twice saves it once
            o.fill('#code', code); o.click('#usecode')
            o.wait_for_selector('#markinfo:has-text("note 1")', timeout=10000)
        self.assertEqual(len(self.notes()), 1)
        self.assertEqual(self.notes()[0]['mark']['gid'], self.game['gid'])
        o.fill('#code', 'dflmark1.not-valid'); o.click('#usecode')
        o.wait_for_selector('#markinfo:has-text("not a valid position code")')
        self.assertEqual(len(self.notes()), 1)

    def test_a_viewer_page_that_was_refreshed_is_no_longer_paired_and_says_so_then_pairs_again(self):
        self.show(); self.start_owner()
        o, v = self.paired()
        v.reload(); v.wait_for_selector('.broadcast'); v.wait_for_function('DFL_VIEWER.broadcast().state().position !== null')
        v.wait_for_function("document.querySelector('.broadcast').dataset.play !== undefined", timeout=15000)
        v.get_by_role('button', name='Mark this moment', exact=True).click()
        v.wait_for_selector('.bc-mark-code input', state='visible')                # nothing is lost silently
        self.assertEqual(self.notes(), [])
        o.click('#openviewer')                                                    # the owner asks again: the same window answers a fresh pairing
        o.wait_for_selector('#pairing:has-text("Paired")', timeout=15000)
        v2 = v
        v2.get_by_role('button', name='Mark this moment', exact=True).click()
        self.assertTrue(self.until(lambda: len(self.notes()) == 1))

    def test_messages_from_any_other_origin_or_window_are_ignored_at_both_ends(self):
        self.show(); self.start_owner()
        o, v = self.paired()
        # a forged pair request from the viewer's own origin (not the owner origin) pairs nothing
        w = self.page()
        w.evaluate("window.postMessage({dfl:'owner', v:1, type:'pair', nonce:'abcdefgh1234'}, '*')")
        w.wait_for_timeout(400)
        w.wait_for_function("document.querySelector('.broadcast').dataset.play !== undefined", timeout=15000)
        w.get_by_role('button', name='Mark this moment', exact=True).click()
        w.wait_for_selector('.bc-mark span:has-text("not paired")', timeout=3000)      # at once, not after a timeout
        w.wait_for_selector('.bc-mark-code input', state='visible', timeout=3000)
        # a forged mark posted into the owner page by the owner page itself (wrong origin) saves nothing
        n0 = len(self.notes())
        o.evaluate("window.postMessage({dfl:'viewer', v:1, type:'mark', nonce:'x', mark:{v:1,run:'',gid:'%s',play:1,pos:1,mode:'live',surface:'2d',id:'forged-0000001'}}, '*')" % self.game['gid'])
        o.wait_for_timeout(500)
        self.assertEqual(len(self.notes()), n0)

    def test_the_owner_page_refuses_what_the_schema_or_the_run_or_the_schedule_does_not_allow(self):
        self.show(); self.start_owner()
        o = self.owner_page()
        def post(mark, token=TOKEN):
            req = Request(self.ourl + '/api/notes', json.dumps({'mark': mark, 'category': 'other', 'text': '', 'corrects': None}).encode(),
                          {'X-Owner-Token': token, 'Content-Type': 'application/json', 'Origin': self.ourl, 'Host': self.ourl[7:]}, method='POST')
            try:
                with urlopen(req) as r:
                    return r.status, json.loads(r.read())
            except HTTPError as e:
                return e.code, json.loads(e.read())
        good = {'v': 1, 'run': '', 'gid': self.game['gid'], 'play': 2, 'pos': 10.5, 'mode': 'live', 'surface': '2d', 'id': 'api-mark-000001'}
        self.assertEqual(post(good)[0], 200)
        self.assertEqual(post(good)[1]['result'], 'duplicate')
        self.assertEqual(post(good, token='wrong')[0], 401)
        self.assertEqual(post(dict(good, id='api-mark-000002', run='dfl:9'))[0], 409)
        self.assertEqual(post(dict(good, id='api-mark-000003', gid='no-such-game'))[0], 409)
        self.assertEqual(post(dict(good, id='api-mark-000004', extra=1))[0], 400)
        self.assertEqual(post(dict(good, id='api-mark-000005', pos=-3))[0], 400)
        self.assertEqual(len(self.notes()), 1)
        # another origin may not even ask
        req = Request(self.ourl + '/api/notes', json.dumps({'mark': good}).encode(), {'X-Owner-Token': TOKEN, 'Content-Type': 'application/json', 'Origin': self.url.rstrip('/')}, method='POST')
        with self.assertRaises(HTTPError) as e:
            urlopen(req)
        self.assertEqual(e.exception.code, 403)

    def test_detail_added_on_the_owner_page_is_a_correction_that_names_the_mark_and_stays_private(self):
        self.show(); self.start_owner()
        o, v = self.paired()
        v.wait_for_function("document.querySelector('.broadcast').dataset.play !== undefined", timeout=15000)
        v.get_by_role('button', name='Mark this moment', exact=True).click()
        self.assertTrue(self.until(lambda: len(self.notes()) == 1))
        o.select_option('#cat', 'wrong'); o.fill('#notetext', 'SECRET <b>NOTE</b> TEXT'); o.click('#addnote')
        o.wait_for_selector('#notemsg:has-text("Saved as note 2")')
        ns = self.notes()
        self.assertEqual(ns[1]['corrects'], ns[0]['mark']['id']); self.assertEqual(ns[1]['text'], 'SECRET <b>NOTE</b> TEXT'); self.assertEqual(ns[1]['category'], 'wrong')
        self.assertEqual(ns[0]['text'], '')                                         # the first line is never edited
        self.assertNotIn('<b>', o.inner_html('#markinfo'))                          # shown as text only
        # nothing of it is public or in any request the viewer made
        blob = b''.join(f.read_bytes() for f in Path(self.public).rglob('*') if f.is_file())
        for needle in (b'SECRET', ns[0]['mark']['id'].encode()):
            self.assertNotIn(needle, blob)
        self.assertFalse([u for u in self.requests if '/api/notes' in u or ns[0]['mark']['id'] in u or 'SECRET' in u])
        for path in (self.url + 'owner_control/review/notes.jsonl', self.url + 'broadcast/owner_control/review/notes.jsonl'):
            with self.assertRaises(HTTPError):
                urlopen(path)

    def test_the_viewer_cannot_reach_the_owner_api_and_the_owner_page_cannot_be_framed_or_read(self):
        self.show(); self.start_owner()
        o, v = self.paired()
        res = v.evaluate("""async (u) => { try { const r = await fetch(u + '/api/status', {headers: {'X-Owner-Token': 'x'}}); return 'reached ' + r.status; } catch (e) { return 'blocked'; } }""", self.ourl)
        self.assertEqual(res, 'blocked')
        res = v.evaluate("""async (u) => { try { const r = await fetch(u + '/api/status', {mode: 'no-cors'}); return r.type + ':' + (await r.text()).length; } catch (e) { return 'blocked'; } }""", self.ourl)
        self.assertIn(res, ('blocked', 'opaque:0'))
        with urlopen(Request(self.ourl + '/', headers={'Host': self.ourl[7:]})) as r:
            h = {k.lower(): x for k, x in r.getheaders()}
        self.assertIn("frame-ancestors 'none'", h['content-security-policy'])
        self.assertEqual(h['x-frame-options'], 'DENY'); self.assertEqual(h['cache-control'], 'no-store')
        self.assertNotIn('access-control-allow-origin', h)
        self.assertNotIn('cross-origin-opener-policy', h, 'the owner page must keep its window handle on the viewer it opened')
        # no token anywhere the viewer's origin can see
        self.assertEqual(v.evaluate("JSON.stringify([localStorage, sessionStorage, document.cookie])").count(TOKEN), 0)
        self.assertFalse(o.evaluate("JSON.stringify([localStorage, sessionStorage, document.cookie])").count(TOKEN))

    def test_an_ordinary_viewer_has_no_mark_button_and_never_loads_the_bridge(self):
        self.show(); self.start_owner(configure=False)
        p = self.page()
        self.assertEqual(p.locator('.bc-mark').count(), 0)
        self.assertFalse([u for u in self.requests if 'ownerbridge' in u])
        self.assertEqual(p.evaluate('typeof window.DFLOwnerBridge'), 'undefined')
        self.assertEqual(self.errors, [])

    def test_a_mark_made_in_the_instant_of_a_game_switch_is_never_the_game_that_was_not_shown(self):
        a = self.show(); self.start_owner()
        o, v = self.paired()
        v.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % a['i'], timeout=15000)
        n = v.locator('.bc-games button').count()
        self.assertGreaterEqual(n, 1)
        shown = v.evaluate("""() => { const b = document.querySelectorAll('.bc-games button'); const before = DFL_VIEWER.broadcast().state().selected;
            b[b.length - 1].click(); document.querySelector('.bc-mark button').click(); return before; }""")
        v.wait_for_timeout(1500)
        for note in self.notes():
            m = note['mark']
            self.assertEqual(m['gid'], shown, 'a mark is never for a game that was not on screen at the press')


del_names = [n for n in dir(TB.BroadcastPage) if n.startswith('test_')]
for _n in del_names:
    setattr(MarkBrowser, _n, None)                                  # the inherited tests are test_site_broadcast's own


if __name__ == '__main__':
    unittest.main()

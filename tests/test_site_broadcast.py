"""Real browser checks against a fresh isolated public tree, never the production league."""
import copy
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'tools'))
from dflsite import broadcast as B
import broadcast_demo as D
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, 'Playwright is required')
class BroadcastPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    SAC_HOME = ('test_the_club_with_its_own_field_marks_has_them_in_3d_and_nobody_else_does',)
    DISTINCT_SCORES = ('runTest',)          # used by the private preview script only
    SHORT_FIRST = ('test_a_final_game_is_kept_on_screen_and_the_games_on_the_air_there_are_only_offered', 'test_a_view_behind_live_shows_no_final_and_no_choices_until_its_own_view_reaches_the_end', 'test_a_following_view_shows_the_final_on_the_far_side_of_the_boundary_and_not_before_it')
    REQUIRE_BASIC = None                      # 'Basic xxx': the server answers 401 to anything without it
    TWO_WINDOWS = ('test_a_held_view_in_one_window_is_not_moved_or_told_about_the_next_window',)

    def window_specs(self, path, path2, path3):
        if self._testMethodName in self.TWO_WINDOWS:
            return ['0:'+path+','+path2, '1500:'+path3]
        return ['0:'+path+','+path2]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store, self.public = [os.path.join(self.tmp.name, x) for x in ('private', 'public')]
        fixture = ROOT/'tests/fixtures/playback_v1/playback'
        idx = json.loads((fixture/'index.json').read_text())
        original = json.loads((fixture/idx['games'][0]['file']).read_text())
        # New identities and narrative markers: these games/results have never been published.
        self.game = copy.deepcopy(original)
        self.game.update(gid='S901/reg:w01:g01', id='reg:w01:g01', season=901)
        self.game['plays'] = self.game['plays'][:10]
        for i,p in enumerate(self.game['plays']):
            p['text'] = 'FRESH-UNRELEASED-PLAY-%d' % i
            p['score'] = {'away':i, 'home':i+1}
        if self._testMethodName in self.SAC_HOME:
            self.game['teams']['home']['abbr'] = 'SAC'
        self.game['final'] = dict(self.game['plays'][-1]['score'])
        self.game['winner'] = 'home'
        self.game['tie'] = False
        self.game['traced_plays'] = sum(bool(p['trace']) for p in self.game['plays'])
        other = copy.deepcopy(self.game)
        other['gid'] = 'S901/reg:w01:g02'
        other['id'] = 'reg:w01:g02'
        for i,q in enumerate(other['plays']):
            q['text'] = 'FRESH-UNRELEASED-OTHER-%d' % i
            if self._testMethodName in self.DISTINCT_SCORES:
                q['score'] = {'away': 3 * i, 'home': 2 * i}
        if self._testMethodName in self.DISTINCT_SCORES:
            other['final'] = dict(other['plays'][-1]['score'])
        path = os.path.join(self.tmp.name, 'first.json')
        path2 = os.path.join(self.tmp.name, 'second.json')
        if self._testMethodName in self.SHORT_FIRST:           # the first game is the shorter one, so the second is still on the air when it ends
            self.game['plays'] = self.game['plays'][:4]
            self.game['final'] = dict(self.game['plays'][-1]['score'])
            self.game['traced_plays'] = sum(bool(p['trace']) for p in self.game['plays'])
        Path(path).write_text(json.dumps(self.game))
        Path(path2).write_text(json.dumps(other))
        third = copy.deepcopy(self.game)
        third.update(gid='S901/reg:w02:g01', id='reg:w02:g01')
        for i,q in enumerate(third['plays']):
            q['text'] = 'FRESH-UNRELEASED-LATER-%d' % i
        path3 = os.path.join(self.tmp.name, 'third.json')
        Path(path3).write_text(json.dumps(third))
        D.prepare(self.store, self.public, self.window_specs(path, path2, path3), 960)
        self.bc = B.Broadcaster(self.store, self.public)
        self.bc.clock.start(time.time())
        self.move(0, 'paused')
        outer = self
        self.delays = {}
        class Handler(D.Handler):
            public = outer.public
            def _file(self):
                path = self.path.split('?',1)[0]
                if path == '/':
                    return str(ROOT/'site/index.html')
                if path == '/assets/config.js':
                    return str(Path(outer.tmp.name)/'config.js')
                if path.startswith('/assets/'):
                    name = path[len('/assets/'):]
                    parts = name.split('/')
                    if all(x and not x.startswith('.') for x in parts) and len(parts) <= 3 and (ROOT/'site/assets'/name).is_file():
                        return str(ROOT/'site/assets'/name)
                    return None
                return super()._file()
            def do_GET(self, head=False):
                try:
                    self._get(head)
                except (BrokenPipeError, ConnectionResetError):
                    pass                      # the page gave up on a slow answer
            def _get(self, head=False):
                if outer.REQUIRE_BASIC is not None:                       # a private rehearsal: every request needs the credentials (tests/test_two_sessions_mobile.py)
                    got = self.headers.get('Authorization')
                    outer.seen_auth.append(got)
                    if got != outer.REQUIRE_BASIC:
                        self.send_response(401)
                        self.send_header('WWW-Authenticate', 'Basic realm="rehearsal"')
                        self.send_header('Content-Length', '0')
                        self.end_headers()
                        return
                for key, secs in list(outer.delays.items()):          # a slow network for chosen paths
                    if key in self.path:
                        time.sleep(secs)
                # The protocol demo's original server needs a CSS content type for site assets.
                full = self._file()
                if full and full.endswith('.css'):
                    raw=Path(full).read_bytes()
                    self.send_response(200)
                    self.send_header('Content-Type','text/css')
                    self.send_header('Content-Length', str(len(raw)))
                    self.end_headers()
                    if not head:
                        self.wfile.write(raw)
                else:
                    super().do_GET(head)
        Path(self.tmp.name, 'config.js').write_text('window.DFL_CONFIG={broadcastOnly:true,broadcast:"/broadcast/"};')
        self.server = D.Server(('127.0.0.1',0),Handler)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
        self.url='http://127.0.0.1:%d/' % self.server.server_address[1]
        self.pages=[]
        self.errors=[]
        self.requests=[]
        self.seen_auth=[]

    def tearDown(self):
        for p in self.pages:
            p.close()
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def move(self, pos, state='paused', lease=90):
        now=time.time()
        self.bc.lease=lease
        st=self.bc.clock.state()
        st.update(state=state,anchor_pos=pos,anchor_wall=now,lease_until=now+lease,epoch=st['epoch']+1)
        self.bc.clock._write(st,'test-position',now)
        self.bc.tick(now)

    SPY = '''
      (function () {
        window.__presented = []; window.__seq = [];
        var real; Object.defineProperty(window, 'DFLPlayback', {configurable: true, get: function () { return real; }, set: function (v) {
          real = Object.assign({}, v, {create: function (o) {
            var h = v.create(o), pr = h.present;
            h.present = function (play, sec, prev, ctx) { window.__presented.push({live: !!o.live, play: JSON.parse(JSON.stringify(play)), prev: prev, ctx: ctx ? JSON.parse(JSON.stringify(ctx)) : null}); return pr.apply(h, arguments); };
            return h;
          }});
        }});
        setInterval(function () { var b = document.querySelector('.broadcast'); if (b && b.dataset.play !== undefined && b.dataset.play !== '') { var l = window.__seq; if (l[l.length - 1] !== b.dataset.gid + ':' + b.dataset.play) l.push(b.dataset.gid + ':' + b.dataset.play); } }, 50);
        var skip = 0, real0 = performance.now.bind(performance); window.__skip = function (ms) { skip += ms; }; performance.now = function () { return real0() + skip; };
      })();
    '''

    def page(self, width=1000, skew=0, spy=False):
        p=self.browser.new_page(viewport={'width':width,'height':900})
        if spy:
            p.add_init_script(self.SPY)
        if skew:
            p.add_init_script('Date.now = () => %d;' % skew)
        p.on('pageerror',lambda e:self.errors.append(str(e)))
        p.on('request',lambda r:self.requests.append(r.url))
        self.pages.append(p)
        p.goto(self.url+'#/watch')
        p.wait_for_selector('.broadcast')
        p.wait_for_function('DFL_VIEWER.broadcast().state().position !== null')
        return p

    def test_fresh_public_tree_and_frontend_do_not_read_computed_results(self):
        self.move(-20)
        p=self.page()
        p.wait_for_function("document.querySelector('.bc-stage').textContent === ''")
        public_bytes=b''.join(f.read_bytes() for f in Path(self.public).rglob('*') if f.is_file())
        self.assertNotIn(b'FRESH-UNRELEASED',public_bytes)
        self.assertFalse(p.locator('.pb-canvas').count())
        slug=B.safe(self.game['gid'])
        for path in ('broadcast/live/'+slug+'/head.json','broadcast/live/'+slug+'/end.json','broadcast/replays/'+slug+'.json','private/clock.json','feed/latest.json','feed/status.json','feed/playback/index.json'):
            with self.assertRaises(HTTPError) as err:
                urlopen(self.url+path)
            self.assertEqual(err.exception.code,404)
        self.assertFalse(any('/feed/' in r for r in self.requests))
        self.assertEqual(self.errors,[])

    def test_watch_now_says_the_same_season_word_as_the_rest_of_the_site(self):
        self.move(0, 'running')
        p=self.page()
        def line(status):
            p.evaluate("s => { DFL_VIEWER.state.status = s; }", status)
            p.wait_for_timeout(350)
            return p.inner_text('.broadcast p.notice[role=status]')
        now=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        old=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time()-400))
        def st(word, at=now, runner='paused'):
            return {'format':'dfl-feed-status','format_version':1,'source':'broadcast','checked_at':at,'season_state':word,'export':{'ok':True},
                    'runner':{'state':runner,'updated_at':at}}
        self.assertTrue(line(None).startswith('Broadcast '))
        self.assertTrue(line(st('finishing')).startswith('Season finishing'))
        self.assertTrue(line(st('complete')).startswith('Season complete'))
        self.assertTrue(line(st('complete', old)).startswith('Updates may be stalled'), 'a stale heartbeat is a warning, never a complete')
        self.assertTrue(line(st('complete', runner='error')).startswith('The broadcast publisher stopped'))
        self.assertTrue(line(st('complete')).startswith('Season complete'))
        self.assertEqual(self.errors,[])

    # ---- one viewing position: pause, resume, switching, release safety, gaps and connection loss ---------------------------------------------------------------------------

    def release_bound(self, pos, start=0):
        """The plays the server may have published at broadcast position `pos`: those that start before the end of the last released segment."""
        return (int((pos - start) // B.SEG_S) + 1) * B.SEG_S

    def test_a_paused_view_pins_every_surface_and_fetches_nothing_new(self):
        plays,_,length=B.timeline(self.game,960)
        a=plays[5]
        pos=a['t0']+.5+B.DELAY_S
        self.move(pos,'running')
        p=self.page(spy=True)
        p.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % a['i'],timeout=15000)
        p.get_by_role('button',name='Pause my view',exact=True).click()
        held=p.evaluate('DFL_VIEWER.broadcast().state().view')
        mark=len(self.requests)
        # the broadcast moves on past a score and past the end of both games while this view is paused
        self.move(length+B.DELAY_S+4,'running')
        p.wait_for_timeout(3500)
        st=p.evaluate('DFL_VIEWER.broadcast().state()')
        self.assertTrue(st['held'])
        self.assertAlmostEqual(st['view'],held,places=1)
        self.assertEqual(p.locator('.broadcast').get_attribute('data-play'),str(a['i']))
        later=[r for r in self.requests[mark:] if '/broadcast/live/' in r or '/broadcast/replays/' in r]
        self.assertFalse([r for r in later if r.endswith('end.json') or '/replays/' in r],later)
        segs=[int(r.rsplit('/s',1)[1][:4]) for r in later if r.rsplit('/',1)[1].startswith('s') and r.endswith('.json')]
        self.assertTrue(all(n<=int((held-self.window_start())//B.SEG_S) for n in segs),('a held view asks only for what its own position needs',segs))
        # no other game's result, no completed list entry and no final score for a game this view has not finished
        text=p.inner_text('.broadcast')
        self.assertNotIn('Replay',text)
        self.assertNotIn('Final',p.inner_text('.broadcast > .notice:not([role=status])'))
        self.assertFalse(p.locator('.bc-game', has_text='Replay').count())
        for k in range(a['i']+1,10):
            self.assertNotIn('FRESH-UNRELEASED-PLAY-%d' % k,text)
        # the renderer was only ever given plays up to the one on screen, with the unfinished play's result and score masked
        for rec in p.evaluate('window.__presented'):
            if not rec['live'] or not rec['ctx']:
                continue
            ctx=rec['ctx']
            self.assertEqual(len(ctx['plays']),ctx['idx']+1)
            self.assertEqual(ctx['plays'][-1]['i'],rec['play']['i'])
            if rec['play']['trace'] and rec['play']['text']=='Play in progress.':
                self.assertEqual(rec['play']['score'],rec['prev'])
                self.assertEqual(rec['play']['kind'],'snap')
        # resume carries on from the same play, in order
        p.get_by_role('button',name='Resume from here',exact=True).click()
        p.wait_for_function("DFL_VIEWER.broadcast().state().view > %f" % (held+1.2),timeout=8000)
        p.wait_for_timeout(200)
        seq=[x for x in p.evaluate('window.__seq')]
        nums=[int(x.rsplit(':',1)[1]) for x in seq]
        self.assertEqual(nums,list(range(nums[0],nums[-1]+1)),('no play skipped or repeated',seq))
        self.assertFalse(p.evaluate('DFL_VIEWER.broadcast().state().follow'))
        p.get_by_role('button',name='Jump to live',exact=True).click()
        self.assertIn('At live',p.locator('.bc-controls').inner_text())
        self.assertEqual(self.errors,[])

    def window_start(self):
        return B.get(os.path.join(self.public,'broadcast','schedule.json'))['windows'][0]['start_s']

    def test_switching_games_while_paused_keeps_the_position(self):
        plays,_,length=B.timeline(self.game,960)
        a=plays[6]
        self.move(a['t0']+.5+B.DELAY_S,'running')
        p=self.page(spy=True)
        p.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % a['i'],timeout=15000)
        p.get_by_role('button',name='Pause my view',exact=True).click()
        held=p.evaluate('DFL_VIEWER.broadcast().state().view')
        self.move(length+B.DELAY_S+4,'running')
        p.locator('.bc-game[data-gid="S901/reg:w01:g02"]').click()
        p.wait_for_function("document.querySelector('.broadcast').dataset.gid === 'S901/reg:w01:g02'",timeout=10000)
        st=p.evaluate('DFL_VIEWER.broadcast().state()')
        self.assertTrue(st['held'])
        self.assertAlmostEqual(st['view'],held,places=1)
        self.assertEqual(p.locator('.broadcast').get_attribute('data-play'),str(a['i']),'the other game is shown at the same position, not at live')
        p.locator('.bc-game[data-gid="S901/reg:w01:g01"]').click()
        p.wait_for_function("document.querySelector('.broadcast').dataset.gid === 'S901/reg:w01:g01'",timeout=10000)
        self.assertEqual(p.locator('.broadcast').get_attribute('data-play'),str(a['i']))
        for k in range(a['i']+1,10):
            self.assertNotIn('FRESH-UNRELEASED-PLAY-%d' % k,p.inner_text('.broadcast'))
        self.assertEqual(self.errors,[])

    def test_nothing_is_published_or_requested_ahead_of_the_release_boundary(self):
        plays,_,length=B.timeline(self.game,960)
        pos=plays[3]['t0']+1+B.DELAY_S
        self.move(pos,'paused')
        seen=[]
        p=self.page(spy=True)
        p.on('response',lambda r:seen.append((r.url,r.status)) if '/broadcast/live/' in r.url or '/broadcast/replays/' in r.url else None)
        p.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % plays[3]['i'],timeout=15000)
        p.wait_for_timeout(1500)
        bound=self.release_bound(pos)
        for url,status in seen:
            name=url.rsplit('/',1)[1]
            self.assertNotIn(name,('end.json',),url)
            self.assertNotIn('/replays/',url)
            if name.startswith('s') and status==200:
                body=json.loads(urlopen(url).read())
                self.assertTrue(all(q['t0']<bound for q in body['plays']),(url,bound))
        # a future-result mutation beyond the release boundary never reaches the client
        marker=[q for q in plays if q['t0']>=bound]
        self.assertTrue(marker)
        for url,status in seen:
            if status==200:
                body=urlopen(url).read().decode()
                for q in marker:
                    self.assertNotIn('FRESH-UNRELEASED-PLAY-%d' % q['i'],body,url)
        # and inside the bucket the page masks what the clock has not reached
        for k in range(plays[3]['i']+1,10):
            self.assertNotIn('FRESH-UNRELEASED-PLAY-%d' % k,p.inner_text('.broadcast'))
        self.assertEqual(self.errors,[])

    def test_a_reload_offers_the_place_the_viewer_left_and_resumes_in_order(self):
        plays,_,length=B.timeline(self.game,960)
        a=plays[5]
        self.move(a['t0']+.5+B.DELAY_S,'running')
        p=self.page(spy=True)
        p.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % a['i'],timeout=15000)
        self.move(plays[9]['t0']+B.DELAY_S+1,'running')
        p.evaluate('window.dispatchEvent(new Event("pagehide"))')
        p.reload()
        p.wait_for_selector('.bc-offer:not([hidden])',timeout=15000)
        self.assertIn('before live',p.locator('.bc-offer').inner_text())
        self.assertTrue(p.evaluate('DFL_VIEWER.broadcast().state().held'),'until the viewer chooses, the view stays where it was left')
        p.get_by_role('button',name='Resume where I left off',exact=True).click()
        p.wait_for_function("document.querySelector('.broadcast').dataset.play !== undefined && document.querySelector('.broadcast').dataset.play !== ''",timeout=10000)
        shown=int(p.locator('.broadcast').get_attribute('data-play'))
        self.assertLessEqual(shown,a['i']+1)
        self.assertFalse(p.evaluate('DFL_VIEWER.broadcast().state().follow'))
        p.get_by_role('button',name='Jump to live',exact=True).click()
        self.assertTrue(p.evaluate('DFL_VIEWER.broadcast().state().follow'))
        self.assertEqual(self.errors,[])

    def test_an_explicit_pause_survives_a_reload_at_any_lag_and_shows_nothing_later(self):
        plays,_,length=B.timeline(self.game,960)
        a=plays[4]
        for lag in (0,5,14):
            with self.subTest(lag=lag):
                self.errors.clear()
                self.move(a['t0']+.5+B.DELAY_S,'running',lease=600)
                p=self.page(spy=True)
                p.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % a['i'],timeout=15000)
                p.get_by_role('button',name='Pause my view',exact=True).click()
                saved=json.loads(p.evaluate("localStorage.getItem(Object.keys(localStorage).find(function (k) { return k.indexOf('dfl.watch.v1') === 0; }))"))
                # saved at the moment of pausing, not on the next timer or on leaving
                self.assertTrue(saved['held'],saved)
                self.assertEqual(saved['v'],2)
                pos=saved['pos']
                # the shared broadcast moves on past more results while this view is paused
                self.move(a['t0']+.5+B.DELAY_S+lag,'running',lease=600)
                p.reload()
                p.wait_for_selector('.bc-offer:not([hidden])',timeout=15000)
                p.wait_for_timeout(1200)
                st=p.evaluate('DFL_VIEWER.broadcast().state()')
                self.assertTrue(st['held'],'still held after the reload')
                self.assertLessEqual(st['view'],pos+.15)
                self.assertFalse(st['follow'])
                shown=[x['ctx']['idx'] if x['ctx'] else x['play']['i'] for x in p.evaluate('window.__presented')]
                self.assertTrue(all(i<=a['i'] for i in shown),('nothing later than the paused play was ever drawn',shown))
                for k in range(a['i']+1,10):
                    self.assertNotIn('FRESH-UNRELEASED-PLAY-%d' % k,p.inner_text('.broadcast'))
                self.assertEqual(self.errors,[])
                p.close()

    def saved_entry(self,p):
        return json.loads(p.evaluate("localStorage.getItem(Object.keys(localStorage).find(function (k) { return k.indexOf('dfl.watch.v1') === 0; }))"))

    def test_a_saved_pause_never_rounds_forward_onto_a_reveal(self):
        plays,_,length=B.timeline(self.game,960)
        a=plays[3]
        reveal=a['t0']+a['dur']+B.DELAY_S            # the moment the result of this play is reached
        self.move(reveal-.0004,'paused')
        p=self.page(spy=True)
        p.wait_for_function("document.querySelector('.broadcast').dataset.play !== undefined && document.querySelector('.broadcast').dataset.play !== ''",timeout=15000)
        p.get_by_role('button',name='Pause my view',exact=True).click()
        view=p.evaluate('DFL_VIEWER.broadcast().state().view')
        saved=self.saved_entry(p)
        self.assertLessEqual(saved['pos'],view+1e-9,'the saved position is never later than the view')
        self.assertLess(view-saved['pos'],.0011)
        self.move(reveal+30,'running',lease=600)          # the clock moves well past it while the page reloads
        p.reload()
        p.wait_for_selector('.bc-offer:not([hidden])',timeout=15000)
        p.wait_for_timeout(1000)
        st=p.evaluate('DFL_VIEWER.broadcast().state()')
        self.assertLessEqual(st['view'],reveal)
        for k in range(a['i']+1,10):
            self.assertNotIn('FRESH-UNRELEASED-PLAY-%d' % k,p.inner_text('.broadcast'))
        self.assertEqual(self.errors,[])

    def test_the_pinned_time_survives_a_game_switch_and_a_game_specific_address(self):
        plays,_,length=B.timeline(self.game,960)
        a=plays[4]
        self.move(a['t0']+.5+B.DELAY_S,'running',lease=600)
        ga,gb=self.game['gid'],'S901/reg:w01:g02'
        p=self.browser.new_page(viewport={'width':1000,'height':900}); self.pages.append(p)
        p.on('pageerror',lambda e:self.errors.append(str(e)))
        p.goto(self.url+'#/watch/'+ga.replace('/','%2F'))
        p.wait_for_function('window.DFL_VIEWER && DFL_VIEWER.broadcast() && DFL_VIEWER.broadcast().state().position !== null')
        p.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % a['i'],timeout=15000)
        p.get_by_role('button',name='Pause my view',exact=True).click()
        p.locator('.bc-games button').nth(1).click()
        p.wait_for_function("DFL_VIEWER.broadcast().state().selected === %s" % json.dumps(gb),timeout=10000)
        saved=self.saved_entry(p)
        self.assertEqual(saved['gid'],gb); self.assertTrue(saved['held'])
        self.move(a['t0']+.5+B.DELAY_S+20,'running',lease=600)
        p.reload()                                        # the address still names game A
        p.wait_for_selector('.bc-offer:not([hidden])',timeout=15000)
        st=p.evaluate('DFL_VIEWER.broadcast().state()')
        self.assertTrue(st['held'],'the pinned time is kept although the address names another game')
        self.assertEqual(st['selected'],ga,'the address decides which game is shown')
        self.assertLessEqual(st['view'],saved['pos']+.01)
        p.goto(self.url+'#/watch/'+gb.replace('/','%2F')); p.reload()           # a direct link to the other game, same run
        p.wait_for_selector('.bc-offer:not([hidden])',timeout=15000)
        st=p.evaluate('DFL_VIEWER.broadcast().state()')
        self.assertTrue(st['held']); self.assertEqual(st['selected'],gb)
        for k in range(a['i']+1,10):
            self.assertNotIn('FRESH-UNRELEASED-PLAY-%d' % k,p.inner_text('.broadcast'))
        self.assertEqual(self.errors,[])

    def test_leaving_watch_now_while_behind_asks_first_and_stay_changes_nothing(self):
        plays,_,length=B.timeline(self.game,960)
        a=plays[4]
        self.move(a['t0']+.5+B.DELAY_S,'running',lease=600)
        p=self.page(spy=True)
        p.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % a['i'],timeout=15000)
        # at live nothing is asked
        p.evaluate("location.hash = '#/honors'")
        p.wait_for_function("location.hash === '#/honors'")
        p.go_back(); p.wait_for_function("location.hash === '#/watch'")
        p.wait_for_selector('.broadcast'); p.wait_for_function('DFL_VIEWER.broadcast().state().position !== null')
        p.get_by_role('button',name='Pause my view',exact=True).click()
        play0=p.locator('.broadcast').get_attribute('data-play')
        p.evaluate("location.hash = '#/honors'")
        p.wait_for_selector('.bc-leave:not([hidden])',timeout=5000)
        self.assertEqual(p.evaluate('location.hash'),'#/watch','the address was put back')
        self.assertTrue(p.locator('.broadcast').is_visible(),'the broadcast page stayed on screen')
        p.get_by_role('button',name='Stay here',exact=True).click()
        self.assertFalse(p.locator('.bc-leave:not([hidden])').count())
        self.assertTrue(p.evaluate('DFL_VIEWER.broadcast().state().held'))
        self.assertEqual(p.locator('.broadcast').get_attribute('data-play'),play0)
        # Back to leave is also caught
        p.evaluate("location.hash = '#/honors'")
        p.wait_for_selector('.bc-leave:not([hidden])',timeout=5000)
        p.get_by_role('button',name='Leave anyway',exact=True).click()
        p.wait_for_function("location.hash === '#/honors'",timeout=5000)
        self.assertEqual(self.saved_entry(p)['held'],True,'what was held is remembered for the way back')
        self.assertEqual(self.errors,[])

    def decoded(self, tr, off):
        import base64, struct
        n=tr['n']; a=struct.unpack('<%dh' % (44*n),base64.b64decode(tr['pos']))
        cols=[]
        for c in range(44):
            run=0; col=[]
            for i in range(n):
                run+=a[c*n+i]; col.append(run/100)
            cols.append(col)
        wid=160/3
        def world(x,y): return (x-50,wid/2-y) if off=='away' else (50-x,y-wid/2)
        return [[world(cols[2*k][i],cols[2*k+1][i]) for k in range(22)] for i in range(n)]

    def test_between_plays_players_walk_into_the_next_formation_and_the_renderer_sees_only_that(self):
        plays,_,length=B.timeline(self.game,960)
        a,b=plays[6],plays[7]
        end=self.decoded(a['trace'],a['off'])[-1]
        first=self.decoded(b['trace'],b['off'])[0]
        def at(el):
            self.move(a['t0']+el+B.DELAY_S+.001,'paused')
        self.move(a['t0']+a['trace']['t_end']*.5+B.DELAY_S,'paused')
        p=self.page(spy=True)
        p.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % a['i'],timeout=15000)
        self.three_d(p)
        p.wait_for_function("DFL_VIEWER.broadcast().inspect() && DFL_VIEWER.broadcast().inspect().players.length === 22",timeout=15000)
        p.wait_for_timeout(300)
        d=p.evaluate('DFL_VIEWER.broadcast().inspect()')
        self.assertIsNone(d['ctx']['next'],'while the play is still moving the renderer is handed nothing of the next one')
        # the result is on screen: the hold after the movement
        def sample(el):
            at(el); p.wait_for_function("DFL_VIEWER.broadcast().state().view > %f" % (a['t0']+el+B.DELAY_S-.02),timeout=10000); p.wait_for_timeout(500)
            return p.evaluate('DFL_VIEWER.broadcast().inspect()')
        te=a['trace']['t_end']
        d=sample(te+.5)
        self.assertEqual(d['ctx']['next'],{'i':b['i'],'n':1,'keys':['i','off','trace']},'one frame of formation, no movement, ball, text or result')
        self.assertEqual(d['ctx']['idx'],a['i'])
        d2=sample(te+1.18)
        got={q['id']:(q['x'],q['z']) for q in d2['players']}
        ids=a['trace']['ids']
        # the players that the next play uses end where its first frame has them
        nxt_ids=b['trace']['ids']
        close=0
        for k,pid in enumerate(nxt_ids):
            if pid in got:
                gx,gz=got[pid]; close+= abs(gx-first[k][0])<.5 and abs(gz-first[k][1])<.5
        self.assertGreaterEqual(close,20,'at the end of the hold the players already stand in the next formation (%d of 22)' % close)
        # mid-walk the players that move are between the two
        mid={q['id']:(q['x'],q['z']) for q in d['players']}
        moved=[k for k,pid in enumerate(ids) if abs(end[k][0]-first[k][0])>3 and pid in mid]
        if moved:
            between=sum(min(end[k][0],first[k][0])-.6<=mid[ids[k]][0]<=max(end[k][0],first[k][0])+.6 for k in moved)
            self.assertGreaterEqual(between,len(moved)-1)
        self.assertEqual(self.errors,[])

    def ruby_pixels(self, p):
        import io
        from PIL import Image
        img=Image.open(io.BytesIO(p.locator('.v3d canvas').screenshot())).convert('RGB')
        w,h=img.size; px=img.load()
        return sum(1 for x in range(w) for y in range(h) if (lambda r,g,b: abs(r-155)<30 and g<70 and b<80 and r>g+60)(*px[x,y]))

    def top_view_3d(self):
        plays,_,length=B.timeline(self.game,960)
        self.move(plays[5]['t0']+.5+B.DELAY_S,'paused')
        p=self.page(width=1200,spy=True)
        p.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % plays[5]['i'],timeout=15000)
        self.three_d(p)
        p.wait_for_function("DFL_VIEWER.broadcast().inspect() && DFL_VIEWER.broadcast().inspect().players.length === 22",timeout=15000)
        for _ in range(2):
            p.locator('.v3d button',has_text='Camera').click()
        p.wait_for_timeout(1500)
        return p

    def test_the_club_with_its_own_field_marks_has_them_in_3d_and_nobody_else_does(self):
        p=self.top_view_3d()
        self.assertGreater(self.ruby_pixels(p),60,'ruby lettering and corner hexagons are on the field')
        self.assertEqual(self.errors,[])

    def test_the_field_of_another_club_carries_no_such_marks(self):
        # same page, same camera, the home club is not the marked one: no ruby field marks at all
        p=self.top_view_3d()
        self.assertLess(self.ruby_pixels(p),30)
        self.assertEqual(self.errors,[])

    def test_the_field_of_another_club_carries_no_such_marks(self):
        p=self.top_view_3d()          # the same page and camera with an ordinary home club
        self.assertLess(self.ruby_pixels(p),10)
        self.assertEqual(self.errors,[])

    def test_a_slow_answer_for_a_game_the_viewer_has_left_never_reaches_the_screen(self):
        plays,_,length=B.timeline(self.game,960)
        a=plays[5]
        for use3d in (False,True):
            with self.subTest(renderer='3d' if use3d else '2d'):
                self.errors.clear(); self.delays.clear()
                self.move(a['t0']+.5+B.DELAY_S,'paused')
                p=self.page(spy=True)
                p.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % a['i'],timeout=15000)
                if use3d:
                    self.three_d(p)
                    p.wait_for_function("DFL_VIEWER.broadcast().inspect() && DFL_VIEWER.broadcast().inspect().players.length === 22",timeout=15000)
                self.delays['S901-reg-w01-g02']=2.0
                gb='S901/reg:w01:g02'; ga=self.game['gid']
                p.locator('.bc-games button').nth(1).click()          # choose B: its data is slow
                p.wait_for_function("DFL_VIEWER.broadcast().state().selected === %s" % json.dumps(gb),timeout=5000)
                p.locator('.bc-games button').nth(0).click()          # and straight back to A before B answers
                p.wait_for_function("DFL_VIEWER.broadcast().state().selected === %s" % json.dumps(ga),timeout=5000)
                p.wait_for_timeout(4500)                              # B's answers have arrived by now
                st=p.evaluate('DFL_VIEWER.broadcast().state()')
                self.assertEqual(st['selected'],ga)
                self.assertEqual(p.locator('.broadcast').get_attribute('data-gid'),ga)
                self.assertNotIn('FRESH-UNRELEASED-OTHER',p.inner_text('.broadcast'))
                if use3d:
                    d=p.evaluate('DFL_VIEWER.broadcast().inspect()')
                    self.assertNotIn('OTHER',d['banner']+d['facts'])
                self.assertEqual(st['renderer'],'3d' if use3d else '2d')
                self.assertEqual(self.errors,[])
                p.close()

    def test_a_remembered_3d_choice_without_graphics_shows_the_standard_view_quietly(self):
        plays,_,length=B.timeline(self.game,960)
        a=plays[5]
        self.move(a['t0']+.5+B.DELAY_S,'paused')
        p=self.browser.new_page(viewport={'width':1000,'height':900}); self.pages.append(p)
        p.on('pageerror',lambda e:self.errors.append(str(e)))
        p.add_init_script("""
          localStorage.setItem('dfl.watch.3d:/broadcast/', '1');
          var g = HTMLCanvasElement.prototype.getContext;
          HTMLCanvasElement.prototype.getContext = function (k) { return /webgl/.test(k) ? null : g.apply(this, arguments); };
        """)
        p.goto(self.url+'#/watch')
        p.wait_for_function("window.DFL_VIEWER && DFL_VIEWER.broadcast() && DFL_VIEWER.broadcast().state().position !== null")
        p.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % a['i'],timeout=15000)
        st=p.evaluate('DFL_VIEWER.broadcast().state()')
        self.assertEqual(st['renderer'],'2d')
        self.assertTrue(p.get_by_role('button',name='3D view (beta)',exact=True).is_hidden(),'no 3D button where there are no graphics')
        self.assertEqual(self.errors,[])

    def test_a_held_first_frame_in_3d_does_not_move_after_a_reload_or_a_switch(self):
        plays,_,length=B.timeline(self.game,960)
        traced=plays[1]
        self.move(traced['t0']+.6+B.DELAY_S,'running',lease=600)
        p=self.page(spy=True)
        p.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % traced['i'],timeout=15000)
        self.three_d(p)
        p.wait_for_function("DFL_VIEWER.broadcast().inspect() && DFL_VIEWER.broadcast().inspect().players.length === 22",timeout=15000)
        p.get_by_role('button',name='Pause my view',exact=True).click()
        def frame():
            d=p.evaluate('DFL_VIEWER.broadcast().inspect()')
            return (tuple((q['id'],round(q['x'],3),round(q['z'],3)) for q in d['players']),d['ball'] and (round(d['ball']['x'],3),round(d['ball']['z'],3)))
        p.wait_for_timeout(300); f0=frame()
        for _ in range(3):
            p.wait_for_timeout(250); self.assertEqual(frame(),f0,'a held view does not move')
        self.move(traced['t0']+30+B.DELAY_S,'running',lease=600)
        p.reload()
        p.wait_for_selector('.bc-offer:not([hidden])',timeout=15000)
        p.wait_for_function("DFL_VIEWER.broadcast().state().renderer === '3d' && DFL_VIEWER.broadcast().inspect() && DFL_VIEWER.broadcast().inspect().players.length === 22",timeout=20000)
        first=frame()
        for _ in range(4):
            p.wait_for_timeout(250); self.assertEqual(frame(),first,'the first held frame after a reload stays put')
        self.assertEqual(self.errors,[])

    def test_a_held_view_in_one_window_is_not_moved_or_told_about_the_next_window(self):
        plays,_,length=B.timeline(self.game,960)
        a=plays[4]
        for use3d in (False,True):
            with self.subTest(renderer='3d' if use3d else '2d'):
                self.errors.clear(); self.requests.clear()
                self.move(a['t0']+.5+B.DELAY_S,'running',lease=600)
                p=self.page(spy=True)
                p.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % a['i'],timeout=15000)
                if use3d:
                    self.three_d(p)
                    p.wait_for_function("DFL_VIEWER.broadcast().inspect() && DFL_VIEWER.broadcast().inspect().players.length === 22",timeout=15000)
                p.get_by_role('button',name='Pause my view',exact=True).click()
                held=p.evaluate('DFL_VIEWER.broadcast().state().view')
                # the broadcast moves into the second window and its first play
                self.move(1500+B.DELAY_S+3,'running',lease=600)
                p.wait_for_timeout(2500)
                st=p.evaluate('DFL_VIEWER.broadcast().state()')
                self.assertTrue(st['held']); self.assertLessEqual(st['view'],held+.05)
                self.assertEqual(st['selected'],self.game['gid'],'the held view stays on its own game')
                self.assertEqual(p.locator('.broadcast').get_attribute('data-play'),str(a['i']))
                self.assertNotIn('FRESH-UNRELEASED-LATER',p.inner_text('.broadcast'))
                self.assertFalse([u for u in self.requests if 'w02' in u or 'w02' in u.replace('%2F','/')],'nothing of the later window was fetched for a held view')
                self.assertEqual(st['renderer'],'3d' if use3d else '2d')
                # jumping to live follows the broadcast into the second window with the same renderer
                p.get_by_role('button',name='Jump to live',exact=True).click()
                p.wait_for_function("DFL_VIEWER.broadcast().state().follow",timeout=5000)
                p.wait_for_function("document.querySelectorAll('.bc-games')[0].textContent.indexOf('OCO at GBP') !== -1 && document.querySelector('.broadcast').dataset.position > 1500",timeout=15000)
                p.locator('.bc-games button').nth(2).click()          # the second window's game is on the air list; choosing it keeps the renderer
                p.wait_for_function("document.querySelector('.broadcast').dataset.gid === 'S901/reg:w02:g01'",timeout=15000)
                self.assertEqual(p.evaluate('DFL_VIEWER.broadcast().state().renderer'),'3d' if use3d else '2d')
                self.assertEqual(self.errors,[])
                p.close(); self.requests.clear()

    def test_a_view_running_behind_live_stays_behind_after_a_reload(self):
        plays,_,length=B.timeline(self.game,960)
        a=plays[2]
        self.move(a['t0']+.5+B.DELAY_S,'running',lease=600)
        p=self.page(spy=True)
        p.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % a['i'],timeout=15000)
        p.evaluate('window.__skip(6000)')           # the page slept for 6 s: it is now running behind the shared position
        p.wait_for_function("!DFL_VIEWER.broadcast().state().follow",timeout=10000)
        p.wait_for_timeout(300)
        saved=json.loads(p.evaluate("localStorage.getItem(Object.keys(localStorage).find(function (k) { return k.indexOf('dfl.watch.v1') === 0; }))"))
        self.move(a['t0']+.5+B.DELAY_S+6,'running',lease=600)          # the shared broadcast really did move on by those 6 s
        p.reload()
        p.wait_for_selector('.bc-offer:not([hidden])',timeout=15000)
        p.wait_for_timeout(800)
        st=p.evaluate('DFL_VIEWER.broadcast().state()')
        self.assertFalse(st['follow'],'it does not silently jump to live')
        self.assertFalse(st['held'])
        self.assertLessEqual(st['view'],saved['pos']+3)
        self.assertEqual(self.errors,[])

    def test_a_saved_position_ahead_of_a_restored_broadcast_stays_paused_with_a_notice_and_shows_nothing_later(self):
        plays,_,length=B.timeline(self.game,960)
        late, early = plays[8], plays[2]
        self.move(late['t0']+.5+B.DELAY_S,'paused')
        p=self.page(spy=True)
        p.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % late['i'],timeout=15000)
        p.wait_for_function("Object.keys(localStorage).some(function (k) { return k.indexOf('dfl.watch.v1') === 0; })",timeout=10000)
        saved=json.loads(p.evaluate("localStorage.getItem(Object.keys(localStorage).find(function (k) { return k.indexOf('dfl.watch.v1') === 0; }))"))
        self.assertGreater(saved['pos'],early['t0']+B.DELAY_S+5,'the saved view really is far beyond the restored point')
        self.move(early['t0']+.5+B.DELAY_S,'paused')          # the SAME run restored from an earlier backup: its clock stands earlier than the saved view
        p.evaluate('window.__presented.length = 0; window.__seq.length = 0')
        p.reload()
        p.wait_for_selector('.bc-offer:not([hidden])',timeout=15000)
        p.wait_for_timeout(1500)
        text=p.locator('.bc-offer').inner_text()
        self.assertIn('restored from a backup',text)
        st=p.evaluate('DFL_VIEWER.broadcast().state()')
        self.assertTrue(st['held'],'paused')
        self.assertFalse(st['follow'],'it did not jump to live')
        self.assertLessEqual(st['view'],early['t0']+.5+B.DELAY_S+.6,'nothing beyond the restored point')
        shown=p.evaluate('window.__presented.map(function (x) { return x.play.i; })')
        self.assertTrue(all(int(i)<=int(early['i']) for i in shown),('no later play was shown',shown))
        self.assertEqual(p.evaluate("document.querySelector('.broadcast').dataset.play"),str(early['i']))
        v0=st['view']; p.wait_for_timeout(1200)
        self.assertEqual(p.evaluate('DFL_VIEWER.broadcast().state().view'),v0,'it stays paused until the person chooses')
        p.locator('.bc-offer').get_by_role('button',name='Jump to live',exact=True).click()
        self.assertTrue(p.evaluate('DFL_VIEWER.broadcast().state().follow'))
        self.assertEqual(self.errors,[])

    def test_a_small_backward_offset_across_a_scoring_boundary_clamps_the_held_view_and_larger_ones_get_the_notice(self):
        """The viewer treats a saved position up to 3 s ahead of the first clock sample as the SAME moment (the first sample of the shared clock is taken a poll after the page starts, and the
        saved position was written up to a save interval before the page closed), and clamps the view to the clock. A play's result and score are masked while it is in progress, so a clamped view
        shows the previous score, never the next one. Beyond 3 s the page says the broadcast was restored from a backup and stays paused."""
        plays,_,length=B.timeline(self.game,960)
        k=4                                                       # every play of this fixture changes the score: play k scores, k-1 is the boundary
        for offset,notice in ((1.0,False),(2.0,False),(2.7,False),(3.6,True)):
            at=plays[k]['t0']+B.DELAY_S+.4                          # the view is held just after the scoring play began
            self.move(at,'paused')
            p=self.page(spy=True)
            p.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % plays[k]['i'],timeout=15000)
            p.get_by_role('button',name='Pause my view',exact=True).click()                 # a HELD view
            p.wait_for_function("Object.keys(localStorage).some(function (k) { return k.indexOf('dfl.watch.v1') === 0; })",timeout=10000)
            p.wait_for_timeout(300)
            self.move(at-offset,'paused')                          # the same run, restored this many seconds earlier
            p.evaluate('window.__presented.length = 0')
            p.reload()
            expect=[q for q in plays if q['t0']<=at-offset-B.DELAY_S+.05][-1]              # the play the restored clock is in
            self.assertLess(expect['i'],plays[k]['i'])
            p.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % expect['i'],timeout=15000)
            p.wait_for_timeout(900)
            st=p.evaluate('DFL_VIEWER.broadcast().state()')
            self.assertTrue(st['held'] and not st['follow'],(offset,st))
            self.assertLessEqual(st['view'],at-offset+.3,(offset,'never beyond the restored clock'))
            shown=p.evaluate('window.__presented.map(function (x) { return [x.play.i, x.play.score, x.prev, x.play.text, x.play.trace ? 1 : 0]; })')
            self.assertTrue(all(int(i)<=int(expect['i']) for i,_,_,_,_ in shown),(offset,'the scoring play was not shown',shown))
            for i,score,prev,text,tr in shown:
                if tr and text=='Play in progress.':
                    self.assertEqual(score,prev,(offset,'an unfinished play carries the previous score, not its own'))
            body=p.inner_text('.broadcast')
            for later in range(int(expect['i'])+1,10):
                self.assertNotIn('FRESH-UNRELEASED-PLAY-%d' % later,body,(offset,later))
            self.assertEqual(bool(p.locator('.bc-offer:not([hidden])').count()) and 'restored from a backup' in p.locator('.bc-offer').inner_text(),notice,(offset,notice))
            self.move(at-offset,'running',lease=600)             # the restored broadcast is resumed: a HELD view must stay where it was held, not follow the clock up to the old saved position
            p.wait_for_timeout(3800)
            st=p.evaluate('DFL_VIEWER.broadcast().state()')
            self.assertTrue(st['held'],(offset,st))
            self.assertLessEqual(st['view'],at-offset+.3,(offset,'still held at the restored point after the broadcast resumed',st))
            p.close(); self.requests.clear()
        self.assertEqual(self.errors,[])

    def test_a_saved_position_from_another_run_or_schedule_is_ignored(self):
        plays,_,length=B.timeline(self.game,960)
        a=plays[4]
        self.move(a['t0']+.5+B.DELAY_S,'paused')
        p=self.page(spy=True)
        p.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % a['i'],timeout=15000)
        key=p.evaluate("Object.keys(localStorage).find(function (k) { return k.indexOf('dfl.watch.v1') === 0; })")
        # the same game ids in a fresh run: a different run identity
        p.evaluate("(function (k) { var v = JSON.parse(localStorage.getItem(k) || '{}'); v.v = 2; v.held = true; v.run = 'another-league:1|2000|1|x'; v.pos = 1; localStorage.setItem(k, JSON.stringify(v)); window.__noSave = true; })(%s)" % json.dumps(key))
        # reload without letting the page overwrite the planted entry
        p.evaluate("Object.defineProperty(Storage.prototype, 'setItem', {value: function () {}, configurable: true})")
        p.reload()
        p.wait_for_function('DFL_VIEWER.broadcast().state().position !== null')
        p.wait_for_timeout(1500)
        self.assertFalse(p.locator('.bc-offer:not([hidden])').count())
        self.assertTrue(p.evaluate('DFL_VIEWER.broadcast().state().follow'))
        self.assertEqual(self.errors,[])

    def test_a_long_gap_in_the_page_is_not_skipped_over(self):
        plays,_,length=B.timeline(self.game,960)
        a=plays[1]
        self.move(a['t0']+1+B.DELAY_S,'running',lease=600)
        p=self.page(spy=True)
        p.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % a['i'],timeout=15000)
        before=p.evaluate('DFL_VIEWER.broadcast().state().view')
        p.evaluate('window.__skip(25000)')          # the tab slept for 25 s: the shared position moved on by 25 s
        p.wait_for_timeout(700)
        st=p.evaluate('DFL_VIEWER.broadcast().state()')
        self.assertLess(st['view'],before+3,'the view waited where it was instead of jumping 25 s ahead')
        self.assertFalse(st['follow'])
        self.assertTrue(p.locator('.broadcast > .notice:not([role=status])').first.is_visible())
        self.assertIn('behind live',p.locator('.bc-controls').inner_text())
        p.wait_for_function("DFL_VIEWER.broadcast().state().view > %f" % (before+1.5),timeout=10000)
        p.wait_for_timeout(200)
        nums=[int(x.rsplit(':',1)[1]) for x in p.evaluate('window.__seq')]
        self.assertEqual(nums,list(range(nums[0],nums[-1]+1)),('ordered, nothing skipped',nums))
        p.get_by_role('button',name='Jump to live',exact=True).click()
        self.assertIn('At live',p.locator('.bc-controls').inner_text())
        self.assertEqual(self.errors,[])

    def test_connection_loss_stalls_the_view_and_recovers_in_order(self):
        plays,_,length=B.timeline(self.game,960)
        self.move(plays[0]['t0']+.5+B.DELAY_S,'running',lease=600)
        p=self.page(spy=True)
        p.wait_for_function("document.querySelector('.broadcast').dataset.play === '0'",timeout=15000)
        blocked={'on':True}
        def route(r):
            if blocked['on'] and '/live/' in r.request.url and '/s0' in r.request.url:
                r.abort()
            else:
                r.continue_()
        p.route('**/broadcast/live/**',route)
        # the broadcast carries on 40 s while the segments cannot be read
        self.move(plays[8]['t0']+1+B.DELAY_S,'running',lease=600)
        p.wait_for_timeout(3500)
        stalled=p.evaluate('DFL_VIEWER.broadcast().state()')
        self.assertLess(int(stalled['play']),5,'the view waits for the data instead of jumping over it')
        blocked['on']=False
        p.wait_for_function("Number(document.querySelector('.broadcast').dataset.play) >= 6",timeout=40000)
        p.wait_for_timeout(200)
        nums=[int(x.rsplit(':',1)[1]) for x in p.evaluate('window.__seq')]
        self.assertEqual(nums,list(range(nums[0],nums[-1]+1)),('ordered, nothing skipped',nums))
        self.assertEqual([e for e in self.errors if 'Failed to fetch' not in e],[])

    # ---- the opt-in 3D view: same handle, same moment, same masking, and a standard view to fall back to ------------------------------------------------------------

    def three_d(self, p):
        p.get_by_role('button',name='3D view (beta)',exact=True).click()
        p.wait_for_function("DFL_VIEWER.broadcast().state().renderer === '3d'",timeout=20000)
        p.wait_for_selector('.v3d canvas',timeout=10000)

    def test_the_3d_view_is_opt_in_and_draws_the_moment_the_page_hands_it(self):
        plays,_,length=B.timeline(self.game,960)
        traced=plays[1]
        self.move(traced['t0']+B.DELAY_S+.01,'paused')
        p=self.page(spy=True)
        p.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % traced['i'],timeout=15000)
        self.assertEqual(p.evaluate('DFL_VIEWER.broadcast().state().renderer'),'2d','the standard view is the default')
        self.assertFalse(p.locator('.v3d').count())
        self.three_d(p)
        p.wait_for_function("DFL_VIEWER.broadcast().inspect() && DFL_VIEWER.broadcast().inspect().players.length === 22",timeout=15000)
        seen=p.evaluate('DFL_VIEWER.broadcast().inspect()')
        # in progress: the result and the new score are not on screen, the previous score is
        prev=plays[traced['i']-1]['score']
        self.assertEqual(seen['score'].count(str(prev['away'])+str(prev['home'])) + seen['score'].count(str(prev['home'])),seen['score'].count(str(prev['home'])) + seen['score'].count(str(prev['away'])+str(prev['home'])))
        self.assertNotIn('FRESH-UNRELEASED',seen['banner'])
        self.assertNotIn('FRESH-UNRELEASED',p.inner_text('.broadcast'))
        # fixed orientation, checked against the file itself: at the first frame every player stands at the world position the published coordinates give
        import base64, struct
        tr=traced['trace']; n=tr['n']; raw=struct.unpack('<%dh' % (44*n),base64.b64decode(tr['pos']))
        first=[raw[c*n]/100 for c in range(44)]                      # column c, first (absolute) value
        off=traced['off']
        want=sorted(round((x-50) if off=='away' else (50-x),1) for x in first[0::2])
        got=sorted(round(q['x'],1) for q in seen['players'])
        self.assertEqual(seen['off'],off)
        self.assertEqual(len(got),len(want))
        self.assertTrue(all(abs(a-b)<.4 for a,b in zip(got,want)),('away attacks east, home west',got,want))
        # a paused view holds still: nothing moves between frames, and resuming moves it
        before=p.evaluate('DFL_VIEWER.broadcast().inspect().players.map(q=>[q.x,q.z])')
        p.wait_for_timeout(500)
        self.assertEqual(before,p.evaluate('DFL_VIEWER.broadcast().inspect().players.map(q=>[q.x,q.z])'))
        self.assertEqual(self.errors,[])

    def test_the_3d_view_shows_nothing_the_clock_has_not_reached(self):
        plays,_,length=B.timeline(self.game,960)
        self.move(plays[1]['t0']+.5+B.DELAY_S,'running')
        p=self.page(spy=True)
        p.wait_for_function("document.querySelector('.broadcast').dataset.play === '1'",timeout=15000)
        self.three_d(p)
        texts=[]
        for _ in range(40):
            if int(p.locator('.broadcast').get_attribute('data-play') or 0)>=4:
                break
            texts.append(p.evaluate('(() => { const i = DFL_VIEWER.broadcast().inspect(); return i ? [i.score, i.banner, i.facts, i.ticker.join("|")].join("#") : ""; })()')+'#'+p.inner_text('.broadcast'))
            p.wait_for_timeout(250)
        shown=int(p.locator('.broadcast').get_attribute('data-play'))
        blob='\n'.join(texts)
        for k in range(shown+1,10):
            self.assertNotIn('FRESH-UNRELEASED-PLAY-%d' % k,blob,('a play the clock had not reached was on screen',k))
        # the two renderers ask the server for exactly the same things
        live=sorted(set(r.rsplit('/broadcast/',1)[1] for r in self.requests if '/broadcast/live/' in r))
        self.assertFalse([r for r in live if r.endswith('end.json') or '/replays/' in r])
        self.assertEqual(self.errors,[])

    def test_the_3d_view_falls_back_to_the_standard_view(self):
        self.move(12,'paused')
        p=self.page()
        p.route('**/assets/v3d/live3d.js',lambda r:r.abort())
        p.get_by_role('button',name='3D view (beta)',exact=True).click()
        p.wait_for_function("document.querySelector('.broadcast').textContent.includes('3D view could not start')",timeout=15000)
        self.assertEqual(p.evaluate('DFL_VIEWER.broadcast().state().renderer'),'2d')
        p.wait_for_selector('.bc-stage .pb-live .pb-canvas',timeout=10000)
        self.assertFalse(p.locator('.v3d').count())
        # a browser without WebGL is never offered the 3D view
        q=self.browser.new_page(); self.pages.append(q)
        q.add_init_script("const g = HTMLCanvasElement.prototype.getContext; HTMLCanvasElement.prototype.getContext = function (t) { return /webgl/.test(t) ? null : g.apply(this, arguments); };")
        q.goto(self.url+'#/watch'); q.wait_for_selector('.broadcast'); q.wait_for_function('DFL_VIEWER.broadcast().state().position !== null')
        q.wait_for_selector('.bc-stage .pb-live .pb-canvas',timeout=10000)
        self.assertFalse(q.get_by_role('button',name='3D view (beta)',exact=True).is_visible())
        self.assertEqual(self.errors,[])

    def test_both_renderers_show_the_same_play_and_score_at_the_same_positions(self):
        plays,_,length=B.timeline(self.game,960)
        traced=plays[1]
        spots=[('during',traced['t0']+min(.6,traced['dur']/2)+B.DELAY_S),('after',traced['t0']+traced['dur']+.3+B.DELAY_S)]
        for name,pos in spots:
            with self.subTest(spot=name):
                self.errors.clear()
                self.move(pos,'paused')
                p=self.page(spy=True)
                p.wait_for_function("document.querySelector('.broadcast').dataset.play !== undefined && document.querySelector('.broadcast').dataset.play !== ''",timeout=15000)
                p.wait_for_timeout(600)
                std_play=p.locator('.broadcast').get_attribute('data-play')
                std_text=p.inner_text('.broadcast')
                self.three_d(p)
                p.wait_for_function("DFL_VIEWER.broadcast().inspect() && DFL_VIEWER.broadcast().inspect().players.length === 22",timeout=15000)
                p.wait_for_timeout(300)
                d3=p.evaluate('DFL_VIEWER.broadcast().inspect()')
                st3=p.evaluate('DFL_VIEWER.broadcast().state()')
                self.assertEqual(p.locator('.broadcast').get_attribute('data-play'),std_play,'the same play is on air in both renderers')
                self.assertEqual(str(st3['play']),std_play)
                i=int(std_play)
                shown=plays[i]['score'] if name=='after' else plays[i-1]['score']
                nums=[int(x) for x in __import__('re').findall(r'\d+',d3['score'])]
                self.assertIn(shown['away'],nums); self.assertIn(shown['home'],nums)
                hidden=plays[i]['score']
                if name=='during' and hidden!=shown:
                    self.assertFalse(nums[-2:]==[hidden['away'],hidden['home']] and hidden!=shown,('the new score is not shown before the play ends',d3['score']))
                # neither renderer carries text from a play the clock has not reached
                for k in range(i+1,10):
                    self.assertNotIn('FRESH-UNRELEASED-PLAY-%d' % k,std_text)
                    self.assertNotIn('FRESH-UNRELEASED-PLAY-%d' % k,p.inner_text('.broadcast'))
                    self.assertNotIn('FRESH-UNRELEASED-PLAY-%d' % k,d3['banner']+d3['facts'])
                self.assertEqual(self.errors,[])
                p.close()

    def test_switching_renderers_and_games_does_not_leak_graphics_memory(self):
        self.move(12,'paused')
        warnings=[]
        p=self.page()
        p.on('console',lambda m:warnings.append(m.text) if m.type in ('warning','error') else None)
        self.three_d(p)
        p.wait_for_function("DFL_VIEWER.broadcast().inspect() && DFL_VIEWER.broadcast().inspect().memory.geometries > 0",timeout=15000)
        base=p.evaluate('DFL_VIEWER.broadcast().inspect().memory')
        for k in range(12):
            gid='S901/reg:w01:g0%d' % (2 if k%2==0 else 1)
            p.locator('.bc-game[data-gid="%s"]' % gid).click()
            p.wait_for_function("document.querySelector('.broadcast').dataset.gid === %s" % json.dumps(gid),timeout=10000)
            p.wait_for_function("DFL_VIEWER.broadcast().state().renderer === '3d' && DFL_VIEWER.broadcast().inspect() && DFL_VIEWER.broadcast().inspect().players.length === 22",timeout=10000)
        for k in range(4):
            p.get_by_role('button',name='Standard view',exact=True).click()
            p.wait_for_selector('.bc-stage .pb-live .pb-canvas',timeout=10000)
            p.get_by_role('button',name='3D view (beta)',exact=True).click()
            p.wait_for_function("DFL_VIEWER.broadcast().inspect() && DFL_VIEWER.broadcast().inspect().players.length === 22",timeout=10000)
        after=p.evaluate('DFL_VIEWER.broadcast().inspect().memory')
        self.assertEqual(base,after,'every renderer releases what it created')
        self.assertFalse([w for w in warnings if 'Too many active' in w or 'lost' in w.lower()],warnings)
        self.assertEqual(self.errors,[])

    def test_late_join_refresh_and_clock_skew_share_the_same_play(self):
        plays,_,_=B.timeline(self.game,960)
        traced=next(p for p in plays if p['trace'] and p['trace']['t_end']>=3)
        pos=traced['t0']+1+B.DELAY_S
        self.move(pos)
        a=self.page(skew=1000)
        b=self.page(width=390,skew=9999999999999)
        for p in (a,b):
            p.wait_for_selector('.pb-live .pb-canvas')
            p.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % traced['i'])
            self.assertEqual(p.locator('.bc-stage .pb-text').inner_text(),'Play in progress.')
            self.assertFalse(p.locator('.bc-stage .pb-text').inner_text().startswith('FRESH-UNRELEASED'))
            self.assertLessEqual(p.evaluate('document.documentElement.scrollWidth'),p.evaluate('innerWidth'))
        self.assertEqual(a.locator('.broadcast').get_attribute('data-play'),b.locator('.broadcast').get_attribute('data-play'))
        b.reload()
        b.wait_for_selector('.pb-live .pb-canvas')
        b.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % traced['i'])
        self.assertEqual(self.errors,[])

    def test_live_canvas_moves_then_freezes_on_pause_and_seek_cannot_fast_forward(self):
        plays,_,_=B.timeline(self.game,960)
        traced=next(p for p in plays if p['trace'] and p['trace']['t_end']>=3)
        pos=traced['t0']+.2+B.DELAY_S
        self.move(pos,'running')
        p=self.page()
        p.wait_for_selector('.pb-live .pb-canvas')
        p.wait_for_function("document.querySelector('.broadcast').dataset.play === '%s'" % traced['i'])
        snap=lambda:p.locator('.pb-canvas').evaluate('c=>c.toDataURL()')
        first=snap()
        p.wait_for_timeout(350)
        self.assertNotEqual(first,snap())
        self.move(pos+.7,'paused')
        p.wait_for_function('DFL_VIEWER.broadcast().state().paused')
        p.wait_for_timeout(150)
        frozen=snap()
        p.wait_for_timeout(300)
        self.assertEqual(frozen,snap())
        slider=p.locator('input[aria-label="Broadcast position within this game"]')
        bound=float(slider.get_attribute('max'))
        slider.evaluate("e=>{e.value='999999';e.dispatchEvent(new Event('input'));}")
        self.assertLessEqual(float(slider.input_value()),bound)
        slider.evaluate("e=>{e.value='0';e.dispatchEvent(new Event('input'));}")
        self.assertIn('behind live',p.locator('.bc-controls').inner_text())
        p.get_by_role('button',name='Jump to live',exact=True).click()
        self.assertIn('At live',p.locator('.bc-controls').inner_text())
        self.assertEqual(self.errors,[])

    def test_a_final_game_is_kept_on_screen_and_the_games_on_the_air_there_are_only_offered(self):
        self.move(10)
        p=self.page(width=1000)
        p.wait_for_selector('.pb-live .pb-canvas')
        _,_,short=B.timeline(self.game,960)
        self.move(short+B.DELAY_S+2)
        p.wait_for_selector('.bc-stage .pb:not(.pb-live)',timeout=20000)
        p.wait_for_selector('.bc-choice:not([hidden])')
        gid=p.evaluate("DFL_VIEWER.broadcast().state().selected")
        self.assertEqual(gid,'S901/reg:w01:g01')
        text=p.locator('.bc-choice').inner_text()
        self.assertIn('staying on it',text)
        other=p.locator('.bc-choice .bc-game')
        self.assertEqual(other.count(),1)
        self.assertEqual(other.first.get_attribute('data-gid'),'S901/reg:w01:g02')
        self.assertNotRegex(other.first.inner_text(),r'\d\s*[–-]\s*\d')          # a team-name button: no score for a game this view has not finished
        # nothing moves the view by itself: wait through several ticks (the clock keeps going on)
        p.wait_for_timeout(3500)
        self.assertEqual(p.evaluate("DFL_VIEWER.broadcast().state().selected"),gid)
        self.assertTrue(p.locator('.bc-choice').is_visible())
        # choosing is the viewer's own act, and the offer goes away with the final
        other.first.click()
        p.wait_for_function("DFL_VIEWER.broadcast().state().selected === 'S901/reg:w01:g02'")
        p.wait_for_selector('.bc-choice',state='hidden')
        # a reload at the final of a game stays on it too
        p.locator('.bc-game[data-gid="S901/reg:w01:g01"]').first.click()
        p.wait_for_selector('.bc-choice:not([hidden])')
        self.assertEqual(self.errors,[])

    def test_a_view_behind_live_shows_no_final_and_no_choices_until_its_own_view_reaches_the_end(self):
        _,_,short=B.timeline(self.game,960)
        self.move(short+B.DELAY_S-9,'running',lease=600)               # the shared broadcast is 9 s before the end of the first game
        p=self.page(width=1000,spy=True)
        p.wait_for_selector('.pb-live .pb-canvas')
        p.evaluate('window.__skip(6000)')                              # the page slept for 6 s: the view now runs behind the shared position
        p.wait_for_function("!DFL_VIEWER.broadcast().state().follow",timeout=10000)
        self.move(short+B.DELAY_S+2,'running',lease=600)               # the shared broadcast is past the final, the view still several seconds short of it
        p.wait_for_timeout(600)
        st=p.evaluate('DFL_VIEWER.broadcast().state()')
        self.assertLess(st['view'],short-1.5,'the view has not reached the end of its own game')
        self.assertFalse(p.locator('.bc-choice').is_visible(),'no offer of other games before this view has seen its final')
        self.assertEqual(p.locator('.bc-stage .pb:not(.pb-live)').count(),0,'no final shown early')
        self.assertEqual(st['selected'],'S901/reg:w01:g01')
        # when the view itself reaches the end, the final and the offer appear, and nothing moves the view away
        p.wait_for_selector('.bc-stage .pb:not(.pb-live)',timeout=20000)
        p.wait_for_selector('.bc-choice:not([hidden])',timeout=5000)
        self.assertEqual(p.evaluate("DFL_VIEWER.broadcast().state().selected"),'S901/reg:w01:g01')
        self.assertEqual(self.errors,[])

    def test_a_following_view_shows_the_final_on_the_far_side_of_the_boundary_and_not_before_it(self):
        _,_,short=B.timeline(self.game,960)
        self.move(short-1.5)                                           # the shared broadcast stands 1.5 s before the end of the first game: nothing moves while the checks are made
        p=self.page(width=1000,spy=True)
        p.wait_for_selector('.pb-live .pb-canvas')
        st=p.evaluate('DFL_VIEWER.broadcast().state()')
        self.assertTrue(st['follow'])
        self.assertLess(st['view'],short,'the view is still before the end of its game')
        self.assertFalse(p.locator('.bc-choice').is_visible(),'no offer before the final')
        self.assertEqual(p.locator('.bc-stage .pb:not(.pb-live)').count(),0,'no final before the end')
        self.move(short+B.DELAY_S+1.5,'running',lease=600)             # 1.5 s past the end of the game
        p.wait_for_selector('.bc-stage .pb:not(.pb-live)',timeout=20000)
        st=p.evaluate('DFL_VIEWER.broadcast().state()')
        self.assertGreaterEqual(st['view'],short-.2,'the final is shown only when the view has reached the end')
        p.wait_for_selector('.bc-choice:not([hidden])',timeout=5000)
        self.assertEqual(self.errors,[])

    def test_switching_simultaneous_games_and_final_replay(self):
        self.move(10)
        p=self.page(width=390)
        p.wait_for_selector('.pb-live .pb-canvas')
        p.locator('.bc-game[data-gid="S901/reg:w01:g02"]').click()
        p.wait_for_function("DFL_VIEWER.broadcast().state().selected === 'S901/reg:w01:g02'")
        p.wait_for_function("document.querySelector('.broadcast').dataset.gid === 'S901/reg:w01:g02'")
        _,_,length=B.timeline(self.game,960)
        self.move(length+B.DELAY_S+2)
        p.wait_for_selector('.bc-stage .pb:not(.pb-live)',timeout=20000)
        self.assertIn('final',p.locator('.pb-head').inner_text().lower())
        self.assertEqual(self.errors,[])

    def test_expired_lease_freezes_the_viewer_without_a_local_clock_fallback(self):
        self.move(12,'running',lease=.5)
        p=self.page()
        p.wait_for_function('DFL_VIEWER.broadcast().state().paused')
        before=p.evaluate('DFL_VIEWER.broadcast().state().position')
        p.wait_for_timeout(300)
        self.assertEqual(before,p.evaluate('DFL_VIEWER.broadcast().state().position'))
        self.assertIn('paused',p.locator('.broadcast > .notice').first.inner_text().lower())
        self.assertEqual(self.errors,[])

    def test_missing_server_time_fails_closed(self):
        p=self.browser.new_page()
        self.pages.append(p)
        clock=B.get(os.path.join(self.public,'broadcast','clock.json'))
        p.route('**/broadcast/clock.json',lambda route:route.fulfill(status=200,content_type='application/json',body=json.dumps(clock)))
        p.goto(self.url+'#/watch')
        p.wait_for_function("document.querySelector('.broadcast > .notice').textContent.includes('incompatible')")
        self.assertIsNone(p.evaluate('DFL_VIEWER.broadcast().state().position'))
        self.assertFalse(p.locator('.pb-canvas').count())

    def test_unannounced_participants_still_show_the_upcoming_window(self):
        schedule=B.get(os.path.join(self.public,'broadcast','schedule.json'))
        schedule['windows'].append({'label':'Conference championships','start_s':3600,'slot_s':960,'games':[]})
        B.put(os.path.join(self.public,'broadcast','schedule.json'),schedule)
        p=self.page(width=390)
        p.wait_for_function("document.querySelector('.broadcast').textContent.includes('Participants to be announced.')")
        self.assertIn('Conference championships',p.locator('.broadcast').text_content())
        self.assertIn('Kickoff in',p.locator('.broadcast').text_content())
        self.assertEqual(self.errors,[])

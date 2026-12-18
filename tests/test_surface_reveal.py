"""Statistics and transactions in the live broadcast (src/dflsite/season.py): a release made through event N is shown only after the event's own reveal AND after every game of
events 1..N is over; releases appear in order with their true through-event number; the pointer follows the release; nothing of a later event is public early.
Built on the synthetic season of tests/test_season.py (virtual time, no league)."""
import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'tests'))
from dflsite import broadcast as B, season as S
import test_season as TS


def add_surfaces(rig):
    """Give every built event a statistics release and a transactions release (private, with a marker naming the event)."""
    for n in sorted(int(k) for k in rig.builds['events']):
        st, tx = 'e%05d-st' % n, 'e%05d-tx' % n
        for name, rel in (('stats', st), ('transactions', tx)):
            d = os.path.join(rig.store, name, 'releases', rel)
            os.makedirs(d, exist_ok=True)
            B.put(os.path.join(d, 'index.json'), {'through_event': n, 'marker': 'RESULT-OF-EVENT-%d' % n})
        rig.builds['events'][str(n)]['stats'] = st
        rig.builds['events'][str(n)]['transactions'] = {'release': tx, 'horizon': 'S901-W00-7post', 'transactions': n}
    B.put(os.path.join(rig.store, S.BUILDS), rig.builds)


class Surfaces(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.rig = TS.Rig(self.tmp.name)
        add_surfaces(self.rig)

    def view(self, plan=None, builds=None):
        return S.materialize(plan or self.rig.plan, builds or self.rig.builds)

    def reveal_times(self, view, name):
        return {r['dst'].split('/')[-1]: r['at_s'] for r in view.reveals if r['dst'].startswith(name + '/releases/')}

    def test_each_release_is_shown_after_its_event_and_after_every_game_through_it(self):
        v = self.view()
        done = {g['gid']: w['start_s'] + max(int(-(-(g['length_s'] + self.rig.builds['games'][g['gid']]['delay_s']) // 1)), 0) for w in v.windows for g in w['games']}
        ev_at = {p['events']: p['at_s'] for p in v.pointers}
        for name, suffix in (('stats', 'st'), ('transactions', 'tx')):
            times = self.reveal_times(v, name)
            self.assertEqual(sorted(times), ['e%05d-%s' % (n, suffix) for n in (1, 2, 3)])
            for n in (1, 2, 3):
                upto = {g for g, r in self.rig.builds['games'].items() if r['seq'] <= n}
                self.assertGreaterEqual(times['e%05d-%s' % (n, suffix)], max([ev_at[n]] + [done[g] for g in upto]))
            self.assertEqual(sorted(times.values()), [times['e%05d-%s' % (n, suffix)] for n in (1, 2, 3)], 'releases are shown in event order')

    def test_the_pointer_follows_its_release_and_carries_the_true_through_event_number(self):
        v = self.view()
        for name in ('stats', 'transactions'):
            rel = {r['dst'].split('/')[-1]: r['at_s'] for r in v.reveals if r['dst'].startswith(name + '/releases/')}
            ptrs = [r for r in v.reveals if r['dst'] == name + '/latest.json']
            self.assertEqual(len(ptrs), 3)
            for r in ptrs:
                p = json.loads(r['data'])
                self.assertEqual(p['kind'], 'pointer')
                self.assertEqual(p['feed_events'], int(p['release'][1:6]))
                self.assertTrue(r['last'], 'the pointer is applied after the release it names')
                self.assertEqual(r['at_s'], rel[p['release']])
        self.assertEqual(v.surfaces, {'stats': {'release': 'e00003-st', 'events': 3}, 'transactions': {'release': 'e00003-tx', 'events': 3}})

    def test_a_game_of_an_earlier_event_that_is_not_over_holds_every_later_release(self):
        plan = copy.deepcopy(self.rig.plan)
        plan['items'] = [it for it in plan['items'] if not (it['kind'] == 'window' and it['key'] == 'w000')]       # week 1's games never get a window: they are not over
        v = S.materialize(plan, copy.deepcopy(self.rig.builds))
        shown = set(self.reveal_times(v, 'stats'))
        self.assertFalse(shown & {'e00002-st', 'e00003-st'}, shown)               # week 1's games are not over, so nothing from week 1 onward is shown (event 1 has none of them)
        self.assertEqual(self.reveal_times(v, 'transactions').keys() & {'e00002-tx', 'e00003-tx'}, set())

    def test_a_release_whose_games_finish_after_its_event_is_delayed_until_they_finish(self):
        plan = copy.deepcopy(self.rig.plan)
        for it in plan['items']:
            if it['kind'] == 'block' and it['events'] == ['week_1']:
                it['start_s'] = 250                                              # the recap airs while week 1's window is still running
        v = S.materialize(plan, copy.deepcopy(self.rig.builds))
        ev_at = {p['events']: p['at_s'] for p in v.pointers}
        t = self.reveal_times(v, 'stats')['e00002-st']
        self.assertGreater(t, ev_at[2], 'the feed shows the event before the statistics may')
        win = next(w for w in v.windows if w['key'] == 'w000')
        self.assertGreaterEqual(t, win['start_s'] + max(g['length_s'] for g in win['games']))

    def test_the_public_tree_has_no_later_event_before_its_time_and_a_carry_restates_the_last_release(self):
        B.FSYNC = False
        self.addCleanup(setattr, B, 'FSYNC', True)
        bc = self.rig.daemon()
        bc.clock.start(TS.T0, 0.0, B.LEASE_S, ready_until=0.0)
        TS.run(bc, TS.T0, TS.T0 + 99)
        self.assertFalse([f for f in self.rig.files() if f.startswith(('stats/', 'transactions/'))])         # nothing before the first event's reveal
        TS.run(bc, TS.T0 + 100, TS.T0 + 101)
        files = self.rig.files()
        self.assertIn('stats/releases/e00001-st/index.json', files)
        self.assertEqual(B.get(self.rig.pub('stats/latest.json'))['release'], 'e00001-st')
        self.assertEqual(B.get(self.rig.pub('transactions/latest.json'))['feed_events'], 1)
        for rel in files:
            if rel.endswith('.json'):
                with open(self.rig.pub(rel)) as f:
                    self.assertNotIn('RESULT-OF-EVENT-2', f.read())                   # no later event anywhere in the public tree
        v = self.view()
        t3 = self.reveal_times(v, 'stats')['e00003-st']
        carry = {'format': S.CARRY_FORMAT, 'format_version': 1, 'season': 902, 'seasons': [901], 'offset_s': t3 + 1000, 'playback': [], 'honors': [], 'replays': [],
                 'last': {'release': 'e00003-0000000003', 'pointer': 'feed/pointers/e00003.json', 'events': 3}, 'surfaces': v.surfaces}
        plan2 = {'format': S.PLAN_FORMAT, 'format_version': 1, 'season': 902, 'event_base': 3, 'total_s': 100, 'params': {'slot_s': 960}, 'rounds': {}, 'round_sizes': {}, 'single': {}, 'games': {}, 'events': ['offseason_open'], 'items': [{'kind': 'block', 'role': 'offseason', 'label': 'opening', 'start_s': 0, 'end_s': 100, 'events': ['offseason_open'], 'events_at': 100, 'parts': []}]}
        v2 = S.materialize(plan2, {'format': S.BUILDS_FORMAT, 'format_version': 1, 'events': {'4': {'key': 'offseason_open', 'release': 'e00004-x', 'events': 4, 'pointer': 'feed/pointers/e00004.json'}}, 'games': {}, 'honors': {}, 'league_id': 'test'}, carry)
        names = {(r['dst'], r['at_s']) for r in v2.reveals}
        self.assertIn(('stats/releases/e00003-st', carry['offset_s']), names)
        self.assertIn(('transactions/latest.json', carry['offset_s']), names)


if __name__ == '__main__':
    unittest.main()

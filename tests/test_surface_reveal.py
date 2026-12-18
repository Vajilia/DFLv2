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
from unittest.mock import patch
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

    def test_missing_extra_or_unmapped_games_are_errors_not_silently_skipped(self):
        b = copy.deepcopy(self.rig.builds)
        del b['games']['S901/reg:w01:g02']                                    # a game of an event that is built is missing
        with self.assertRaises(S.SeasonError) as c:
            S.materialize(self.rig.plan, b)
        self.assertIn('expects 2', str(c.exception))
        b = copy.deepcopy(self.rig.builds)
        b['games']['S901/reg:w01:g01']['key'] = 'week_17'                      # a game under an event the plan does not have
        with self.assertRaises(S.SeasonError):
            S.materialize(self.rig.plan, b)
        b = copy.deepcopy(self.rig.builds)
        b['games']['S901/extra'] = dict(b['games']['S901/reg:w02:g01'])         # one more than the plan expects
        with self.assertRaises(S.SeasonError):
            S.materialize(self.rig.plan, b)
        b = copy.deepcopy(self.rig.builds)
        b['events']['2']['key'] = 'week_9'                                     # an event the plan does not have
        with self.assertRaises(S.SeasonError):
            S.materialize(self.rig.plan, b)
        self.assertEqual(S.expected_games(self.rig.plan, 'offseason_open'), 0)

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


class Failures(unittest.TestCase):
    """The real daemon over a store with surfaces: a failed or late earlier publication keeps every later file unreachable; catch-up never repeats or regresses a pointer; the public
    tree of a season whose later results differ is identical until the moment those results are due."""
    def setUp(self):
        B.FSYNC = False
        self.addCleanup(setattr, B, 'FSYNC', True)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def rig(self, name):
        r = TS.Rig(os.path.join(self.tmp.name, name) if os.makedirs(os.path.join(self.tmp.name, name)) is None else None)
        add_surfaces(r)
        bc = r.daemon()
        bc.clock.start(TS.T0, 0.0, B.LEASE_S, ready_until=0.0)
        return r, bc

    def surface_files(self, r):
        return [f for f in r.files() if f.startswith(('stats/', 'transactions/'))]

    def test_a_failed_earlier_publication_keeps_every_later_surface_file_unreachable_and_catch_up_never_regresses(self):
        r, bc = self.rig('fail')
        v = S.materialize(r.plan, r.builds)
        t2 = next(p['at_s'] for p in v.pointers if p['events'] == 2)
        real = B.shutil.copytree

        def failing(src, dst, *a, **k):
            if 'e00002-0000000002' in str(dst):                                  # the feed release of event 2 (it is copied to a temporary name first)
                raise OSError('disk full')                                       # week 1's feed release cannot be published
            return real(src, dst, *a, **k)
        seen = []
        with patch.object(B.shutil, 'copytree', side_effect=failing):
            t = TS.T0
            while t < TS.T0 + t2 + 4000:
                try:
                    bc.tick(t)
                except OSError:
                    pass
                t += 7
            held = self.surface_files(r)
            for name in ('stats', 'transactions'):
                for n in (2, 3):
                    self.assertFalse([f for f in held if 'e%05d' % n in f], 'event %d %s is reachable although the feed release of event 2 never published' % (n, name))
                    self.assertFalse(os.path.exists(r.pub(name, 'releases', 'e%05d-%s' % (n, 'st' if name == 'stats' else 'tx'))))
            self.assertEqual(B.get(r.pub('stats/latest.json'))['feed_events'], 1)
        seen += [(n, B.get(r.pub(n, 'latest.json'))['feed_events']) for n in ('stats', 'transactions')]      # what was public before the restart
        bc2 = r.daemon()                                                       # a new process after the outage
        t = TS.T0 + t2 + 4000
        for _ in range(4000):
            bc2.tick(t)
            t += 7
            for name in ('stats', 'transactions'):
                path = r.pub(name, 'latest.json')
                if os.path.exists(path):
                    seen.append((name, B.get(path)['feed_events']))
        for name in ('stats', 'transactions'):
            ev = [e for n, e in seen if n == name]
            self.assertEqual(ev, sorted(ev), '%s pointer went backwards' % name)
            self.assertEqual(ev[-1], 3)
            self.assertEqual(sorted(set(ev)), [1, 2, 3], 'every release is shown once, in order')
        self.assertTrue(os.path.isdir(r.pub('stats/releases/e00003-st')))

    def test_a_season_with_different_later_results_has_the_same_public_tree_until_they_are_due_and_a_different_one_after(self):
        a, bca = self.rig('a')
        b, bcb = self.rig('b')
        for n in (3,):                                                         # event 3 is the same event in both stores, with different results and different private surface files
            for name, rel in (('stats', 'e00003-st'), ('transactions', 'e00003-tx')):
                B.put(os.path.join(b.store, name, 'releases', rel, 'index.json'), {'through_event': 3, 'marker': 'DIFFERENT-RESULT-OF-EVENT-3'})
            man = os.path.join(b.store, 'feed/releases', 'e00003-0000000003', 'manifest.json')
            B.put(man, {'release': 'e00003-0000000003', 'secret_marker': 'DIFFERENT-RESULT-OF-EVENT-3'})
        va = S.materialize(a.plan, a.builds)
        due = min(r['at_s'] for r in va.reveals if '00003' in r['dst'])
        t = TS.T0
        while t < TS.T0 + due:
            bca.tick(t)
            bcb.tick(t)
            t += 3
        def tree(r):
            return {f: Path(r.pub(f)).read_bytes() for f in r.files()}
        ta, tb = tree(a), tree(b)
        self.assertEqual(ta.keys(), tb.keys())
        self.assertEqual([f for f in ta if ta[f] != tb[f]], [])               # before the due second the two public trees are byte-identical
        for f in tb:
            self.assertNotIn(b'DIFFERENT-RESULT', tb[f])
        while t < TS.T0 + due + 3000:
            bca.tick(t)
            bcb.tick(t)
            t += 3
        ta, tb = tree(a), tree(b)
        diff = sorted(f for f in set(ta) | set(tb) if ta.get(f) != tb.get(f))
        self.assertTrue(diff, 'after the release the difference must be public (the check is not vacuous)')
        self.assertTrue(all('e00003' in f for f in diff), diff)


if __name__ == '__main__':
    unittest.main()

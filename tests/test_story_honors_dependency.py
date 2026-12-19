"""Stories that depend on the public honors documents (src/dflsite/season.py `_reveal_stories`, src/dflsite/broadcast.py `_condition`):
a story at or after the Ambassador Bowl's close needs the Rings part, and after the year's close all four parts, to be PUBLIC and LISTED in the public honors index.
A part whose bytes differ from the committed digest is refused. Nothing dependent (story file, list entry, count, link) is reachable before then; the reverse (the
digest or the index repaired) publishes everything in order. Built on the synthetic season of tests/test_season.py (virtual time, real daemon)."""
import hashlib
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
import test_surface_reveal as TR

DEP, FREE = 'S901-W97-7post', 'S901-W02-6mon'          # a story that needs the Rings; one that needs nothing


def build_rig(tmp, honors_bytes=b'{"kind":"rings","season":1}\n', digest=None):
    rig = TS.Rig(tmp)
    TR.add_surfaces(rig)
    for n in rig.builds['events']:
        rig.builds['events'][n]['transactions']['horizon'] = 'S901-W98-7post'
    os.makedirs(os.path.join(rig.store, 'honors', 's901'), exist_ok=True)
    with open(os.path.join(rig.store, 'honors', 's901', 'rings.json'), 'wb') as f:
        f.write(honors_bytes)
    rig.builds['honors'] = {'rings': 's901/rings.json'}
    rig.builds['honors_digest'] = {'rings': digest or hashlib.sha256(honors_bytes).hexdigest()}
    rig.plan['items'][-1]['parts'] = [{'part': 'rings', 'at': 60, 'event': 'week_2'}]
    B.put(os.path.join(rig.store, S.PLAN), rig.plan)
    TR.add_stories(rig, {3: [TR.story(1, FREE, week=2), TR.story(2, DEP, week=97, kind='honors'), TR.story(3, 'S901-W98-7post', week=98, kind='resolution')]})
    return rig


def tick_until(rig, bc, a, b, on_tick=None):
    seen = {}
    t = a
    while t <= b:
        bc.tick(TS.T0 + t)
        if on_tick:
            on_tick(t)
        for f in rig.files():
            seen.setdefault(f, t)
        t += 1
    return seen


class HonorsDependency(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        B.FSYNC = False
        self.addCleanup(setattr, B, 'FSYNC', True)

    def start(self, **kw):
        rig = build_rig(self.tmp.name, **kw)
        bc = rig.daemon()
        bc.clock.start(TS.T0, 0.0, B.LEASE_S, ready_until=0.0)
        return rig, bc

    def test_the_view_holds_a_story_for_its_honors_parts_and_never_shows_it_before_them(self):
        rig = build_rig(self.tmp.name)
        v = S.materialize(rig.plan, rig.builds)
        shown = {r['dst'].split('/')[-1][:-5]: r for r in v.reveals if r['dst'].startswith('stories/items/')}
        part = [r for r in v.reveals if r['dst'] == 'broadcast/honors/s901/rings.json'][0]
        self.assertEqual(sorted(shown), ['st0001', 'st0002'], 'the story that needs the three parts nobody scheduled is held')
        self.assertGreaterEqual(shown['st0002']['at_s'], part['at_s'])
        self.assertEqual(shown['st0002']['requires'], ['broadcast/honors/s901/rings.json'])
        self.assertEqual(shown['st0002']['requires_listed'], [{'index': 'broadcast/honors/index.json', 'key': 'parts', 'file': 's901/rings.json'}])
        self.assertNotIn('requires', shown['st0001'], 'a story with no honors dependency waits for nothing else')
        self.assertEqual(part['expect_sha256'], rig.builds['honors_digest']['rings'])
        idx = [r for r in v.reveals if r['dst'] == 'broadcast/honors/index.json'][-1]
        self.assertEqual(idx['requires'], ['broadcast/honors/s901/rings.json'])

    def test_the_normal_run_publishes_part_then_index_then_story_then_lists(self):
        rig, bc = self.start()
        seen = tick_until(rig, bc, 0, rig.plan['total_s'] + 300)
        order = ['broadcast/honors/s901/rings.json', 'broadcast/honors/index.json', 'stories/items/st0002.json']
        for a, b in zip(order, order[1:]):
            self.assertLessEqual(seen[a], seen[b], '%s before %s' % (a, b))
        self.assertNotIn('stories/items/st0003.json', seen, 'a story that depends on parts nobody published has no trace')
        for f in rig.files():
            if f.startswith('stories/') and f.endswith('.json') and 'items' not in f:
                self.assertNotIn('st0003', B._raw(rig.pub(f)).decode())
        top = B.get(rig.pub('stories/index.json'))
        self.assertEqual(top['seasons'][0]['count'], 2)

    def test_a_part_that_differs_from_its_committed_digest_is_refused_and_nothing_dependent_appears_until_it_is_repaired(self):
        rig, bc = self.start(digest='0' * 64)
        end = rig.plan['total_s'] + 300
        seen = tick_until(rig, bc, 0, end)
        self.assertNotIn('broadcast/honors/s901/rings.json', seen)
        self.assertNotIn('stories/items/st0002.json', seen, 'the dependent story must not appear while its honors part is refused')
        idx = B.get(rig.pub('broadcast/honors/index.json')) if os.path.exists(rig.pub('broadcast/honors/index.json')) else {'parts': []}
        self.assertEqual(idx['parts'], [], 'the index never names a part that is not public')
        for f in rig.files():
            if f.startswith('stories/') and f.endswith('.json') and not f.startswith('stories/items/'):
                self.assertNotIn('st0002', B._raw(rig.pub(f)).decode(), f + ' names a held story')
        self.assertIn('stories/items/st0001.json', seen, 'an independent story is not held back by it')
        self.assertTrue([w for w in B.REFUSED if 'digest' in w[1]], 'the refusal is reported')
        # the reverse: the committed digest is repaired; the next ticks publish everything in order, once
        good = hashlib.sha256(open(os.path.join(rig.store, 'honors', 's901', 'rings.json'), 'rb').read()).hexdigest()
        rig.builds['honors_digest']['rings'] = good
        B.put(os.path.join(rig.store, S.BUILDS), rig.builds)
        seen2 = tick_until(rig, bc, end + 1, end + 400)
        for f in ('broadcast/honors/s901/rings.json', 'broadcast/honors/index.json', 'stories/items/st0002.json'):
            self.assertIn(f, seen2, f + ' appears after the repair')
        self.assertLessEqual(seen2['broadcast/honors/s901/rings.json'], seen2['stories/items/st0002.json'])
        self.assertEqual(B.get(rig.pub('stories/index.json'))['seasons'][0]['count'], 2)

    def test_a_damaged_part_file_in_the_store_is_refused_the_same_way(self):
        rig, bc = self.start()
        with open(os.path.join(rig.store, 'honors', 's901', 'rings.json'), 'ab') as f:
            f.write(b' ')                                                       # one byte: the committed digest no longer matches
        seen = tick_until(rig, bc, 0, rig.plan['total_s'] + 300)
        self.assertNotIn('broadcast/honors/s901/rings.json', seen)
        self.assertNotIn('stories/items/st0002.json', seen)


def write(path, text):
    with open(path, 'w') as f:
        f.write(text)


class Primitive(unittest.TestCase):
    """`_reveals` conditions on their own, against a public folder the test controls (a withheld or corrupted index)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store, self.public = os.path.join(self.tmp.name, 's'), os.path.join(self.tmp.name, 'p')
        os.makedirs(os.path.join(self.store, 'stories/items'))
        os.makedirs(os.path.join(self.public, 'broadcast/honors/s001'))
        with open(os.path.join(self.store, 'stories/items/x.json'), 'w') as f:
            f.write('{"id":"x"}')
        self.part = os.path.join(self.public, 'broadcast/honors/s001/rings.json')
        self.index = os.path.join(self.public, 'broadcast/honors/index.json')
        self.rev = [{'at_s': 5, 'src': 'stories/items/x.json', 'dst': 'stories/items/x.json', 'requires': ['broadcast/honors/s001/rings.json'],
                     'requires_listed': [{'index': 'broadcast/honors/index.json', 'key': 'parts', 'file': 's001/rings.json'}]}]

    def run_(self):
        return B._reveals(self.store, self.public, self.rev, 10)

    def test_part_files_present_but_index_withheld_or_corrupt_or_not_listing_them_publishes_nothing_dependent_then_the_reverse_does(self):
        write(self.part, '{}')
        dst = os.path.join(self.public, 'stories/items/x.json')
        self.assertEqual(self.run_(), (0, 0)); self.assertFalse(os.path.exists(dst), 'index withheld')
        write(self.index, 'not json {')
        self.assertEqual(self.run_(), (0, 0)); self.assertFalse(os.path.exists(dst), 'index corrupt')
        write(self.index, json.dumps({'parts': [{'file': 's001/tiara.json'}]}))
        self.assertEqual(self.run_(), (0, 0)); self.assertFalse(os.path.exists(dst), 'index does not list the part')
        self.assertTrue(B.REFUSED)
        write(self.index, json.dumps({'parts': [{'file': 's001/rings.json'}]}))
        self.assertEqual(self.run_(), (1, 0)); self.assertTrue(os.path.exists(dst), 'the reverse publishes it')

    def test_a_missing_part_file_blocks_even_a_correct_index(self):
        write(self.index, json.dumps({'parts': [{'file': 's001/rings.json'}]}))
        self.assertEqual(self.run_(), (0, 0))
        self.assertFalse(os.path.exists(os.path.join(self.public, 'stories/items/x.json')))

    def test_a_group_picks_the_newest_version_whose_conditions_hold(self):
        os.makedirs(os.path.join(self.store, 'x'), exist_ok=True)
        rev = [{'at_s': 1, 'dst': 'l.json', 'data': b'old', 'group': 'g', 'last': True},
               {'at_s': 2, 'dst': 'l.json', 'data': b'new', 'group': 'g', 'last': True, 'order': 1, 'requires': ['stories/items/x.json']}]
        B._reveals(self.store, self.public, rev, 5)
        self.assertEqual(B._raw(os.path.join(self.public, 'l.json')), b'old', 'the newer version waits for its file; the older one is shown')
        os.makedirs(os.path.join(self.public, 'stories/items'))
        write(os.path.join(self.public, 'stories/items/x.json'), '{}')
        B._reveals(self.store, self.public, rev, 5)
        self.assertEqual(B._raw(os.path.join(self.public, 'l.json')), b'new')


if __name__ == '__main__':
    unittest.main()

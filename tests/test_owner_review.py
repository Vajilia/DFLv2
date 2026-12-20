"""Private review notes: schema, run and game checks, durability, idempotence, corrections, concurrency."""
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from dflsite import owner_review as R  # noqa: E402
from dflsite.owner_control import Refused  # noqa: E402


def mark(**kw):
    m = {'v': 1, 'run': 'dfl:1', 'gid': 'S001-g1', 'play': 3, 'pos': 123.4567, 'mode': 'held', 'surface': '3d', 'id': 'mark-0000001'}
    m.update(kw)
    return m


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store, self.public = os.path.join(self.tmp.name, 'store'), os.path.join(self.tmp.name, 'public')
        os.makedirs(os.path.join(self.public, 'broadcast'))
        with open(os.path.join(self.public, 'broadcast', 'schedule.json'), 'w') as f:
            json.dump({'windows': [{'games': [{'gid': 'S001-g1'}, {'gid': 'S001-g2'}]}]}, f)
        self.r = R.Review(self.store, self.public, run='dfl:1', clock=lambda: 1000.0)

    def tearDown(self):
        self.tmp.cleanup()

    def lines(self):
        with open(self.r.path) as f:
            return [json.loads(x) for x in f.read().splitlines()]

    def test_a_valid_mark_is_stored_exactly_with_the_viewed_position_rounded(self):
        out = self.r.save(mark(), 'wrong', 'the ball <b>teleports</b>')
        self.assertEqual(out, {'result': 'saved', 'seq': 1})
        n = self.lines()[0]
        self.assertEqual(n['mark']['pos'], 123.457)
        self.assertEqual(n['text'], 'the ball <b>teleports</b>')           # text only, stored verbatim
        self.assertEqual((n['category'], n['seq'], n['at']), ('wrong', 1, 1000.0))

    def test_schema_refusals_write_nothing(self):
        bad = [mark(v=2), mark(v=True), mark(gid='../x'), mark(gid='a b'), mark(gid='x' * 97), mark(gid=''), mark(play=-1), mark(play='3'), mark(play=True), mark(pos=-1), mark(pos=float('nan')), mark(pos='1'),
               mark(pos=True), mark(mode='live2'), mark(surface='4d'), mark(id='short'), mark(id='x' * 65), mark(run='a b'), mark(extra=1)]
        for m in bad:
            with self.assertRaises(Refused, msg=str(m)):
                self.r.save(m, 'wrong', 'x')
        m = mark(); del m['pos']
        with self.assertRaises(Refused):
            self.r.save(m, 'wrong', 'x')
        for cat, text in (('bogus', 'x'), ('wrong', 'x' * 2001), ('wrong', 'a\x00b'), ('wrong', 5)):
            with self.assertRaises(Refused):
                self.r.save(mark(), cat, text)
        self.assertFalse(os.path.exists(self.r.path))

    def test_the_broadcasts_own_game_ids_are_accepted(self):
        json.dump({'windows': [{'games': [{'gid': 'S001/reg:w02:g01'}]}]}, open(os.path.join(self.public, 'broadcast', 'schedule.json'), 'w'))
        self.assertEqual(self.r.save(mark(gid='S001/reg:w02:g01'), 'wrong', 'x')['result'], 'saved')

    def test_play_may_be_null_for_a_finished_game_view(self):
        self.assertEqual(self.r.save(mark(play=None, mode='final'), 'great', '')['result'], 'saved')

    def test_another_run_or_an_unscheduled_game_is_refused(self):
        with self.assertRaises(Refused) as c:
            self.r.save(mark(run='dfl:2'), 'wrong', 'x')
        self.assertEqual(c.exception.code, 409)
        with self.assertRaises(Refused) as c:
            self.r.save(mark(gid='S001-zzz'), 'wrong', 'x')
        self.assertEqual(c.exception.code, 409)
        self.assertFalse(os.path.exists(self.r.path))

    def test_saved_is_answered_only_after_the_line_and_the_directory_are_on_disk(self):
        order = []
        real = os.fsync
        with mock.patch('os.fsync', side_effect=lambda fd: (order.append('fsync'), real(fd))[1]):
            with mock.patch('dflsite.owner_review._fsync_dir', side_effect=lambda d: order.append('dir')):
                self.r.save(mark(), 'wrong', 'x')
        self.assertEqual(order, ['fsync', 'dir'])
        # the line is complete and readable by an independent reader before the answer was given
        self.assertEqual(len(self.lines()), 1)

    def test_the_same_id_is_a_duplicate_and_adds_nothing_other_content_is_refused(self):
        self.assertEqual(self.r.save(mark(), 'wrong', 'x')['seq'], 1)
        self.assertEqual(self.r.save(mark(), 'wrong', 'x'), {'result': 'duplicate', 'seq': 1})
        self.assertEqual(len(self.lines()), 1)
        with self.assertRaises(Refused) as c:
            self.r.save(mark(), 'wrong', 'a different text')
        self.assertEqual(c.exception.code, 409)
        with self.assertRaises(Refused):
            self.r.save(mark(pos=5), 'wrong', 'x')
        self.assertEqual(len(self.lines()), 1)

    def test_a_correction_is_a_new_line_that_names_the_old_mark(self):
        self.r.save(mark(), 'wrong', 'first')
        out = self.r.save(mark(id='mark-0000002'), 'wrong', 'second thoughts', corrects='mark-0000001')
        self.assertEqual(out['seq'], 2)
        self.assertEqual(self.lines()[1]['corrects'], 'mark-0000001')
        self.assertEqual(self.lines()[0]['text'], 'first')                  # nothing edited
        with self.assertRaises(Refused):
            self.r.save(mark(id='mark-0000003'), 'wrong', 'x', corrects='mark-9999999')

    def test_concurrent_saves_get_distinct_sequence_numbers_and_one_line_each(self):
        res = []
        def go(i):
            r = R.Review(self.store, self.public, run='dfl:1')       # separate objects: the file lock, not the object, serialises
            res.append(r.save(mark(id='mark-%07d' % (i % 20)), 'idea', 'n%d' % (i % 20)))
        ts = [threading.Thread(target=go, args=(i,)) for i in range(60)]
        [t.start() for t in ts]; [t.join() for t in ts]
        lines = self.lines()
        self.assertEqual(len(lines), 20)                                   # 60 requests for 20 ids: each saved once
        self.assertEqual(sorted(n['seq'] for n in lines), list(range(1, 21)))
        self.assertEqual(sum(1 for r in res if r['result'] == 'saved'), 20)

    def test_a_torn_last_line_is_never_an_acknowledged_note_and_does_not_block_new_ones(self):
        self.r.save(mark(), 'wrong', 'x')
        with open(self.r.path, 'a') as f:
            f.write('{"mark": {"id": "torn')
        self.assertEqual(len(self.r.list()), 1)
        self.assertEqual(self.r.save(mark(id='mark-0000002'), 'wrong', 'y')['seq'], 2)
        self.assertEqual([n['seq'] for n in self.r.list()], [1, 2])

    def test_nothing_is_written_to_the_public_tree(self):
        before = sorted(os.path.join(d, n) for d, _, ns in os.walk(self.public) for n in ns)
        self.r.save(mark(), 'wrong', 'SECRET-NOTE-TEXT')
        after = sorted(os.path.join(d, n) for d, _, ns in os.walk(self.public) for n in ns)
        self.assertEqual(before, after)
        for p in after:
            with open(p, 'rb') as f:
                raw = f.read()
            self.assertNotIn(b'SECRET-NOTE-TEXT', raw)
            self.assertNotIn(b'mark-0000001', raw)


if __name__ == '__main__':
    unittest.main()

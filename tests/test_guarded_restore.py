"""The guarded restore (tools/guarded_restore.py): a recovery set comes back paused, bound to a NEW reviewed monitor folder, with no inherited credentials, or not at all.

Built on the recovery-set fixture (the real engine and builder for 13 events, once per run)."""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'tests'))
import broadcast_run as R
import guarded_restore as GR
import recovery_set as RS
import season_checkpoint as CP
from test_recovery_set import Fixture


def run_daemon(argv):
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        code = R.main(argv)
    return code, [json.loads(l) for l in err.getvalue().splitlines() if l.startswith('{')]


class Guarded(Fixture):
    def setUp(self):
        super().setUp()
        res = RS.create(self.root, self.public, self.set_path(), fsync=False)
        self.assertTrue(res['ok'], res)
        self.guard = tempfile.mkdtemp(dir=self.w)
        self.dest = os.path.join(self.w, 'restored')

    def restore(self, **kw):
        args = dict(setdir=self.set_path(), dest=self.dest, guard=self.guard, reason='reviewed: midseason host-loss rehearsal')
        args.update(kw)
        return GR.restore(**args)

    def launch(self, extra, deadline=1.0):
        return run_daemon(['run', '--root', os.path.join(self.dest, 'root'), '--public', os.path.join(self.dest, 'public'), '--tick', '0.2', '--deadline', str(time.time() + deadline)] + extra)

    def nothing_new(self, before):
        self.assertEqual(sorted(os.listdir(self.w)), before, 'nothing was created')

    # ------------------------------------------------------------------------------------------------------------------------------------------------
    def test_a_legitimate_recovery_comes_back_paused_bound_to_the_new_guard_and_without_credentials(self):
        r = self.restore()
        self.assertTrue(r['ok'], r)
        root, public = os.path.join(self.dest, 'root'), os.path.join(self.dest, 'public')
        self.assertTrue(os.path.isfile(os.path.join(root, 'store', 'PAUSE')))
        self.assertEqual(os.path.getsize(os.path.join(root, 'store', 'PAUSE')), 0)
        self.assertFalse(os.path.realpath(public).startswith(os.path.realpath(root) + os.sep), 'the public folder is beside the root, not inside it')
        b = json.loads(Path(root, 'store', 'guard_binding.json').read_text())
        self.assertEqual(b['guard'], os.path.realpath(self.guard))
        self.assertEqual(b['root'], os.path.realpath(root))
        self.assertEqual(b['public'], os.path.realpath(public))
        rec = json.loads(Path(self.dest, 'RESTORE_RECORD.json').read_text())
        self.assertEqual(rec['review_reason'], 'reviewed: midseason host-loss rehearsal')
        self.assertTrue(rec['paused'] and rec['deep_verified'])
        self.assertEqual([rel for rel, _ in CP.walk(self.dest) if CP.SECRET.search(rel)], [], 'no credential file was inherited or created')
        self.assertFalse(os.path.exists(os.path.join(root, 'owner_control.token')))
        for suffix in ('.rs', '.arranging', '.restoring'):
            self.assertFalse(os.path.exists(self.dest + suffix), suffix)
        # the first launch: unguarded or with another guard is refused; the reviewed guard starts it, and it stands paused
        before = Path(root, 'store', 'guard_binding.json').read_text()
        code, lines = self.launch([])
        self.assertEqual(code, 78, lines)
        code, lines = self.launch(['--guard', tempfile.mkdtemp(dir=self.w)])
        self.assertEqual(code, 78, lines)
        self.assertEqual(Path(root, 'store', 'guard_binding.json').read_text(), before)
        code, lines = self.launch(['--guard', self.guard])
        self.assertEqual(code, 0, lines)
        clock = json.loads(Path(root, 'store', 'clock.json').read_text())
        self.assertEqual(clock['state'], 'paused')
        self.assertTrue(os.path.exists(os.path.join(root, 'store', 'PAUSE')), 'the pause is still there')

    def test_host_only_restore_keeps_the_pause_the_guard_binding_and_the_review_and_transfers_no_league(self):
        r = self.restore(host_only=True)
        self.assertTrue(r['ok'], r)
        root, public = os.path.join(self.dest, 'root'), os.path.join(self.dest, 'public')
        self.assertEqual(sorted(os.listdir(root)), ['store'], 'no league in the host tree')
        self.assertFalse([rel for rel, _ in CP.walk(self.dest) if 'league' in rel.split('/')[0] or rel.endswith(('league.db', 'league.db.archive', 'events.jsonl'))])
        self.assertTrue(os.path.isfile(os.path.join(root, 'store', 'PAUSE')))
        b = json.loads(Path(root, 'store', 'guard_binding.json').read_text())
        self.assertEqual((b['guard'], b['root'], b['public']), (os.path.realpath(self.guard), os.path.realpath(root), os.path.realpath(public)))
        rec = json.loads(Path(self.dest, 'RESTORE_RECORD.json').read_text())
        self.assertEqual(rec['review_reason'], 'reviewed: midseason host-loss rehearsal')
        self.assertTrue(rec['paused'] and rec['deep_verified'] and rec['host_only'])
        self.assertEqual([rel for rel, _ in CP.walk(self.dest) if CP.SECRET.search(rel)], [])
        # the first launch is as for a full restore: unguarded or another guard is refused (78), the reviewed guard starts it, paused, with no league on the host
        before = Path(root, 'store', 'guard_binding.json').read_text()
        code, lines = self.launch([])
        self.assertEqual(code, 78, lines)
        code, lines = self.launch(['--guard', tempfile.mkdtemp(dir=self.w)])
        self.assertEqual(code, 78, lines)
        self.assertEqual(Path(root, 'store', 'guard_binding.json').read_text(), before)
        code, lines = self.launch(['--guard', self.guard])
        self.assertEqual(code, 0, lines)
        self.assertEqual(json.loads(Path(root, 'store', 'clock.json').read_text())['state'], 'paused')
        self.assertTrue(os.path.exists(os.path.join(root, 'store', 'PAUSE')))
        self.assertEqual(sorted(os.listdir(root)), ['store'], 'the daemon created no league')
        # the operator review and the new guard are still required, and nothing is created otherwise
        shutil.rmtree(self.dest)
        listing = sorted(os.listdir(self.w))
        for kw, stage in (({'reason': ' '}, 'review'), ({'guard': os.path.join(self.w, 'nowhere')}, 'guard')):
            self.assertEqual(self.restore(host_only=True, **kw)['stage'], stage)
        self.nothing_new(listing)

    def test_a_review_reason_and_a_usable_new_guard_are_required_and_nothing_is_created_otherwise(self):
        before = sorted(os.listdir(self.w))
        for kw, word in (({'reason': ''}, 'review-reason'), ({'reason': '   '}, 'review-reason'), ({'guard': None}, 'monitor folder'),
                         ({'guard': os.path.join(self.w, 'no_such_folder')}, 'monitor folder')):
            r = self.restore(**kw)
            self.assertFalse(r['ok'], kw)
            self.assertIn(word, ' '.join(r['problems']))
            self.nothing_new(before)
        for name in ('TRIPPED', 'RUN_OPEN'):                                  # a latched or unaccounted monitor folder is never reused, and the restore never clears it
            Path(self.guard, name).write_text('{}')
            r = self.restore()
            self.assertFalse(r['ok'])
            self.assertIn(name, ' '.join(r['problems']))
            self.assertTrue(os.path.exists(os.path.join(self.guard, name)), 'the latch was not cleared')
            os.unlink(os.path.join(self.guard, name))
            self.nothing_new(before + [os.path.basename(self.guard)] if False else before)
        inside = os.path.join(self.dest, 'guard')
        os.makedirs(inside)
        r = self.restore(guard=inside)
        self.assertFalse(r['ok'])
        os.rmdir(inside)
        os.rmdir(self.dest)

    def test_a_set_that_does_not_verify_is_not_restored(self):
        victim = None
        for d, _, names in os.walk(self.set_path()):
            for n in names:
                if d.endswith('files') or '/files/' in d:
                    victim = os.path.join(d, n)
        self.assertIsNotNone(victim)
        data = bytearray(Path(victim).read_bytes() or b'x')
        data[0] ^= 1
        Path(victim).write_bytes(bytes(data))
        before = sorted(os.listdir(self.w))
        r = self.restore()
        self.assertFalse(r['ok'])
        self.assertEqual(r['stage'], 'verify set')
        self.nothing_new(before)

    def test_an_interrupted_restore_leaves_no_destination_and_the_next_one_refuses_until_it_is_quarantined(self):
        calls = {'n': 0}
        real = __import__('shutil').move

        def dies_on_the_second_move(a, b, *x, **k):
            calls['n'] += 1
            if calls['n'] == 2:
                raise KeyboardInterrupt('killed half way')
            return real(a, b, *x, **k)
        with mock.patch.object(GR.shutil, 'move', dies_on_the_second_move):
            with self.assertRaises(KeyboardInterrupt):
                self.restore()
        self.assertFalse(os.path.exists(self.dest), 'the destination exists only when everything succeeded')
        left = [s for s in ('.rs', '.arranging') if os.path.exists(self.dest + s)]
        self.assertTrue(left, 'the unfinished folders are kept as evidence')
        r = self.restore()
        self.assertFalse(r['ok'])
        self.assertIn('did not finish', ' '.join(r['problems']))
        self.assertFalse(os.path.exists(self.dest))

    def test_a_credential_looking_file_in_the_restored_tree_refuses_the_restore(self):
        real = CP.walk

        def with_a_secret(top):
            yield from real(top)
            yield 'root/store/owner_control.token', os.path.join(top, 'x')
        with mock.patch.object(GR.CP, 'walk', with_a_secret):
            r = self.restore()
        self.assertFalse(r['ok'])
        self.assertEqual(r['stage'], 'credentials')
        self.assertFalse(os.path.exists(self.dest))

    def test_the_space_and_inode_preflight_refuses_before_anything_is_copied(self):
        before = sorted(os.listdir(self.w))
        r = self.restore(free=lambda p: 1 << 20)
        self.assertFalse(r['ok'])
        self.assertEqual(r['stage'], 'preflight')
        self.nothing_new(before)
        r = self.restore(free=lambda p: 1 << 50, free_inodes=lambda p: 50)
        self.assertFalse(r['ok'])
        self.assertIn('inodes', ' '.join(r['problems']))
        self.nothing_new(before)


if __name__ == '__main__':
    unittest.main()

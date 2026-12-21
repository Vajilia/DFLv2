"""The daemon's rehearsal caps (tools/broadcast_run.py): --deadline pauses and exits 0, --max-public-gb exits 70, both leave everything in place."""
import contextlib
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'tests'))
from dflsite import broadcast as B, season as S, status as ST
import broadcast_run as R
from test_season import Rig


def run_daemon(argv):
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        code = R.main(argv)
    return code, [json.loads(l) for l in err.getvalue().splitlines() if l.startswith('{')]


class Caps(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.rig = Rig(self.tmp)
        self.root = self.tmp
        self.pub = tempfile.mkdtemp()                       # outside the private root, as the daemon requires
        self.rig.public = self.pub
        self.args = ['run', '--root', self.root, '--public', self.pub, '--tick', '0.2']

    def test_deadline_pauses_and_exits_zero_and_stays_paused(self):
        code, lines = run_daemon(self.args + ['--deadline', str(time.time() + 1.5)])
        self.assertEqual(code, 0)
        self.assertTrue(any(l.get('deadline') for l in lines), lines)
        self.assertTrue(os.path.exists(os.path.join(self.rig.store, S.PAUSE)))
        self.assertEqual(ST.read(os.path.join(self.rig.public, 'status.json'))['runner']['state'], 'paused')
        pos = B.Clock(self.rig.store, os.path.join(self.rig.store, '_u')).state()
        self.assertEqual(pos['state'], 'paused')
        # a restart with a deadline already past does not continue: it pauses again at once
        code2, lines2 = run_daemon(self.args + ['--deadline', str(time.time() - 5)])
        self.assertEqual(code2, 0)
        self.assertTrue(any(l.get('deadline') for l in lines2))
        self.assertTrue(os.path.exists(os.path.join(self.rig.public, 'broadcast', 'clock.json')))     # nothing was deleted

    def test_the_daemon_records_the_monitor_folder_its_launch_obeyed_and_an_unguarded_launch_says_so(self):
        guard = tempfile.mkdtemp()
        code, _ = run_daemon(self.args + ['--guard', guard, '--deadline', str(time.time() + 1.0)])
        self.assertEqual(code, 0)
        b = json.loads(Path(self.rig.store, 'guard_binding.json').read_text())
        self.assertEqual(b['guard'], os.path.realpath(guard))
        self.assertEqual(b['root'], os.path.realpath(self.root))
        self.assertEqual(b['public'], os.path.realpath(self.pub))
        # an unguarded store may be launched unguarded again (nothing was bound)
        other = tempfile.mkdtemp()
        tmp2 = tempfile.mkdtemp()
        pub2 = tempfile.mkdtemp()
        rig2 = Rig(tmp2)
        code, _ = run_daemon(['run', '--root', tmp2, '--public', pub2, '--tick', '0.2', '--deadline', str(time.time() + 1.0)])
        self.assertEqual(code, 0)
        self.assertIsNone(json.loads(Path(rig2.store, 'guard_binding.json').read_text())['guard'])
        code, _ = run_daemon(['run', '--root', tmp2, '--public', pub2, '--tick', '0.2', '--guard', other, '--deadline', str(time.time() + 1.0)])   # guarding may be added
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(Path(rig2.store, 'guard_binding.json').read_text())['guard'], os.path.realpath(other))

    def bound(self):
        guard = tempfile.mkdtemp()
        code, _ = run_daemon(self.args + ['--guard', guard, '--deadline', str(time.time() + 1.0)])
        self.assertEqual(code, 0)
        path = os.path.join(self.rig.store, 'guard_binding.json')
        return guard, path, Path(path).read_text()

    def test_a_second_launch_cannot_replace_a_bound_guard_unguarded_or_with_another_healthy_one(self):
        guard, path, before = self.bound()
        for extra in ([], ['--guard', tempfile.mkdtemp()]):                                      # unguarded, or a different monitor folder that is perfectly healthy
            code, lines = run_daemon(self.args + extra + ['--deadline', str(time.time() + 1.0)])
            self.assertEqual(code, 78, lines)
            self.assertEqual([l['refused'] for l in lines if 'refused' in l], ['guard_binding'])
            self.assertEqual(Path(path).read_text(), before, 'the record is untouched')
            self.assertFalse(os.path.exists(os.path.join(self.rig.store, 'guard_binding_history.jsonl')))
        code, _ = run_daemon(self.args + ['--guard', guard, '--deadline', str(time.time() + 1.0)])  # the same launch again is fine
        self.assertEqual(code, 0)

    def test_a_latched_or_completed_store_is_still_refused_without_a_reviewed_rebind(self):
        guard, path, before = self.bound()
        Path(guard, 'TRIPPED').write_text('{"kind": "monitor_silent"}')            # a latched monitor folder
        code, lines = run_daemon(self.args + ['--deadline', str(time.time() + 1.0)])             # a relaunch that names no guard at all
        self.assertEqual(code, 78, lines)
        self.assertEqual(Path(path).read_text(), before)
        self.assertFalse(os.path.exists(os.path.join(guard, 'trips.jsonl')), 'the refusal changed nothing in the monitor folder')

    def test_a_copy_on_other_roots_needs_an_explicit_reviewed_rebind_that_keeps_the_old_record(self):
        import shutil
        guard, path, before = self.bound()
        root2, pub2 = tempfile.mkdtemp(), tempfile.mkdtemp()
        shutil.copytree(self.root, root2, dirs_exist_ok=True)
        shutil.copytree(self.pub, pub2, dirs_exist_ok=True)
        args2 = ['run', '--root', root2, '--public', pub2, '--tick', '0.2', '--guard', guard, '--deadline', str(time.time() + 1.0)]
        code, lines = run_daemon(args2)                                                          # the same guard name does not make a copy the same run
        self.assertEqual(code, 78, lines)
        self.assertEqual(Path(root2, 'store', 'guard_binding.json').read_text(), before)
        code, lines = run_daemon(args2 + ['--rebind-reason', 'isolated restore rehearsal, reviewed'])
        self.assertEqual(code, 0, lines)
        now = json.loads(Path(root2, 'store', 'guard_binding.json').read_text())
        self.assertEqual(now['root'], os.path.realpath(root2))
        hist = [json.loads(l) for l in Path(root2, 'store', 'guard_binding_history.jsonl').read_text().splitlines()]
        self.assertEqual(len(hist), 1)
        self.assertEqual(hist[0]['reason'], 'isolated restore rehearsal, reviewed')
        self.assertEqual(hist[0]['replaced'], before)
        self.assertEqual(Path(path).read_text(), before, 'the original store is untouched')

    def test_an_unreadable_or_forged_record_refuses_the_launch(self):
        guard, path, before = self.bound()
        Path(path).write_text('not json')
        code, lines = run_daemon(self.args + ['--guard', guard, '--deadline', str(time.time() + 1.0)])
        self.assertEqual(code, 78, lines)

    def test_a_running_clock_restored_after_a_long_loss_stands_paused_at_the_end_of_its_last_lease_not_after_the_gap(self):
        import shutil
        t0 = time.time() - 3600                                                                 # the host was lost an hour ago, while the clock was running
        bc = S.SeasonBroadcaster(self.rig.store, self.pub, 90)
        bc.clock.start(t0, 300.0, 90)
        bc.tick(t0)
        before = B.Clock(self.rig.store, os.path.join(self.rig.store, '_u')).state()
        self.assertEqual(before['state'], 'running')
        root2, pub2 = tempfile.mkdtemp(), tempfile.mkdtemp()                                    # the restored copy: a new host, the pause put there first
        shutil.copytree(self.root, root2, dirs_exist_ok=True)
        shutil.copytree(self.pub, pub2, dirs_exist_ok=True)
        Path(root2, 'store', 'daemon.lock').unlink(missing_ok=True)
        Path(root2, 'store', S.PAUSE).write_text('')
        code, lines = run_daemon(['run', '--root', root2, '--public', pub2, '--tick', '0.2', '--deadline', str(time.time() + 1.5)])
        self.assertEqual(code, 0, lines)
        after = B.Clock(os.path.join(root2, 'store'), os.path.join(root2, 'store', '_u')).state()
        self.assertEqual(after['state'], 'paused')
        expected = B.position(before, time.time())                                               # what viewers' clocks stopped at: the lease end, never past the coverage published in the backup
        self.assertGreater(expected, 300.0)
        self.assertAlmostEqual(after['anchor_pos'], expected, delta=0.01, msg='the position is the end of the last lease and coverage: the hour of loss is not played')
        self.assertLessEqual(after['anchor_pos'], 300.0 + 90 + 1e-6)

    def test_deadline_accepts_iso_text(self):
        self.assertAlmostEqual(R.parse_deadline('2026-11-07T06:00:00Z'), 1794031200.0)
        self.assertAlmostEqual(R.parse_deadline('2026-11-07T06:00:00'), 1794031200.0)
        self.assertAlmostEqual(R.parse_deadline('2026-11-06T22:00:00-08:00'), 1794031200.0)
        self.assertEqual(R.parse_deadline('1794031200'), 1794031200.0)

    def test_public_size_cap_exits_70_and_leaves_the_folder(self):
        os.makedirs(self.rig.public, exist_ok=True)
        with open(os.path.join(self.rig.public, 'broadcast_marker.bin'), 'wb') as f:
            f.write(b'x' * 2_000_000)
        os.makedirs(os.path.join(self.rig.public, 'broadcast'), exist_ok=True)
        open(os.path.join(self.rig.public, 'broadcast', 'clock.json'), 'w').write('{}')          # makes it a folder the daemon may own
        code, lines = run_daemon(self.args + ['--max-public-gb', '0.001'])
        self.assertEqual(code, 70)
        cap = [l for l in lines if l.get('cap_exceeded')]
        self.assertEqual(len(cap), 1)
        self.assertGreater(cap[0]['public_bytes'], cap[0]['cap_bytes'])
        self.assertTrue(os.path.exists(os.path.join(self.rig.public, 'broadcast_marker.bin')))

    def test_tree_bytes_counts_files_not_links(self):
        d = os.path.join(self.tmp, 'tb'); os.makedirs(os.path.join(d, 'a/b'))
        open(os.path.join(d, 'a/b/f'), 'wb').write(b'12345'); open(os.path.join(d, 'g'), 'wb').write(b'12')
        os.symlink(os.path.join(d, 'g'), os.path.join(d, 'link'))
        self.assertEqual(R.tree_bytes(d), 7)


if __name__ == '__main__':
    unittest.main()

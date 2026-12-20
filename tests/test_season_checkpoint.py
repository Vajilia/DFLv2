"""The season checkpoint and isolated restore (tools/season_checkpoint.py).

The logic tests use the small real fixture of tests/test_recovery_set.py (real engine and builder, 13 events, a daemon in virtual time) and then WRITE the two completion records by hand
(the private season_completion.json and the public status's season_state), because that fixture is not a whole season. They show what the tool refuses, what it records and what its restore
proves; they are not evidence about a real finished season. That evidence is a run of the same tool on a disposable store that the real daemon code carried to completion (see the handoff notes).
Nothing here touches a production directory."""
import json
import os
import shutil
import stat
import subprocess
import sys
import threading
import unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
sys.path.insert(0, os.path.join(ROOT, 'tests'))
import fcntl
import season_checkpoint as CP
from dflsite import owner_review as OR
from test_recovery_set import Fixture


def wj(path, obj):
    with open(path, 'w') as f:
        json.dump(obj, f)


def wt(path, text=''):
    with open(path, 'w') as f:
        f.write(text)


def rj(path):
    with open(path) as f:
        return json.load(f)


def make_terminal(root, public, extra_notes=2):
    store = os.path.join(root, 'store')
    wj(os.path.join(store, 'season_completion.json'), {'format': 'dfl-season-completion', 'format_version': 1, 'season': 1, 'state': 'complete', 'pending': [], 'count': 0, 'complete_wall': 1.0})
    p = os.path.join(public, 'status.json')
    st = rj(p)
    st['season_state'] = 'complete'
    st['export']['ok'] = True
    wj(p, st)
    r = OR.Review(store, None, run='dfl:1')
    for i in range(extra_notes):
        r.save({'v': 1, 'run': 'dfl:1', 'gid': 'S001-g1', 'play': None, 'pos': 1.5 + i, 'mode': 'final', 'surface': '2d', 'id': 'mark-%07d' % (i + 1)}, 'idea', 'note %d' % i)


class Checkpoint(Fixture):
    def setUp(self):
        super().setUp()
        self.cp = os.path.join(self.w, 'cp')
        self.dest = os.path.join(self.w, 'restored')

    def make(self, **kw):
        return CP.create(self.root, self.public, self.cp, **kw)

    def terminal(self):
        make_terminal(self.root, self.public)

    # ---- what create refuses -------------------------------------------------------------------------------------------------------------------------------
    def test_refuses_a_season_that_is_not_complete_and_writes_nothing(self):
        r = self.make()
        self.assertFalse(r['ok'])
        self.assertEqual(r['stage'], 'preconditions')
        self.assertTrue(any('completion' in p for p in r['problems']), r)
        self.assertFalse(os.path.exists(self.cp) or os.path.exists(self.cp + '.partial'))

    def test_a_private_record_alone_is_not_enough_the_public_status_must_agree(self):
        self.terminal()
        p = os.path.join(self.public, 'status.json')
        st = rj(p)
        st['season_state'] = 'finishing'
        wj(p, st)
        r = self.make()
        self.assertFalse(r['ok'])
        self.assertTrue(any('public status' in x for x in r['problems']), r)

    def test_refuses_a_running_daemon_a_successor_a_hold_a_trip_and_credentials(self):
        self.terminal()
        store = os.path.join(self.root, 'store')
        fd = os.open(os.path.join(store, 'daemon.lock'), os.O_CREAT | os.O_RDWR)
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            os.makedirs(os.path.join(store, 'seasons', 's002'))
            wj(os.path.join(store, 'carry.json'), {})
            wj(os.path.join(store, 'handover_hold.json'), {})
            guard = os.path.join(self.w, 'guard')
            os.makedirs(guard)
            wt(os.path.join(guard, 'TRIPPED'))
            os.makedirs(os.path.join(store, 'owner_control'), exist_ok=True)
            wt(os.path.join(store, 'owner_control', 'token'), 'x')
            r = self.make(guard=guard)
        finally:
            os.close(fd)
        self.assertFalse(r['ok'])
        text = ' | '.join(r['problems'])
        for word in ('daemon is running', 'successor season is committed', 'successor season', 'hand-over hold', 'trip latch', 'credential-looking'):
            self.assertIn(word, text)
        self.assertFalse(os.path.exists(self.cp + '.partial'))

    def test_never_overwrites_an_existing_checkpoint(self):
        self.terminal()
        os.makedirs(self.cp)
        r = self.make()
        self.assertFalse(r['ok'])
        self.assertEqual(r['stage'], 'destination')

    # ---- create, verify, restore ---------------------------------------------------------------------------------------------------------------------------
    def test_create_verify_restore_and_check_all_pass_and_the_restore_is_paused_and_started_nothing(self):
        self.terminal()
        ev = os.path.join(self.w, 'ev')
        os.makedirs(ev)
        wt(os.path.join(ev, 'heartbeat.log'), 'ok\n')
        r = self.make(evidence=ev)
        self.assertTrue(r['ok'], r)
        self.assertEqual(r['notes']['lines'], 2)
        self.assertTrue(CP.verify(self.cp, deep=True)['ok'])
        res = CP.restore(self.cp, self.dest)
        self.assertTrue(res['ok'], res)
        self.assertTrue(all(c['ok'] for c in res['checks']), res['checks'])
        names = ' '.join(c['name'] for c in res['checks'])
        for word in ('bytes: public', 'bytes: store', 'league digest', 'hard links', 'credential', 'no service', 'position', 'completion', 'no successor', 'histories', 'review notes', 'paused on purpose'):
            self.assertIn(word, names)
        pause = os.path.join(self.dest, 'root', 'store', 'PAUSE')
        self.assertTrue(os.path.isfile(pause) and os.path.getsize(pause) == 0)
        rec = rj(os.path.join(self.dest, 'RESTORE_RECORD.json'))
        self.assertEqual(rec['started'], [])
        self.assertGreater(rec['measured']['files'], 10)
        # the independent check can be run again, later, on its own, and still agrees (RESTORE_RECORD.json is outside the three trees it reads)
        again = CP.check(self.dest, self.cp, expect_pause=True)
        self.assertTrue(all(c['ok'] for c in again), again)
        # nothing the restore wrote shares an inode with the checkpoint or the original
        for top in ('public', os.path.join('root', 'store'), os.path.join('root', 'league')):
            for d, _, fs in os.walk(os.path.join(self.dest, top)):
                for n in fs:
                    self.assertEqual(os.lstat(os.path.join(d, n)).st_nlink, 1, os.path.join(d, n))

    def test_the_tool_that_wrote_the_checkpoint_is_not_what_proves_the_restore_a_changed_byte_is_found(self):
        self.terminal()
        self.assertTrue(self.make()['ok'])
        self.assertTrue(CP.restore(self.cp, self.dest)['ok'])
        victim = next(p for _, p in CP.walk(os.path.join(self.dest, 'public', 'releases')))
        os.chmod(victim, stat.S_IRUSR | stat.S_IWUSR)
        with open(victim, 'ab') as f:
            f.write(b' ')
        bad = [c for c in CP.check(self.dest, self.cp, expect_pause=True) if not c['ok']]
        self.assertTrue(any('bytes: public' in c['name'] for c in bad), bad)

    def test_a_credential_a_hard_link_a_running_service_or_a_successor_in_the_restored_tree_is_found(self):
        self.terminal()
        self.assertTrue(self.make()['ok'])
        self.assertTrue(CP.restore(self.cp, self.dest)['ok'])
        store = os.path.join(self.dest, 'root', 'store')
        wt(os.path.join(store, 'token'), 'x')
        a = next(p for _, p in CP.walk(os.path.join(self.dest, 'public', 'releases')))
        os.link(a, os.path.join(self.w, 'elsewhere'))
        wt(os.path.join(store, 'daemon.pid'), '1')
        wj(os.path.join(store, 'carry.json'), {})
        bad = ' | '.join(c['name'] for c in CP.check(self.dest, self.cp, expect_pause=True) if not c['ok'])
        for word in ('credential', 'hard links', 'no service', 'no successor', 'bytes: store'):
            self.assertIn(word, bad)

    def test_a_tampered_checkpoint_is_refused_before_anything_is_written(self):
        self.terminal()
        self.assertTrue(self.make()['ok'])
        notes = os.path.join(self.cp, 'set', 'store', 'files', 'owner_control', 'review', 'notes.jsonl')
        os.chmod(notes, 0o644)
        with open(notes, 'ab') as f:
            f.write(b'\n')
        res = CP.restore(self.cp, self.dest)
        self.assertFalse(res['ok'])
        self.assertEqual(res['stage'], 'verify checkpoint')
        self.assertFalse(os.path.exists(self.dest) or os.path.exists(self.dest + '.restoring'))

    def test_restore_into_a_folder_that_is_not_empty_is_refused(self):
        self.terminal()
        self.assertTrue(self.make()['ok'])
        os.makedirs(self.dest)
        wt(os.path.join(self.dest, 'x'), 'x')
        res = CP.restore(self.cp, self.dest)
        self.assertFalse(res['ok'])

    def test_a_restored_store_stays_paused_the_clock_does_not_resume_by_itself(self):
        """The paused clock record plus the empty PAUSE file the restore adds: a daemon started on the restored tree finds the pause wanted and does not run the clock."""
        from dflsite import season as S, broadcast as B
        self.terminal()
        B.FSYNC = False
        self.bc.clock.pause(5000.0 + 4000)                              # the checkpoint is taken while the clock is paused
        self.assertEqual(self.bc.clock.state()['state'], 'paused')
        self.assertTrue(self.make()['ok'])
        self.assertTrue(CP.restore(self.cp, self.dest)['ok'])
        bc = S.SeasonBroadcaster(os.path.join(self.dest, 'root', 'store'), os.path.join(self.dest, 'public'), guard_publication=False)
        pos0 = bc.clock.position(5000.0 + 4000)
        for t in range(4020, 8000, 20):
            bc.tick(5000.0 + t)
        self.assertEqual(bc.clock.state()['state'], 'paused')
        self.assertEqual(bc.clock.position(5000.0 + 8000), pos0)
        os.unlink(os.path.join(self.dest, 'root', 'store', 'PAUSE'))             # only an operator's explicit act resumes it
        bc.tick(5000.0 + 8020)
        self.assertEqual(bc.clock.state()['state'], 'running')

    def test_the_restored_layout_is_one_the_daemon_accepts(self):
        import broadcast_run as BR
        self.terminal()
        self.assertTrue(self.make()['ok'])
        self.assertTrue(CP.restore(self.cp, self.dest)['ok'])
        BR.check_public(os.path.join(self.dest, 'root'), os.path.join(self.dest, 'public'))      # raises SystemExit when the public folder is inside the root
        self.assertFalse(os.path.exists(os.path.join(self.dest, 'root', 'public')))

    def test_the_token_default_is_outside_the_store(self):
        import owner_control as OCT
        self.assertEqual(OCT.default_token_file('/x/root'), '/x/root/owner_control.token')


if __name__ == '__main__':
    unittest.main()

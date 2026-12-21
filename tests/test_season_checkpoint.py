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
import textwrap
import time
from unittest import mock
import season_checkpoint as CP
from dflsite import owner_review as OR, owner_control as OCT, season as SE, broadcast as BC
from test_recovery_set import Fixture


def wj(path, obj):
    with open(path, 'w') as f:
        json.dump(obj, f)


def wt(path, text=''):
    with open(path, 'w') as f:
        f.write(text)


def OCT_token(root):
    return os.path.join(root, 'owner_control.token')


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
    """Most tests patch the two whole-season checks (consistency, game reconciliation): the small fixture is 13 events of a season, never a finished one. Those checks have their own tests below."""
    PATCH = True

    def setUp(self):
        super().setUp()
        self.addCleanup(self.free_the_folder)                                   # each test makes whole copies (source, checkpoint, restore): free them at once, or a full run needs more disk than a small host has
        import backup_space as BS
        room = BS.preflight_copies([self.root, self.public], self.w, copies=4)        # source, checkpoint, restore and a verify copy may exist together: refuse before copying, never half way
        self.assertTrue(room['ok'], 'not enough disk or inodes for this test: %s' % room['problems'])
        self.cp = os.path.join(self.w, 'cp')
        self.dest = os.path.join(self.w, 'restored')
        self.guard = os.path.join(self.w, 'guard')
        os.makedirs(self.guard)
        self.beat()
        if self.PATCH:
            for target, rv in ((CP, 'consistency'), (CP, 'game_problems')):
                m = mock.patch.object(target, rv, return_value=[])
                m.start()
                self.addCleanup(m.stop)

    def free_the_folder(self):
        def fix(func, path, exc):
            try:
                os.chmod(os.path.dirname(path), 0o700)
                os.chmod(path, 0o700)
                func(path)
            except OSError:
                pass
        shutil.rmtree(self.w, onerror=fix)

    def beat(self, at=None):
        wj(os.path.join(self.guard, 'heartbeat'), {'at': time.time() if at is None else at, 'pid': 1, 'progress_at': 1, 'root': os.path.realpath(self.root), 'public': os.path.realpath(self.public)})

    def bind(self, guard):
        """What the daemon writes at launch (tools/broadcast_run.py write_binding): the monitor folder it obeyed, or None when launched unguarded."""
        wj(os.path.join(self.root, 'store', 'guard_binding.json'), {'guard': os.path.realpath(guard) if guard else None, 'root': os.path.realpath(self.root), 'public': os.path.realpath(self.public), 'bound_at': 1.0, 'pid': 1})

    def make(self, **kw):
        if 'guard' not in kw and 'no_guard' not in kw:
            kw['guard'] = self.guard
        return CP.create(self.root, self.public, self.cp, **kw)

    def terminal(self):
        make_terminal(self.root, self.public)
        self.bind(self.guard)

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
            guard = self.guard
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
        r = CP.restore(self.cp, self.dest)
        self.assertTrue(r['ok'], r)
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


    # ---- the guard ------------------------------------------------------------------------------------------------------------------------------------------
    def test_a_guarded_checkpoint_needs_the_configured_guard_and_refuses_a_wrong_one(self):
        self.terminal()
        r = CP.create(self.root, self.public, self.cp)                                   # omitted
        self.assertFalse(r['ok'])
        self.assertTrue(any('no monitor folder was given' in x for x in r['problems']), r)
        r = self.make(guard=os.path.join(self.w, 'nowhere'))                              # missing / unreadable
        self.assertTrue(any('missing or not readable' in x for x in r['problems']), r)
        inside = os.path.join(self.root, 'store', 'g')                                    # inside the private root
        os.makedirs(inside)
        wj(os.path.join(inside, 'heartbeat'), {'at': time.time()})
        self.assertTrue(any('inside' in x for x in self.make(guard=inside)['problems']))
        empty = os.path.join(self.w, 'empty')                                             # unrelated: not a monitor's folder
        os.makedirs(empty)
        self.assertTrue(any('no readable heartbeat' in x for x in self.make(guard=empty)['problems']))
        self.beat(at=0.5)                                                                 # a folder that last beat before this season completed (complete_wall is 1.0)
        self.assertTrue(any('older than this season' in x for x in self.make()['problems']))
        self.beat()
        self.assertTrue(any('--no-guard is refused' in x for x in self.make(no_guard=True)['problems']))     # this root's daemon WAS launched with a monitor folder
        self.bind(None)                                                                   # an explicitly unguarded fixture: the daemon says it had none
        self.assertTrue(self.make(no_guard=True)['ok'])                                   # saying plainly there was none is allowed
        self.assertTrue(rj(os.path.join(self.cp, 'CHECKPOINT.json'))['terminal']['unguarded'])
        self.assertFalse(os.path.exists(self.cp + '.partial'))

    def test_a_healthy_monitor_folder_of_another_run_cannot_stand_in_for_the_latched_one(self):
        self.terminal()
        gb = os.path.join(self.w, 'guardB')                                              # run B: its own root and public, its monitor healthy and beating NOW
        os.makedirs(gb)
        wj(os.path.join(gb, 'heartbeat'), {'at': time.time() + 50, 'pid': 2, 'progress_at': 1, 'root': os.path.join(self.w, 'rootB'), 'public': os.path.join(self.w, 'pubB')})
        wt(os.path.join(self.guard, 'TRIPPED'))                                          # run A's monitor tripped (and A's heartbeat is older than B's)
        r = self.make(guard=gb)
        self.assertFalse(r['ok'])
        self.assertTrue(any('was launched with monitor folder' in x for x in r['problems']), r)
        self.assertTrue(any('not this root and public folder' in x for x in r['problems']), r)
        r = self.make(no_guard=True)                                                      # nor may the caller say there was none
        self.assertTrue(any('--no-guard is refused' in x for x in r['problems']), r)
        r = self.make()                                                                   # A's own folder is the right one and it is latched
        self.assertTrue(any('trip latch' in x for x in r['problems']), r)
        self.assertFalse(os.path.exists(self.cp) or os.path.exists(self.cp + '.partial'))

    def test_a_forged_binding_for_the_wrong_root_or_folder_and_a_missing_one_are_refused(self):
        self.terminal()
        other = os.path.join(self.w, 'other')
        os.makedirs(other)
        wj(os.path.join(other, 'heartbeat'), {'at': time.time(), 'pid': 3, 'progress_at': 1, 'root': os.path.realpath(self.root), 'public': os.path.realpath(self.public)})
        self.assertTrue(any('was launched with monitor folder' in x for x in self.make(guard=other)['problems']))      # a heartbeat that copies the right root is still the wrong folder
        wj(os.path.join(self.root, 'store', 'guard_binding.json'), {'guard': os.path.realpath(self.guard), 'root': os.path.join(self.w, 'elsewhere'), 'public': os.path.realpath(self.public)})
        self.assertTrue(any('launch record is for' in x for x in self.make()['problems']))
        os.unlink(os.path.join(self.root, 'store', 'guard_binding.json'))
        self.assertTrue(any('no launch record' in x for x in self.make()['problems']))

    def test_guard_and_no_guard_together_are_refused(self):
        self.terminal()
        r = self.make(guard=self.guard, no_guard=True)
        self.assertFalse(r['ok'])

    # ---- the whole-season checks, unpatched ---------------------------------------------------------------------------------------------------------------------
    def test_consistency_refuses_a_running_clock_and_an_unfinished_season_on_the_real_fixture(self):
        self.terminal()
        mock.patch.stopall()
        problems = CP.consistency(os.path.join(self.root, 'store'), self.public)
        text = ' | '.join(problems)
        self.assertIn('not paused', text)
        self.assertIn('not complete', text)                                                # 13 of 47 events built: the season has no end yet

    def test_a_stale_complete_record_does_not_hide_a_missing_due_file(self):
        """A fake view stands in for the whole season: one due reveal, public or not. The records say complete either way."""
        self.terminal()
        mock.patch.stopall()
        store = os.path.join(self.root, 'store')
        clock = rj(os.path.join(store, 'clock.json'))
        wj(os.path.join(store, 'clock.json'), dict(clock, state='paused', anchor_pos=500.0))
        plan = rj(os.path.join(store, 'plan.json'))
        wj(os.path.join(store, 'season_completion.json'), {'state': 'complete', 'season': plan['season'], 'pending': []})
        sched = rj(os.path.join(self.public, 'broadcast', 'schedule.json'))
        want = os.path.join(self.public, 'honors-last-part.json')
        wt(want, '{}')
        view = mock.Mock(end_s=400.0, reveals=[{'at_s': 100.0, 'dst': 'honors-last-part.json', 'data': '{}'}])
        with mock.patch.object(SE, 'materialize', return_value=view):
            ok = [x for x in CP.consistency(store, self.public) if 'reveals due' in x or 'clock stands' in x]
            self.assertEqual(ok, [])
            os.unlink(want)                                                                # the LAST honors part goes missing, every record still says complete
            bad = CP.consistency(store, self.public)
            self.assertTrue(any('1 reveals due' in x and 'honors-last-part.json' in x for x in bad), bad)
            wt(want, '{"altered": 1}')                                                     # or its bytes differ from the planned bytes
            self.assertTrue(any('differ' in x for x in CP.consistency(store, self.public)))
            wt(want, '{}')
        wj(os.path.join(store, 'clock.json'), dict(clock, state='paused', anchor_pos=300.0))   # a paused clock short of the season's end
        with mock.patch.object(SE, 'materialize', return_value=view):
            self.assertTrue(any('before the season' in x for x in CP.consistency(store, self.public)))
        wj(os.path.join(store, 'season_completion.json'), {'state': 'complete', 'season': plan['season'] + 1, 'pending': []})
        with mock.patch.object(SE, 'materialize', return_value=view):
            self.assertTrue(any('season' in x and 'plan on air' in x for x in CP.consistency(store, self.public)))
        self.assertIsNotNone(sched)

    def test_game_reconciliation_names_duplicates_missing_and_extra(self):
        mock.patch.stopall()
        base = {'scheduled': 3, 'scheduled_duplicates': [], 'replay_index_entries': 3, 'replay_unique_ids': 3, 'replay_duplicate_ids': [], 'replay_payload_files': 3, 'replay_indexed_but_missing': [],
                'replay_payload_not_indexed': [], 'ended_live_directories': 3, 'scheduled_without_ended_live': [], 'ended_live_not_scheduled': [], 'scheduled_without_replay': [], 'replay_not_scheduled': []}
        self.assertEqual(CP.game_problems({'games': base}), [])
        for key, val in (('replay_duplicate_ids', ['S001/x']), ('replay_indexed_but_missing', ['a.json']), ('replay_payload_not_indexed', ['b.json']), ('ended_live_not_scheduled', ['S001-z'])):
            self.assertIn(key, CP.game_problems({'games': dict(base, **{key: val})})[0])
        self.assertIn('counts disagree', CP.game_problems({'games': dict(base, replay_payload_files=4)})[0])

    def test_histories_separates_the_replay_index_from_game_payloads(self):
        h = CP.histories(self.public)
        g = h['games']
        self.assertEqual(g['replay_payload_files'], len(os.listdir(os.path.join(self.public, 'broadcast', 'replays'))) - 1)   # index.json is not a game
        self.assertEqual(g['replay_index_entries'], g['replay_unique_ids'])
        self.assertEqual((g['replay_indexed_but_missing'], g['replay_payload_not_indexed'], g['replay_duplicate_ids']), ([], [], []))

    # ---- races ---------------------------------------------------------------------------------------------------------------------------------------------------
    def test_a_daemon_cannot_start_during_the_snapshot_and_a_note_saved_during_it_is_accounted_for(self):
        self.terminal()
        seen = {}

        def hook(event, **info):
            if event == 'after_public':
                fd = os.open(os.path.join(self.root, 'store', 'daemon.lock'), os.O_RDWR)          # the daemon's own acquisition (broadcast_run.py): refused while the snapshot is taken
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    seen['daemon_started'] = True
                except BlockingIOError:
                    seen['daemon_started'] = False
                finally:
                    os.close(fd)
            if event == 'after_store':                                                             # the owner saves a note AFTER the store was cut
                OR.Review(os.path.join(self.root, 'store'), None, run='dfl:1').save({'v': 1, 'run': 'dfl:1', 'gid': 'S001-g1', 'play': None, 'pos': 9.0, 'mode': 'final', 'surface': '2d', 'id': 'mark-0000099'}, 'idea', 'late')
        r = self.make(hook=hook)
        self.assertTrue(r['ok'], r)
        self.assertFalse(seen['daemon_started'])
        self.assertEqual(r['notes']['lines'], 2)                                                  # the cut has the two notes
        self.assertEqual(r['notes_saved_after_the_cut'], 1)                                        # the source has a third, reported
        res = CP.restore(self.cp, self.dest)
        self.assertTrue(res['ok'], res)                                                            # and the restore agrees with the cut, not with the later source
        self.assertEqual(len(OR.Review(os.path.join(self.dest, 'root', 'store'), None, run='dfl:1').list()), 2)
        self.assertEqual(len(OR.Review(os.path.join(self.root, 'store'), None, run='dfl:1').list()), 3)

    def test_a_note_saved_before_the_store_is_cut_is_in_the_checkpoint(self):
        self.terminal()

        def hook(event, **info):
            if event == 'after_public':
                OR.Review(os.path.join(self.root, 'store'), None, run='dfl:1').save({'v': 1, 'run': 'dfl:1', 'gid': 'S001-g1', 'play': None, 'pos': 9.0, 'mode': 'final', 'surface': '2d', 'id': 'mark-0000098'}, 'idea', 'in time')
        r = self.make(hook=hook)
        self.assertTrue(r['ok'], r)
        self.assertEqual((r['notes']['lines'], r['notes_saved_after_the_cut']), (3, 0))
        self.assertTrue(CP.verify(self.cp, deep=True)['ok'])

    def test_a_create_killed_midway_leaves_no_acceptable_checkpoint_and_the_source_untouched(self):
        self.terminal()
        before = CP.tree_digests(os.path.join(self.root, 'store'), skip=('daemon.lock',))
        pubbefore = CP.tree_digests(self.public)
        code = textwrap.dedent("""
            import os, signal, sys
            from unittest import mock
            sys.path.insert(0, %r); sys.path.insert(0, %r)
            import season_checkpoint as CP
            def hook(event, **kw):
                if event == 'after_store':
                    os.kill(os.getpid(), signal.SIGKILL)
            with mock.patch.object(CP, 'consistency', return_value=[]), mock.patch.object(CP, 'game_problems', return_value=[]):
                CP.create(%r, %r, %r, guard=%r, hook=hook)
        """) % (os.path.join(ROOT, 'src'), os.path.join(ROOT, 'tools'), self.root, self.public, self.cp, self.guard)
        p = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
        self.assertEqual(p.returncode, -9)
        self.assertFalse(os.path.exists(self.cp))
        self.assertTrue(os.path.isdir(self.cp + '.partial'))
        self.assertFalse(CP.verify(self.cp)['ok'])
        self.assertFalse(CP.verify(self.cp + '.partial')['ok'])
        res = CP.restore(self.cp, self.dest)
        self.assertFalse(res['ok'])
        self.assertFalse(os.path.exists(self.dest))
        self.assertEqual(CP.tree_digests(os.path.join(self.root, 'store'), skip=('daemon.lock',)), before)       # the source is as it was
        self.assertEqual(CP.tree_digests(self.public), pubbefore)
        r = self.make()                                                                                           # a new create refuses to build on the leftover, and says why
        self.assertFalse(r['ok'])
        self.assertEqual(r['stage'], 'destination')
        shutil.rmtree(self.cp + '.partial')                                                                       # the operator removes it; a fresh create then succeeds
        self.assertTrue(self.make()['ok'])

    # ---- restored notes, a correction chain, an operator pause and fresh credentials ----------------------------------------------------------------------------
    def test_restored_notes_keep_ids_positions_text_and_the_correction_chain_and_a_retry_adds_nothing(self):
        self.terminal()
        rev = OR.Review(os.path.join(self.root, 'store'), None, run='dfl:1')
        rev.save({'v': 1, 'run': 'dfl:1', 'gid': 'S001-g1', 'play': 4, 'pos': 123.456, 'mode': 'held', 'surface': '3d', 'id': 'mark-0000003'}, 'wrong', 'the pass looked wrong', None)
        rev.save({'v': 1, 'run': 'dfl:1', 'gid': 'S001-g1', 'play': 4, 'pos': 123.456, 'mode': 'held', 'surface': '3d', 'id': 'mark-0000004'}, 'other', 'actually it was fine', 'mark-0000003')
        want = rev.list()
        self.assertTrue(self.make()['ok'])
        self.assertTrue(CP.restore(self.cp, self.dest)['ok'])
        got = OR.Review(os.path.join(self.dest, 'root', 'store'), None, run='dfl:1')
        self.assertEqual(got.list(), want)
        self.assertEqual([(n['mark']['id'], n['mark']['pos'], n['text'], n.get('corrects')) for n in got.list()[-2:]],
                         [('mark-0000003', 123.456, 'the pass looked wrong', None), ('mark-0000004', 123.456, 'actually it was fine', 'mark-0000003')])
        lines = len(got.list())
        again = got.save({'v': 1, 'run': 'dfl:1', 'gid': 'S001-g1', 'play': 4, 'pos': 123.456, 'mode': 'held', 'surface': '3d', 'id': 'mark-0000003'}, 'wrong', 'the pass looked wrong', None)
        self.assertEqual(again['result'], 'duplicate')
        self.assertEqual(len(got.list()), lines)

    def test_a_restored_operator_pause_is_not_the_owners_and_credentials_are_fresh(self):
        self.terminal()
        store = os.path.join(self.root, 'store')
        wt(os.path.join(store, 'PAUSE'))
        self.assertTrue(self.make()['ok'])
        self.assertFalse(any('token' in rel for rel, _ in CP.walk(os.path.join(self.dest))) if os.path.exists(self.dest) else False)
        self.assertTrue(CP.restore(self.cp, self.dest)['ok'])
        root = os.path.join(self.dest, 'root')
        self.assertFalse(os.path.exists(OCT_token(root)))
        os.makedirs(os.path.join(self.dest, 'g2'))
        wj(os.path.join(self.dest, 'g2', 'heartbeat'), {'at': time.time()})
        oc = OCT.OwnerControl(os.path.join(root, 'store'), os.path.join(self.dest, 'public'), guard=os.path.join(self.dest, 'g2'))
        st = oc.status()
        self.assertFalse(st['can_resume'])
        self.assertIn('not made here', st['cannot_resume_because'])
        with self.assertRaises(OCT.Refused):
            oc.resume(st['seq'])
        # fresh credentials: init on the restored root makes a new token, different from the source's
        subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'tools', 'owner_control.py'), 'init', '--root', self.root], check=True, capture_output=True)
        subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'tools', 'owner_control.py'), 'init', '--root', root], check=True, capture_output=True)
        with open(OCT_token(self.root)) as a, open(OCT_token(root)) as b:
            self.assertNotEqual(a.read(), b.read())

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

"""The broadcast recovery set (tools/recovery_set.py): league backup + private store + public folder, taken and restored as a unit.

Uses the real engine and the real builder for 13 events (offseason, week 1: 24 games) once, in a temporary folder (about a minute and a half), then copies it for each test.
The daemon runs in virtual time on the real store. Nothing touches a production directory.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import public_backup as PBK
import recovery_set as RS
import rootlock as RL
from dflsite import broadcast as B, season as S

BUILD = os.path.join(ROOT, 'tools', 'broadcast_build.py')
T0 = 5000.0


def sh(*a, check=True):
    p = subprocess.run([sys.executable, BUILD] + list(a), capture_output=True, text=True)
    if check and p.returncode:
        raise AssertionError(p.stderr[-800:] or p.stdout[-800:])
    return p


def digest(league):
    return json.loads(subprocess.run([sys.executable, os.path.join(ROOT, 'tools/league_store.py'), 'digest', league], capture_output=True, text=True, check=True).stdout)


def publish(root, public, upto, start=0, state_dir=None):
    B.FSYNC = False
    bc = S.SeasonBroadcaster(os.path.join(root, 'store'), public, guard_publication=False)
    if bc.clock.state() is None:
        bc.clock.start(T0, 0.0, B.LEASE_S)
    for t in range(start, upto, 20):
        bc.tick(T0 + t)
    return bc


class Fixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.template = os.path.join(cls.tmp.name, 'template')
        sh('init', '--root', os.path.join(cls.template, 'root'), '--seed', '4242')
        sh('step', '--root', os.path.join(cls.template, 'root'), '--events', '13')
        cls.pub_template = os.path.join(cls.template, 'public')

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.w = tempfile.mkdtemp(dir=self.tmp.name)
        self.root = os.path.join(self.w, 'root')
        self.public = os.path.join(self.w, 'public')
        shutil.copytree(os.path.join(self.template, 'root'), self.root)
        self.bc = publish(self.root, self.public, 4000)               # virtual: the daemon publishes what is built
        self.assertTrue(os.path.exists(os.path.join(self.public, 'latest.json')))

    def set_path(self, name='set'):
        return os.path.join(self.w, name)


class Set(Fixture):
    def test_create_verify_restore_and_carry_on(self):
        res = RS.create(self.root, self.public, self.set_path(), fsync=False)
        self.assertTrue(res['ok'])
        self.assertEqual(res['league']['events'], 13)
        self.assertEqual(res['store']['built_events'], 13)
        self.assertGreaterEqual(res['public']['public_events'], 1)
        v = RS.verify(self.set_path())
        self.assertTrue(v['ok'], v['problems'])
        # the builder fires event 14 in the ORIGINAL; the restored copy must reach the same league state when it does the same (determinism across the restore)
        out = os.path.join(self.w, 'restored')
        control_pub = os.path.join(self.w, 'control_public')
        shutil.copytree(self.public, control_pub)                            # the uninterrupted control: the original public folder, kept
        cut_tree = PBK_tree(self.public)
        shutil.move(self.root, os.path.join(self.w, 'original'))           # the original is no longer where it was
        shutil.rmtree(self.public)
        rr = RS.restore(self.set_path(), out, fsync=False)
        self.assertTrue(rr['ok'], rr)
        for rel in ('league/league.db', 'league/league.db.archive', 'league/ctl/events.jsonl', 'store/builds.json', 'public/latest.json'):
            self.assertTrue(os.path.exists(os.path.join(out, rel)), rel)
        # immediately after the restore the public folder is byte-for-byte the folder that was captured, the transaction pointer included
        before = PBK_tree(os.path.join(out, 'public'))
        self.assertEqual(before, cut_tree)
        ptr_rel = 'transactions/latest.json'
        ptr_before = PBK_json(os.path.join(out, 'public', ptr_rel))
        self.assertEqual(ptr_before['kind'], 'pointer')
        st = json.loads(sh('status', '--root', out).stdout)
        self.assertEqual((st['events_built'], st['games_built']), (13, 24))
        sh('step', '--root', out, '--events', '1')                                   # the builder carries on from the restored set
        sh('step', '--root', os.path.join(self.w, 'original'), '--events', '1')
        a, b = digest(os.path.join(out, 'league/league.db')), digest(os.path.join(self.w, 'original/league/league.db'))
        self.assertEqual(a, b)
        self.assertEqual(a['events'], 14)
        # the daemon carries on from the restored store and public folder, and the control daemon from the original: both do the same ticks
        for store, pub in ((os.path.join(out, 'store'), os.path.join(out, 'public')), (os.path.join(self.w, 'original/store'), control_pub)):
            bc = S.SeasonBroadcaster(store, pub, guard_publication=False)
            for t in range(4020, 60000, 20):
                bc.tick(T0 + t)
        after, control = PBK_tree(os.path.join(out, 'public')), PBK_tree(control_pub)
        # 1. the files that changed since the restore are the pointers and live files only (exact names); every immutable file (releases, transactions, stats releases) keeps its bytes
        pointers = {'latest.json', 'stats/latest.json', 'transactions/latest.json', 'status.json', 'broadcast/schedule.json', 'broadcast/clock.json'}
        changed = {k for k, h in before.items() if after.get(k) != h}
        for k in changed:
            self.assertTrue(k in pointers or k.endswith('index.json') or '/live/' in k, 'a published file changed after the restore: ' + k)
        # 2. the restored folder and the uninterrupted control end in the same state, file for file, event 14 and its transaction included
        self.assertEqual(sorted(after), sorted(control))
        differ = sorted(k for k in after if after[k] != control[k])
        # the only difference: the wall-clock `generated_at` the publisher stamps on the release it publishes (and the manifest digest that covers it)
        rel14 = [k for k in after if k.startswith('releases/e00014-') and k.endswith('/manifest.json')]
        self.assertEqual(len(rel14), 1)
        self.assertEqual(differ, sorted(['latest.json'] + rel14), differ)

        def jl(path):
            with open(path) as f:
                return json.load(f)

        def plain(path, drop):
            d = jl(path)
            for k in drop:
                d.pop(k)
            return d
        for k, drop in (('latest.json', ('generated_at', 'manifest_sha256')), (rel14[0], ('generated_at',))):
            self.assertEqual(plain(os.path.join(out, 'public', k), drop), plain(os.path.join(control_pub, k), drop), k)
        # 3. the transaction pointer: before the restore point at the event-11 release, after carry-on at exactly what the control points at (a legitimate advance), and that release exists
        ptr_after = jl(os.path.join(out, 'public', ptr_rel))
        self.assertEqual(ptr_after, jl(os.path.join(control_pub, ptr_rel)))
        self.assertEqual((ptr_before['feed_events'], ptr_after['feed_events']), (11, 14))
        self.assertNotEqual(ptr_before['release'], ptr_after['release'])
        self.assertTrue(any(('/%s/' % ptr_after['release']) in '/' + k for k in after), 'the release the pointer names is published')
        self.assertTrue(all(h == after[k] for k, h in before.items() if k not in changed))
        self.assertEqual(PBK.CLOSURE['public'](PBK.Tree(os.path.join(out, 'public'))), [])
        self.assertEqual(jl(os.path.join(out, 'public/latest.json'))['release'][:6], 'e00014', 'the event built after the restore is published by the restored daemon')

    def test_the_capture_order_is_public_then_store_then_league(self):
        """What the code does (and what docs/PUBLIC_BACKUP.md says): public folder, private store, league; each is complete before the next one starts."""
        seen = []
        part = self.set_path() + '.partial'

        def hook(event, **info):
            seen.append((event, tuple(sorted(d for d in ('public', 'store', 'league') if os.path.isdir(os.path.join(part, d))))))
        res = RS.create(self.root, self.public, self.set_path(), fsync=False, hook=hook)
        self.assertEqual(seen, [('start', ()), ('after_public', ('public',)), ('after_store', ('public', 'store')), ('after_league', ('league', 'public', 'store')),
                                ('before_commit', ('league', 'public', 'store'))])
        desc = json.load(open(os.path.join(self.set_path(), RS.DESCRIPTOR)))
        self.assertEqual(desc['order'], ['public', 'store', 'league'])
        t = {c: json.load(open(os.path.join(self.set_path(), c, PBK.MANIFEST if c != 'league' else 'BACKUP_MANIFEST.json'))) for c in ('public', 'store', 'league')}
        self.assertLessEqual(t['public']['snapshot']['finished'], t['store']['snapshot']['finished'])

    def test_a_stale_set_partial_is_quarantined_and_the_retry_succeeds(self):
        def hook(event, **info):
            if event == 'after_store':
                raise RuntimeError('killed')
        with self.assertRaises(RuntimeError):
            RS.create(self.root, self.public, self.set_path(), fsync=False, hook=hook)
        part = self.set_path() + '.partial'
        self.assertTrue(os.path.isdir(part))
        with self.assertRaises(RS.Failed) as c:
            RS.create(self.root, self.public, self.set_path(), fsync=False)
        self.assertIn('quarantine', str(c.exception))
        want = PBK_tree(part)
        res = RS.quarantine(part)
        self.assertTrue(res['ok'], res)
        got = PBK_tree(res['quarantined'])
        got.pop('QUARANTINE_NOTE.json')
        self.assertEqual(got, want)
        again = RS.create(self.root, self.public, self.set_path(), fsync=False)
        self.assertTrue(again['ok'])
        self.assertTrue(RS.verify(self.set_path())['ok'])
        self.assertTrue(os.path.isdir(res['quarantined']))

    def test_simultaneous_attempts_on_one_set_name_cannot_touch_the_active_partial(self):
        part = self.set_path() + '.partial'
        tool = os.path.join(ROOT, 'tools', 'recovery_set.py')
        seen = {}

        def hook(event, **info):
            if event == 'after_store':
                seen['before'] = PBK_tree(part)
                seen['create'] = subprocess.run([sys.executable, tool, 'create', '--root', self.root, '--public', self.public, '--out', self.set_path()], capture_output=True, text=True)
                seen['quarantine'] = subprocess.run([sys.executable, tool, 'quarantine', part], capture_output=True, text=True)
                seen['inproc'] = RS.quarantine(part)
                seen['restore'] = subprocess.run([sys.executable, tool, 'restore', self.set_path(), self.set_path()], capture_output=True, text=True)
                seen['after'] = PBK_tree(part)
        res = RS.create(self.root, self.public, self.set_path(), fsync=False, hook=hook)
        self.assertTrue(res['ok'], res)
        for k in ('create', 'quarantine', 'restore'):
            self.assertEqual(seen[k].returncode, 1, (k, seen[k].stdout))
        self.assertIn('in progress', seen['create'].stdout)
        self.assertIn('in progress', seen['quarantine'].stdout)
        self.assertFalse(seen['inproc']['ok'])
        self.assertEqual(seen['before'], seen['after'], 'the active partial set was not touched')
        self.assertTrue(RS.verify(self.set_path())['ok'])
        self.assertFalse(os.path.exists(os.path.join(self.w, 'partial-quarantine')))

    def test_a_hand_over_written_by_the_daemon_during_the_set_is_not_builder_movement(self):
        """Found by the real-engine hand-over test (tests/test_backup_resume_real.py): the daemon writes store/carry.json, which changes the season ON AIR that
        `built_events` reports. The check that the builder did not move must look at what only the builder changes (league events, events built), not at that."""
        real = RS.built_events
        state = {'handed_over': False}

        def hook(event, **info):
            if event == 'after_public':
                state['handed_over'] = True

        def built_events(store):
            last, season = real(store)
            if state['handed_over'] and os.path.abspath(store) == os.path.join(os.path.abspath(self.root), 'store'):
                season += 1                                               # the daemon started the next season in the middle of the set
            return last, season
        RS.built_events = built_events
        self.addCleanup(setattr, RS, 'built_events', real)
        res = RS.create(self.root, self.public, self.set_path(), fsync=False, hook=hook)
        self.assertTrue(res['ok'], res)
        self.assertTrue(RS.verify(self.set_path())['ok'])

    def test_a_set_that_fails_before_the_commit_is_never_valid(self):
        def hook(event, **info):
            if event == 'after_store':
                raise RuntimeError('killed')
        with self.assertRaises(RuntimeError):
            RS.create(self.root, self.public, self.set_path(), fsync=False, hook=hook)
        self.assertFalse(os.path.exists(self.set_path()))
        self.assertFalse(RS.verify(self.set_path())['ok'])
        self.assertFalse(RS.verify(self.set_path() + '.partial')['ok'])
        self.assertFalse(RS.restore(self.set_path(), os.path.join(self.w, 'x'), fsync=False)['ok'])

    def test_damaged_or_swapped_components_are_reported(self):
        RS.create(self.root, self.public, self.set_path(), fsync=False)
        self.assertTrue(RS.verify(self.set_path())['ok'])
        victim = os.path.join(self.set_path(), 'public', 'files', 'latest.json')
        raw = open(victim, 'rb').read()
        open(victim, 'wb').write(raw + b' ')
        v = RS.verify(self.set_path())
        self.assertFalse(v['ok'])
        self.assertFalse(RS.restore(self.set_path(), os.path.join(self.w, 'x'), fsync=False)['ok'])
        self.assertFalse(os.path.exists(os.path.join(self.w, 'x')))
        open(victim, 'wb').write(raw)
        self.assertTrue(RS.verify(self.set_path())['ok'])
        # another valid public backup (taken later) swapped in: valid on its own, not the one this set recorded
        self.bc.tick(T0 + 4520)
        shutil.rmtree(os.path.join(self.set_path(), 'public'))
        PBK.create(self.public, os.path.join(self.set_path(), 'public'), 'public', fsync=False)
        v = RS.verify(self.set_path())
        self.assertFalse(v['ok'])
        self.assertIn('not the backup this set recorded', ' '.join(v['problems']))
        os.unlink(os.path.join(self.set_path(), RS.DESCRIPTOR))
        self.assertFalse(RS.verify(self.set_path())['ok'])

    def test_a_league_backup_that_is_not_the_one_recorded_is_reported(self):
        RS.create(self.root, self.public, self.set_path(), fsync=False)
        mp = os.path.join(self.set_path(), 'league', 'BACKUP_MANIFEST.json')
        m = json.load(open(mp))
        m['note'] = 'edited'
        json.dump(m, open(mp, 'w'))
        self.assertFalse(RS.verify(self.set_path())['ok'])


class BuilderExclusion(Fixture):
    """'The builder must be idle' is ENFORCED, not just checked: the builder's changing commands and the set's creation take the same exclusive lock (tools/rootlock.py)."""

    def race(self, when):
        got = {}

        def hook(event, **info):
            if event == when:
                got['step'] = sh('step', '--root', self.root, '--events', '1', check=False)
                got['status'] = sh('status', '--root', self.root, check=False)
        res = RS.create(self.root, self.public, self.set_path(), fsync=False, hook=hook)
        self.assertTrue(res['ok'], res)
        self.assertEqual(got['step'].returncode, 75, got['step'].stderr[-300:] + got['step'].stdout[-300:])
        self.assertIn('recovery set', got['step'].stderr + got['step'].stdout)
        self.assertEqual(got['status'].returncode, 0, 'a read-only command is not blocked')
        self.assertEqual(res['league']['events'], 13)
        self.assertEqual(res['store']['built_events'], 13)
        self.assertEqual(digest(os.path.join(self.root, 'league/league.db'))['events'], 13, 'the refused builder changed nothing')
        v = RS.verify(self.set_path())
        self.assertTrue(v['ok'], v['problems'])

    def test_a_builder_started_right_after_the_status_check_is_refused(self):
        self.race('start')                              # the window in which a status-only check would be stale

    def test_a_builder_started_while_the_public_folder_is_copied_is_refused(self):
        self.race('after_public')

    def test_a_builder_started_while_the_store_is_copied_is_refused(self):
        self.race('after_store')

    def test_a_builder_started_while_the_league_is_copied_is_refused(self):
        self.race('after_league')                       # after the league copy, before the set is committed

    def test_the_builder_is_free_again_once_the_set_is_done(self):
        RS.create(self.root, self.public, self.set_path(), fsync=False)
        self.assertEqual(sh('step', '--root', self.root, '--events', '1', check=False).returncode, 0)

    def test_a_running_builder_refuses_the_set_and_nothing_is_copied(self):
        p = subprocess.Popen([sys.executable, BUILD, 'step', '--root', self.root, '--events', '1'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            for _ in range(200):
                if RL.holder(self.root) or p.poll() is not None:
                    break
                time.sleep(0.05)
            self.assertIsNotNone(RL.holder(self.root), 'the builder holds the lock while it works')
            with self.assertRaises(RS.Failed) as c:
                RS.create(self.root, self.public, self.set_path(), fsync=False)
            self.assertIn('builder', str(c.exception))
            self.assertFalse(os.path.exists(self.set_path()) or os.path.exists(self.set_path() + '.partial'), 'refused before anything was written')
        finally:
            p.communicate(timeout=300)
        self.assertEqual(p.returncode, 0)
        res = RS.create(self.root, self.public, self.set_path(), fsync=False)                  # the builder is done: league 14, built 14
        self.assertTrue(res['ok'] and res['league']['events'] == 14 and res['store']['built_events'] == 14, res)

    def test_a_killed_builder_does_not_leave_the_lock_behind(self):
        code = 'import sys,time; sys.path.insert(0, %r); import rootlock as R; cm = R.hold(%r, "test"); cm.__enter__(); print("held", flush=True); time.sleep(600)' % (os.path.join(ROOT, 'tools'), self.root)
        p = subprocess.Popen([sys.executable, '-c', code], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(p.stdout.readline().strip(), 'held')
            with self.assertRaises(RS.Failed):
                RS.create(self.root, self.public, self.set_path(), fsync=False)
            p.kill()
            p.wait()
            res = RS.create(self.root, self.public, os.path.join(self.w, 'set2'), fsync=False)
            self.assertTrue(res['ok'])
        finally:
            p.kill()

    def test_every_changing_builder_command_takes_the_lock(self):
        with RL.hold(self.root, 'test'):
            for args in (['step', '--events', '1'], ['next-season'], ['continuous']):
                p = sh(*args, '--root', self.root, check=False)
                self.assertEqual(p.returncode, 75, (args, p.stderr[-200:]))
            self.assertEqual(sh('status', '--root', self.root, check=False).returncode, 0)
        self.assertEqual(digest(os.path.join(self.root, 'league/league.db'))['events'], 13)

    def test_a_league_runner_that_is_running_refuses_the_set(self):
        import fcntl
        fd = os.open(os.path.join(self.root, 'league', 'ctl', 'runner.lock'), os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(RS.Failed) as c:
                RS.create(self.root, self.public, self.set_path(), fsync=False)
            self.assertIn('runner', str(c.exception))
        finally:
            os.close(fd)


def PBK_json(path):
    with open(path) as f:
        return json.load(f)


def PBK_tree(base):
    out = {}
    for d, _, names in os.walk(base):
        for n in names:
            p = os.path.join(d, n)
            if n.startswith('.tmp-'):
                continue
            with open(p, 'rb') as fh:
                out[os.path.relpath(p, base).replace(os.sep, '/')] = hashlib.sha256(fh.read()).hexdigest()
    return out


class Rules(unittest.TestCase):
    def test_each_rule_fires_on_its_own_violation(self):
        ok = dict(league_ev=13, built=13, season_on_air=1, pub_ev=13, pub_season=1, store_quiet=True, pub_ok=True, store_ok=True)
        self.assertEqual(RS.rules(**ok), [])
        self.assertEqual(RS.rules(**dict(ok, league_ev=14)), [])                      # one event fired but not built: allowed
        for change, tag in (({'league_ev': 15}, 'S1'), ({'league_ev': 12}, 'S1'), ({'pub_ev': 14}, 'S2'), ({'pub_season': 2}, 'S3'),
                            ({'store_quiet': False}, 'S4'), ({'pub_ok': False}, 'S4')):
            r = RS.rules(**dict(ok, **change))
            self.assertTrue(r and r[0].startswith(tag), (change, r))


if __name__ == '__main__':
    unittest.main()

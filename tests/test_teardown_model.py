"""The off-host teardown rules (tools/teardown_model.py), modelled against fake resources: success, a failed export, a stale early copy, a failed deletion, orphans, a scheduler outage, and an emergency policy."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import teardown_model as T

H = T.HOUR
DEADLINE = 100 * H


class FakeHost:
    def __init__(self):
        self.files = {'notes.jsonl': b'one\n', 'clock.json': b'{"pos": 1}'}
        self.t = 0.0
        self.quiet = False
        self.fail_export = False
        self.fail_quiesce = False
        self.unreachable = False
        self.deep_verifies = True          # the off-host deep verification of what arrived

    def write(self, name, data):
        assert not self.quiet, 'a quiesced host does not write'
        self.files[name] = data

    def export(self):
        if self.fail_export or self.unreachable:
            raise OSError('host unreachable')
        return {'files': dict(self.files), 'as_of': self.t, 'verified': self.deep_verifies}

    def manifest(self):
        if self.unreachable:
            raise OSError('host unreachable')
        return {k: T.sha(v) for k, v in self.files.items()}

    def quiesce(self):
        if self.fail_quiesce:
            raise OSError('no answer')
        self.quiet = True

    def frozen(self):
        """Is the durable write freeze (the PAUSE and the owner-note lock) still in place? Raises when that cannot be told."""
        if self.unreachable:
            raise OSError('host unreachable')
        return self.quiet

    def restart(self):
        self.quiet = False                 # a restarted host comes up writing again

    def late_write(self, name, data):
        self.files[name] = data            # a write that slipped in whatever the freeze (an owner note, a daemon tick)


class FakeStore:
    """The independent copy (Jeph's own storage): the only thing the job may rely on to say a copy exists."""
    def __init__(self):
        self.files = {}
        self.unreachable = False

    def put(self, files):
        self.files = dict(files)

    def manifest(self):
        if self.unreachable:
            raise OSError('storage unreachable')
        return {k: T.sha(v) for k, v in self.files.items()}

    def lose(self):
        self.files = {}


class FakeProvider:
    def __init__(self, extra=()):
        self.res = [{'project': 'proj', 'id': 's1', 'kind': 'server'}, {'project': 'proj', 'id': 'ip1', 'kind': 'primary_ip'}] + [dict({'project': 'proj'}, **x) for x in extra]
        self.undeletable = set()
        self.delete_calls = []

    def list(self):
        return [dict(r) for r in self.res]

    def list_project(self, project):
        """A project-scoped listing that says whether it is complete (a real adapter pages through everything and fails rather than return a part)."""
        self.project_calls = getattr(self, 'project_calls', 0) + 1
        res = [dict(r) for r in self.res if r['project'] == project]
        if getattr(self, 'omit', None):
            res = [r for r in res if r['id'] not in self.omit]
        return {'project': getattr(self, 'scope', project), 'complete': getattr(self, 'complete', True), 'resources': res}

    def delete(self, project, kind, rid):
        self.delete_calls.append((project, kind, rid))
        if rid in self.undeletable:
            raise OSError('provider refused')
        self.res = [r for r in self.res if (r['project'], r['kind'], r['id']) != (project, kind, rid)]


_LIST_PROJECT = FakeProvider.list_project


def plan(**kw):
    return T.Plan(DEADLINE, hourly_cost=0.05, project='proj', resources={('proj', 'server', 's1'), ('proj', 'primary_ip', 'ip1'), ('proj', 'volume', 'vol1')}, **dict({'source': ('proj', 'server', 's1')}, **kw))


def run(p, st, host, prov, times):
    for t in times:
        host.t = t
        T.step(p, st, host, prov, t)
    return st


class Teardown(unittest.TestCase):
    def test_success_exports_quiesces_pulls_the_final_delta_verifies_then_deletes_everything(self):
        p, st, host, prov = plan(), T.State(FakeStore()), FakeHost(), FakeProvider()
        run(p, st, host, prov, [0, 6 * H, 12 * H])
        host.write('notes.jsonl', b'one\ntwo\n')                                  # a late change after the periodic copies
        run(p, st, host, prov, [p.quiesce_at, p.quiesce_at + 1 * H, DEADLINE])
        self.assertTrue(st.verified_final)
        self.assertIn(T.sha(b'one\ntwo\n'), st.copy.values(), 'the late change is in the copy: the final delta was pulled after the quiesce')
        self.assertEqual(prov.list(), [])
        self.assertTrue(st.done)
        self.assertEqual(st.alerts, [])

    def test_an_early_copy_alone_never_authorizes_deletion(self):
        p, st, host, prov = plan(), T.State(FakeStore()), FakeHost(), FakeProvider()
        run(p, st, host, prov, [0])
        host.write('notes.jsonl', b'changed later\n')
        host.fail_export = True                                                 # the final pull cannot happen
        run(p, st, host, prov, [p.quiesce_at, DEADLINE, DEADLINE + 5 * H])
        self.assertEqual(len(prov.list()), 2, 'nothing was deleted')
        self.assertFalse(st.verified_final)
        self.assertTrue(any('NOT deleting' in a[1] for a in st.alerts) or any('final export' in a[1] for a in st.alerts), st.alerts)
        self.assertGreater(T.cost_since(p, DEADLINE + 5 * H), 0)

    def test_a_copy_that_does_not_match_the_quiesced_host_is_not_verified(self):
        p, st, host, prov = plan(), T.State(FakeStore()), FakeHost(), FakeProvider()
        run(p, st, host, prov, [0])
        orig = host.export

        def corrupt():
            r = orig()
            r['files']['clock.json'] = b'garbled'
            return r
        host.export = corrupt
        run(p, st, host, prov, [p.quiesce_at, DEADLINE + 1 * H])
        self.assertFalse(st.verified_final)
        self.assertEqual(len(prov.list()), 2)
        self.assertTrue(st.alerts)

    def test_a_failed_deletion_and_an_orphan_are_failures_with_alerts_and_the_job_retries(self):
        p, st, host, prov = plan(), T.State(FakeStore()), FakeHost(), FakeProvider(extra=[{'id': 'vol1', 'kind': 'volume'}])
        prov.undeletable = {'vol1'}
        run(p, st, host, prov, [0, p.quiesce_at, DEADLINE, DEADLINE + 1 * H])
        self.assertEqual([r['id'] for r in prov.list()], ['vol1'])
        self.assertFalse(st.done, 'an orphan is not success')
        self.assertTrue(any('ORPHANS' in a[1] for a in st.alerts), st.alerts)
        prov.undeletable = set()                                                  # the provider recovers; the next wake-up finishes
        run(p, st, host, prov, [DEADLINE + 2 * H])
        self.assertEqual(prov.list(), [])
        self.assertTrue(st.done)

    def test_a_resource_that_appears_after_teardown_is_still_noticed(self):
        p, st, host, prov = plan(), T.State(FakeStore()), FakeHost(), FakeProvider()
        run(p, st, host, prov, [0, p.quiesce_at, DEADLINE])
        self.assertTrue(st.done)
        prov.res.append({'project': 'proj', 'id': 'snap9', 'kind': 'snapshot'})
        run(p, st, host, prov, [DEADLINE + 24 * H])
        self.assertTrue(any('after teardown' in a[1] for a in st.alerts))

    def test_without_an_approved_emergency_policy_the_job_never_deletes_the_only_copy_however_late(self):
        e = {'hard_deadline': DEADLINE + 24 * H, 'recovery_point': 'last periodic export', 'possible_loss': 'notes since then', 'extra_cost': 1.2, 'approved_by_owner': False}
        p, st, host, prov = plan(emergency=e), T.State(FakeStore()), FakeHost(), FakeProvider()
        run(p, st, host, prov, [0])
        host.fail_export = True
        run(p, st, host, prov, [p.quiesce_at, DEADLINE, DEADLINE + 24 * H, DEADLINE + 200 * H])
        self.assertEqual(len(prov.list()), 2)
        self.assertFalse(st.done)

    def test_an_approved_emergency_policy_deletes_at_its_hard_deadline_and_says_what_is_kept_and_lost(self):
        e = {'hard_deadline': DEADLINE + 24 * H, 'recovery_point': 'export at hour 0', 'possible_loss': 'everything after hour 0', 'extra_cost': 1.2, 'approved_by_owner': True}
        p, st, host, prov = plan(emergency=e), T.State(FakeStore()), FakeHost(), FakeProvider()
        run(p, st, host, prov, [0])
        host.fail_export = True
        run(p, st, host, prov, [p.quiesce_at, DEADLINE, DEADLINE + 12 * H])
        self.assertEqual(len(prov.list()), 2, 'before the hard deadline nothing is deleted')
        run(p, st, host, prov, [DEADLINE + 24 * H])
        self.assertEqual(prov.list(), [])
        text = ' '.join(a[1] for a in st.alerts)
        self.assertIn('export at hour 0', text)
        self.assertIn('everything after hour 0', text)

    def test_the_policy_must_be_approved_with_a_true_value_not_a_truthy_one(self):
        e = {'hard_deadline': DEADLINE, 'recovery_point': 'x', 'possible_loss': 'y', 'extra_cost': 0, 'approved_by_owner': 'yes'}
        p, st, host, prov = plan(emergency=e), T.State(FakeStore()), FakeHost(), FakeProvider()
        host.fail_export = True
        run(p, st, host, prov, [p.quiesce_at, DEADLINE + 1 * H])
        self.assertEqual(len(prov.list()), 2)

    def test_a_scheduler_outage_is_caught_by_the_watchdog_on_its_own_channel(self):
        p, st, host, prov = plan(), T.State(FakeStore()), FakeHost(), FakeProvider()
        run(p, st, host, prov, [0, 6 * H])                                          # then the scheduler stops (disabled, credential expired)
        self.assertEqual(T.watchdog(p, st, prov, 7 * H), [])
        late = T.watchdog(p, st, prov, DEADLINE + 2 * H)
        self.assertTrue(any('has not run' in a for a in late), late)
        self.assertTrue(any('still holds 2 resource' in a for a in late), late)
        self.assertEqual(T.watchdog(p, T.State(FakeStore()), prov, 1 * H)[0][:30], 'the teardown job has not run f')

    def test_a_host_that_cannot_quiesce_alerts_and_is_not_torn_down_on_an_unquiesced_copy(self):
        p, st, host, prov = plan(), T.State(FakeStore()), FakeHost(), FakeProvider()
        host.fail_quiesce = True
        run(p, st, host, prov, [0, p.quiesce_at, DEADLINE + H])
        self.assertEqual(len(prov.list()), 2)
        self.assertTrue(any('quiesce' in a[1] for a in st.alerts))

    def test_the_age_of_the_newest_verified_recovery_point_is_tracked_and_an_unverified_copy_does_not_advance_it(self):
        p, st, host, prov = plan(), T.State(FakeStore()), FakeHost(), FakeProvider()
        run(p, st, host, prov, [0, 6 * H])
        self.assertEqual(st.verified_as_of, 6 * H)
        host.deep_verifies = False                                                  # copies keep arriving but fail deep verification
        run(p, st, host, prov, [12 * H, 18 * H, 24 * H])
        self.assertEqual(st.verified_as_of, 6 * H, 'the recovery point stayed where it was')
        self.assertEqual(T.watchdog(p, st, prov, 17 * H), [], 'still inside the limit')
        late = T.watchdog(p, st, prov, 24 * H)
        self.assertTrue(any('verified off-host recovery point is 18.0 h old' in a for a in late), late)
        host.deep_verifies = True
        run(p, st, host, prov, [30 * H])
        self.assertEqual(st.verified_as_of, 30 * H)
        self.assertEqual(T.watchdog(p, st, prov, 31 * H), [])

    def test_no_verified_point_at_all_is_an_alert_and_failed_exports_never_look_like_a_recovery_point(self):
        p, st, host, prov = plan(), T.State(FakeStore()), FakeHost(), FakeProvider()
        host.fail_export = True
        run(p, st, host, prov, [0, 6 * H, 12 * H, 18 * H])
        self.assertIsNone(st.verified_as_of)
        late = T.watchdog(p, st, prov, 18 * H)
        self.assertTrue(any('absent' in a for a in late), late)

    # ---- regression tests for the defect found in review of 0ed066e: matching bytes that FAILED (or never had) deep verification must not authorize deletion ----
    def _until_quiesced_with_one_good_generation(self):
        p, st, host, prov = plan(), T.State(FakeStore()), FakeHost(), FakeProvider()
        run(p, st, host, prov, [0])                                                 # a periodic copy that passed deep verification
        good = dict(st.store.manifest())
        self.assertEqual(st.verified_as_of, 0)
        return p, st, host, prov, good

    def test_exact_bytes_that_failed_deep_verification_never_authorize_deletion_and_the_prior_generation_is_kept(self):
        for verified in (False, None):                                             # failed, and absent altogether
            p, st, host, prov, good = self._until_quiesced_with_one_good_generation()
            host.write('notes.jsonl', b'one\ntwo\n')
            orig = host.export
            host.export = lambda orig=orig, verified=verified: {k: v for k, v in orig().items() if not (k == 'verified' and verified is None)} | ({'verified': verified} if verified is not None else {})
            run(p, st, host, prov, [p.quiesce_at, DEADLINE, DEADLINE + 5 * H])
            self.assertTrue(host.quiet)
            self.assertEqual(st.store.manifest(), good, 'the prior verified generation is untouched in the independent store (%r)' % verified)
            self.assertEqual(prov.delete_calls, [], 'no delete call was made (%r)' % verified)
            self.assertFalse(st.verified_final, 'no final success (%r)' % verified)
            self.assertFalse(st.done)
            self.assertTrue(any('verification' in a[1] for a in st.alerts), st.alerts)

    def test_a_retry_that_passes_deep_verification_on_the_same_unchanged_host_then_allows_the_simulated_cleanup(self):
        p, st, host, prov, good = self._until_quiesced_with_one_good_generation()
        host.deep_verifies = False
        run(p, st, host, prov, [p.quiesce_at, DEADLINE])
        self.assertEqual(prov.delete_calls, [])
        host.deep_verifies = True
        run(p, st, host, prov, [DEADLINE + 1 * H])
        self.assertTrue(st.verified_final)
        self.assertEqual(st.store.manifest(), host.manifest(), 'the final generation equals the quiesced host exactly')
        self.assertEqual(sorted(prov.delete_calls), [('proj', 'primary_ip', 'ip1'), ('proj', 'server', 's1')])
        self.assertEqual(prov.list(), [])

    def test_losing_the_final_verified_copy_before_the_deadline_prevents_deletion(self):
        p, st, host, prov = plan(), T.State(FakeStore()), FakeHost(), FakeProvider()
        run(p, st, host, prov, [0, p.quiesce_at, p.quiesce_at + H])
        self.assertTrue(st.verified_final)
        st.store.lose()                                                            # the independent copy disappears before the deadline
        run(p, st, host, prov, [DEADLINE])
        self.assertEqual(prov.delete_calls, [])
        self.assertFalse(st.done)
        self.assertFalse(st.verified_final, 'the old verification no longer stands')
        self.assertTrue(any('independent copy' in a[1] for a in st.alerts), st.alerts)
        run(p, st, host, prov, [DEADLINE + 2 * H])                                  # only a fresh pull, verified again, restores the copy; then the cleanup may go
        self.assertEqual(st.store.manifest(), host.manifest())
        self.assertEqual(sorted(prov.delete_calls), [('proj', 'primary_ip', 'ip1'), ('proj', 'server', 's1')])

    def test_a_copy_that_differs_from_the_verified_generation_is_not_the_copy_that_was_verified(self):
        p, st, host, prov = plan(), T.State(FakeStore()), FakeHost(), FakeProvider()
        run(p, st, host, prov, [0, p.quiesce_at, p.quiesce_at + H])
        st.store.files['notes.jsonl'] = b'someone changed the copy'
        run(p, st, host, prov, [DEADLINE])
        self.assertEqual(prov.delete_calls, [])

    def test_if_the_independent_copy_cannot_be_confirmed_the_job_fails_closed(self):
        p, st, host, prov = plan(), T.State(FakeStore()), FakeHost(), FakeProvider()
        run(p, st, host, prov, [0, p.quiesce_at, p.quiesce_at + H])
        st.store.unreachable = True
        run(p, st, host, prov, [DEADLINE, DEADLINE + H])
        self.assertEqual(prov.delete_calls, [])
        self.assertTrue(any('independent copy' in a[1] for a in st.alerts), st.alerts)
        st.store.unreachable = False
        run(p, st, host, prov, [DEADLINE + 2 * H])
        self.assertEqual(prov.list(), [], 'once the copy is confirmed again the cleanup proceeds')

    def test_only_the_recorded_disposable_resources_are_deleted_and_anything_else_is_reported_and_kept(self):
        p, st, host, prov = plan(), T.State(FakeStore()), FakeHost(), FakeProvider(extra=[{'id': 'jeph-other-server', 'kind': 'server'}])
        run(p, st, host, prov, [0, p.quiesce_at, DEADLINE, DEADLINE + H])
        self.assertEqual(sorted(prov.delete_calls), [('proj', 'primary_ip', 'ip1'), ('proj', 'server', 's1')])
        self.assertEqual([r['id'] for r in prov.list()], ['jeph-other-server'])
        self.assertFalse(st.done, 'not "empty": the unexpected resource is reported, not deleted')
        self.assertTrue(any('unexpected' in a[1] and 'jeph-other-server' in a[1] for a in st.alerts), st.alerts)

    def test_a_plan_that_records_no_resources_deletes_nothing(self):
        p = T.Plan(DEADLINE, hourly_cost=0.05)
        st, host, prov = T.State(FakeStore()), FakeHost(), FakeProvider()
        run(p, st, host, prov, [0, p.quiesce_at, DEADLINE])
        self.assertEqual(prov.delete_calls, [])
        self.assertTrue(any('no recorded resources' in a[1] for a in st.alerts), st.alerts)

    def test_owner_playback_needs_a_verified_independent_starting_copy(self):
        p, st, host, prov = plan(), T.State(FakeStore()), FakeHost(), FakeProvider()
        ok, why = T.playback_gate(st)
        self.assertFalse(ok)
        self.assertIn('no verified independent copy', why)
        host.deep_verifies = False
        run(p, st, host, prov, [0])
        self.assertFalse(T.playback_gate(st)[0], 'a copy that failed deep verification is not a starting copy')
        host.deep_verifies = True
        run(p, st, host, prov, [6 * H])
        self.assertTrue(T.playback_gate(st)[0])
        st.store.lose()
        self.assertFalse(T.playback_gate(st)[0], 'and it must still be there')
        # playback that began without a verified copy is an immediate alert, not an alert after the age limit
        st2 = T.State(FakeStore())
        st2.playback_started, st2.first_seen = True, 0
        self.assertTrue(any('no verified' in a for a in T.watchdog(p, st2, FakeProvider(), 1 * H)), T.watchdog(p, st2, FakeProvider(), 1 * H))


    # ---- second review (021213Z): targets are project + kind + id; a write freeze and an unchanged source manifest are required before the FIRST deletion; a confirmed partial teardown is retried separately ----
    def _verified_and_quiet(self, **kw):
        p, st, host, prov = plan(**kw), T.State(FakeStore()), FakeHost(), FakeProvider()
        run(p, st, host, prov, [0, p.quiesce_at, p.quiesce_at + H])
        self.assertTrue(st.verified_final)
        return p, st, host, prov

    def test_a_resource_with_the_same_id_but_another_kind_or_project_is_never_deleted(self):
        p = plan()
        st, host = T.State(FakeStore()), FakeHost()
        prov = FakeProvider(extra=[{'id': 's1', 'kind': 'volume'}, {'id': 's1', 'kind': 'server', 'project': 'jeph-main'}, {'id': 'ip1', 'kind': 'primary_ip', 'project': 'jeph-main'}])
        run(p, st, host, prov, [0, p.quiesce_at, DEADLINE, DEADLINE + H])
        self.assertEqual(sorted(prov.delete_calls), [('proj', 'primary_ip', 'ip1'), ('proj', 'server', 's1')])
        kept = sorted((r['project'], r['kind'], r['id']) for r in prov.list())
        self.assertEqual(kept, [('jeph-main', 'primary_ip', 'ip1'), ('jeph-main', 'server', 's1'), ('proj', 'volume', 's1')])
        self.assertFalse(st.done)
        self.assertTrue(any('unexpected' in a[1] and 'proj/volume:s1' in a[1] for a in st.alerts), st.alerts)      # the look-alike in the plan's own project is reported and kept
        self.assertEqual(len([r for r in prov.res if r['project'] == 'jeph-main']), 2, "another project's resources are never even listed, let alone deleted")

    def test_a_host_restart_after_verification_keeps_the_source_and_forces_a_new_freeze_and_verification(self):
        p, st, host, prov = self._verified_and_quiet()
        host.restart()                                                              # the host comes back writing, between verification and the deadline
        host.late_write('notes.jsonl', b'one\nan owner note saved after the final copy\n')
        run(p, st, host, prov, [DEADLINE])
        self.assertEqual(prov.delete_calls, [], 'the source is kept')
        self.assertFalse(st.verified_final)
        self.assertTrue(any('changed' in a[1] or 'frozen' in a[1] for a in st.alerts), st.alerts)
        run(p, st, host, prov, [DEADLINE + H, DEADLINE + 2 * H])                    # re-freeze, pull the new final delta, verify, then (and only then) delete
        self.assertIn(T.sha(b'one\nan owner note saved after the final copy\n'), st.store.manifest().values(), 'the late note is in the independent copy')
        self.assertEqual(sorted(prov.delete_calls), [('proj', 'primary_ip', 'ip1'), ('proj', 'server', 's1')])

    def test_a_write_that_slips_in_under_the_freeze_changes_the_manifest_and_blocks_deletion(self):
        p, st, host, prov = self._verified_and_quiet()
        host.late_write('clock.json', b'{"pos": 2}')                                # still frozen, but the source differs from the verified generation
        run(p, st, host, prov, [DEADLINE])
        self.assertEqual(prov.delete_calls, [])
        self.assertTrue(st.alerts)

    def test_when_the_freeze_or_the_source_cannot_be_checked_the_first_deletion_does_not_happen(self):
        p, st, host, prov = self._verified_and_quiet()
        host.unreachable = True
        run(p, st, host, prov, [DEADLINE, DEADLINE + H])
        self.assertEqual(prov.delete_calls, [])
        self.assertTrue(any('cannot be confirmed' in a[1] or 'unreachable' in a[1] or 'frozen' in a[1] for a in st.alerts), st.alerts)

    def test_a_confirmed_partial_teardown_is_retried_without_the_host_but_still_with_the_copy_and_the_recorded_targets(self):
        p, st, host, prov = self._verified_and_quiet()
        prov.undeletable = {'ip1'}
        run(p, st, host, prov, [DEADLINE])
        self.assertEqual([r['id'] for r in prov.list()], ['ip1'], 'the server went, the address did not: a confirmed partial teardown')
        self.assertTrue(st.partial_teardown)
        host.unreachable = True                                                     # the host is gone now: its manifest cannot be read and must not be required
        prov.undeletable = set()
        prov.res.append({'project': 'proj', 'id': 'ip1', 'kind': 'volume'})         # something unexpected with the same id appears meanwhile
        run(p, st, host, prov, [DEADLINE + H])
        self.assertEqual([(r['kind'], r['id']) for r in prov.list()], [('volume', 'ip1')], 'the recorded address is retried and removed; the look-alike is kept')
        st.store.lose()                                                             # and a retry still needs the independent copy
        prov.res.append({'project': 'proj', 'id': 'ip1', 'kind': 'primary_ip'})
        before = len(prov.delete_calls)
        run(p, st, host, prov, [DEADLINE + 2 * H])
        self.assertEqual(len(prov.delete_calls), before, 'no retry without the confirmed independent copy')

    def test_a_surviving_source_host_needs_a_fresh_freeze_and_an_unchanged_source_on_retry_too(self):
        p, st, host, prov = self._verified_and_quiet()
        # the volume (recorded in the plan) was removed earlier by something else; the server and the address survive
        st.partial_teardown = True                                                  # the old flag alone must not authorize anything
        host.restart()                                                              # the surviving server restarts and accepts another note
        host.late_write('notes.jsonl', b'one\na note saved after the volume went\n')
        run(p, st, host, prov, [DEADLINE])
        self.assertEqual(prov.delete_calls, [], 'the source survives: it is frozen and compared again before anything is deleted')
        self.assertFalse(st.verified_final)
        run(p, st, host, prov, [DEADLINE + H, DEADLINE + 2 * H])
        self.assertIn(T.sha(b'one\na note saved after the volume went\n'), st.store.manifest().values(), 'the late note reached the independent copy before the deletion')
        self.assertEqual(prov.delete_calls[0], ('proj', 'server', 's1'), 'the source host is deleted first')

    def test_unknown_state_holds_and_a_plan_without_a_named_source_never_bypasses_the_check(self):
        p, st, host, prov = self._verified_and_quiet()
        prov.undeletable = {'ip1'}
        run(p, st, host, prov, [DEADLINE])
        self.assertEqual([r['id'] for r in prov.list()], ['ip1'])
        host.unreachable = True
        prov.undeletable = set()
        def boom():
            raise OSError('provider listing failed')
        good, prov.list_project = prov.list_project, lambda project: boom()
        self.assertFalse(T.source_removed(p, prov), 'a failed listing is not a confirmation')
        prov.list_project = good
        self.assertTrue(T.source_removed(p, prov))
        self.assertFalse(T.source_removed(plan(source=None), prov), 'no source named: never a confirmation')
        p2 = plan(source=None)
        st2, host2, prov2 = T.State(FakeStore()), FakeHost(), FakeProvider()
        run(p2, st2, host2, prov2, [0, p2.quiesce_at, p2.quiesce_at + H])
        prov2.undeletable = {'ip1'}
        run(p2, st2, host2, prov2, [DEADLINE])
        host2.unreachable = True
        prov2.undeletable = set()
        before = len(prov2.delete_calls)
        run(p2, st2, host2, prov2, [DEADLINE + H])
        self.assertEqual(len(prov2.delete_calls), before, 'without a named source there is no bypass')

    def test_the_source_is_confirmed_gone_only_by_a_complete_listing_of_the_plans_own_project(self):
        p, st, host, prov = self._verified_and_quiet()
        prov.res = [r for r in prov.res if r['id'] != 's1']                         # the server really is gone
        self.assertTrue(T.source_removed(p, prov))
        prov.complete = False                                                       # a page or a filter was left out
        self.assertFalse(T.source_removed(p, prov), 'an incomplete listing is not confirmation')
        prov.complete = 'yes'
        self.assertFalse(T.source_removed(p, prov), 'only a literal True counts')
        prov.complete = True
        prov.scope = 'jeph-main'                                                    # a listing of some other project
        self.assertFalse(T.source_removed(p, prov), "another project's listing says nothing about this one")
        prov.scope = 'proj'
        self.assertTrue(T.source_removed(p, prov))
        del FakeProvider.list_project                                               # an adapter with only an unscoped list() can never confirm
        try:
            self.assertFalse(T.source_removed(p, prov))
        finally:
            FakeProvider.list_project = _LIST_PROJECT

    def test_an_incomplete_listing_keeps_the_retry_on_the_source_check(self):
        p, st, host, prov = self._verified_and_quiet()
        host.restart()
        host.late_write('notes.jsonl', b'one\na late note\n')
        prov.res = [r for r in prov.res if r['id'] != 's1']                         # the server is gone, but the listing cannot say it is complete
        prov.complete = False
        run(p, st, host, prov, [DEADLINE])
        self.assertEqual(prov.delete_calls, [], 'unknown holds: the address is not deleted')
        self.assertFalse(st.verified_final)

    def test_attached_resources_are_not_touched_while_the_source_host_is_still_there(self):
        p, st, host, prov = self._verified_and_quiet()
        prov.undeletable = {'s1'}
        run(p, st, host, prov, [DEADLINE])
        self.assertEqual(prov.delete_calls, [('proj', 'server', 's1')], 'the server was tried first and refused; the address was not deleted')
        self.assertTrue(any('source host is still present' in a[1] for a in st.alerts), st.alerts)

    def test_a_first_deletion_is_not_the_same_as_a_retry(self):
        p, st, host, prov = self._verified_and_quiet()
        prov.undeletable = {'s1', 'ip1'}                                            # nothing could be deleted: NOT a partial teardown
        run(p, st, host, prov, [DEADLINE])
        self.assertFalse(st.partial_teardown)
        host.unreachable = True
        before = len(prov.delete_calls)
        prov.undeletable = set()
        run(p, st, host, prov, [DEADLINE + H])
        self.assertEqual(len(prov.delete_calls), before, 'still a first deletion: it needs the frozen, unchanged source')


if __name__ == '__main__':
    unittest.main()

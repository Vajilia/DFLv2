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
        self.deep_verifies = True          # the off-host deep verification of what arrived

    def write(self, name, data):
        assert not self.quiet, 'a quiesced host does not write'
        self.files[name] = data

    def export(self):
        if self.fail_export:
            raise OSError('host unreachable')
        return {'files': dict(self.files), 'as_of': self.t, 'verified': self.deep_verifies}

    def manifest(self):
        return {k: T.sha(v) for k, v in self.files.items()}

    def quiesce(self):
        if self.fail_quiesce:
            raise OSError('no answer')
        self.quiet = True


class FakeProvider:
    def __init__(self, extra=()):
        self.res = [{'id': 's1', 'kind': 'server'}, {'id': 'ip1', 'kind': 'primary_ip'}] + [dict(x) for x in extra]
        self.undeletable = set()

    def list(self):
        return [dict(r) for r in self.res]

    def delete(self, rid):
        if rid in self.undeletable:
            raise OSError('provider refused')
        self.res = [r for r in self.res if r['id'] != rid]


def plan(**kw):
    return T.Plan(DEADLINE, hourly_cost=0.05, **kw)


def run(p, st, host, prov, times):
    for t in times:
        host.t = t
        T.step(p, st, host, prov, t)
    return st


class Teardown(unittest.TestCase):
    def test_success_exports_quiesces_pulls_the_final_delta_verifies_then_deletes_everything(self):
        p, st, host, prov = plan(), T.State(), FakeHost(), FakeProvider()
        run(p, st, host, prov, [0, 6 * H, 12 * H])
        host.write('notes.jsonl', b'one\ntwo\n')                                  # a late change after the periodic copies
        run(p, st, host, prov, [p.quiesce_at, p.quiesce_at + 1 * H, DEADLINE])
        self.assertTrue(st.verified_final)
        self.assertIn(T.sha(b'one\ntwo\n'), st.copy.values(), 'the late change is in the copy: the final delta was pulled after the quiesce')
        self.assertEqual(prov.list(), [])
        self.assertTrue(st.done)
        self.assertEqual(st.alerts, [])

    def test_an_early_copy_alone_never_authorizes_deletion(self):
        p, st, host, prov = plan(), T.State(), FakeHost(), FakeProvider()
        run(p, st, host, prov, [0])
        host.write('notes.jsonl', b'changed later\n')
        host.fail_export = True                                                 # the final pull cannot happen
        run(p, st, host, prov, [p.quiesce_at - 1 * H] if False else [p.quiesce_at, DEADLINE, DEADLINE + 5 * H])
        self.assertEqual(len(prov.list()), 2, 'nothing was deleted')
        self.assertFalse(st.verified_final)
        self.assertTrue(any('NOT deleting' in a[1] for a in st.alerts) or any('final export' in a[1] for a in st.alerts), st.alerts)
        self.assertGreater(T.cost_since(p, DEADLINE + 5 * H), 0)

    def test_a_copy_that_does_not_match_the_quiesced_host_is_not_verified(self):
        p, st, host, prov = plan(), T.State(), FakeHost(), FakeProvider()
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
        p, st, host, prov = plan(), T.State(), FakeHost(), FakeProvider(extra=[{'id': 'vol1', 'kind': 'volume'}])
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
        p, st, host, prov = plan(), T.State(), FakeHost(), FakeProvider()
        run(p, st, host, prov, [0, p.quiesce_at, DEADLINE])
        self.assertTrue(st.done)
        prov.res.append({'id': 'snap9', 'kind': 'snapshot'})
        run(p, st, host, prov, [DEADLINE + 24 * H])
        self.assertTrue(any('after teardown' in a[1] for a in st.alerts))

    def test_without_an_approved_emergency_policy_the_job_never_deletes_the_only_copy_however_late(self):
        e = {'hard_deadline': DEADLINE + 24 * H, 'recovery_point': 'last periodic export', 'possible_loss': 'notes since then', 'extra_cost': 1.2, 'approved_by_owner': False}
        p, st, host, prov = plan(emergency=e), T.State(), FakeHost(), FakeProvider()
        run(p, st, host, prov, [0])
        host.fail_export = True
        run(p, st, host, prov, [p.quiesce_at, DEADLINE, DEADLINE + 24 * H, DEADLINE + 200 * H])
        self.assertEqual(len(prov.list()), 2)
        self.assertFalse(st.done)

    def test_an_approved_emergency_policy_deletes_at_its_hard_deadline_and_says_what_is_kept_and_lost(self):
        e = {'hard_deadline': DEADLINE + 24 * H, 'recovery_point': 'export at hour 0', 'possible_loss': 'everything after hour 0', 'extra_cost': 1.2, 'approved_by_owner': True}
        p, st, host, prov = plan(emergency=e), T.State(), FakeHost(), FakeProvider()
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
        p, st, host, prov = plan(emergency=e), T.State(), FakeHost(), FakeProvider()
        host.fail_export = True
        run(p, st, host, prov, [p.quiesce_at, DEADLINE + 1 * H])
        self.assertEqual(len(prov.list()), 2)

    def test_a_scheduler_outage_is_caught_by_the_watchdog_on_its_own_channel(self):
        p, st, host, prov = plan(), T.State(), FakeHost(), FakeProvider()
        run(p, st, host, prov, [0, 6 * H])                                          # then the scheduler stops (disabled, credential expired)
        self.assertEqual(T.watchdog(p, st, prov, 7 * H), [])
        late = T.watchdog(p, st, prov, DEADLINE + 2 * H)
        self.assertTrue(any('has not run' in a for a in late), late)
        self.assertTrue(any('still holds 2 resource' in a for a in late), late)
        self.assertEqual(T.watchdog(p, T.State(), prov, 1 * H)[0][:30], 'the teardown job has not run f')

    def test_a_host_that_cannot_quiesce_alerts_and_is_not_torn_down_on_an_unquiesced_copy(self):
        p, st, host, prov = plan(), T.State(), FakeHost(), FakeProvider()
        host.fail_quiesce = True
        run(p, st, host, prov, [0, p.quiesce_at, DEADLINE + H])
        self.assertEqual(len(prov.list()), 2)
        self.assertTrue(any('quiesce' in a[1] for a in st.alerts))

    def test_the_age_of_the_newest_verified_recovery_point_is_tracked_and_an_unverified_copy_does_not_advance_it(self):
        p, st, host, prov = plan(), T.State(), FakeHost(), FakeProvider()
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
        p, st, host, prov = plan(), T.State(), FakeHost(), FakeProvider()
        host.fail_export = True
        run(p, st, host, prov, [0, 6 * H, 12 * H, 18 * H])
        self.assertIsNone(st.verified_as_of)
        late = T.watchdog(p, st, prov, 18 * H)
        self.assertTrue(any('absent' in a for a in late), late)


if __name__ == '__main__':
    unittest.main()

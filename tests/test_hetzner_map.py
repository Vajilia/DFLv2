"""The documented list answers of the hosting provider mapped to the teardown model's listing rule, against a LOCAL fixture that speaks the documented shape (tools/hetzner_map.py). No network, no
credential. A listing that cannot be shown complete is UNKNOWN: the model neither deletes on it, nor takes the source as gone, nor declares cleanup complete."""
import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'tests'))
import hetzner_map as HM
import provider_listing as PL
import teardown_model as T
from test_teardown_model import DEADLINE

KINDS = ['server', 'volume', 'floating_ip', 'ssh_key_placeholder']
VERIFIED_KINDS = ['server', 'volume', 'floating_ip']


class Api:
    """The documented API of one project: collections of items, `page`/`per_page`, `meta.pagination` (with the documented nulls). Hooks let a test change the project BETWEEN requests."""

    def __init__(self, items=None, null_totals=False, per_page_cap=50):
        self.data = {k: list(v) for k, v in (items or {}).items()}
        self.null_totals, self.cap = null_totals, per_page_cap
        self.n = 0
        self.before = {}          # request number -> callable run before that request is answered
        self.status = {}          # (path, page) -> status to answer
        self.headers = {}
        self.drop_next = set()    # (path, page) whose pagination lacks next_page
        self.jump = {}            # (path, page) -> next_page to claim
        self.log = []

    def __call__(self, method, path, params):
        self.n += 1
        self.log.append((method, path, dict(params)))
        if self.n in self.before:
            self.before[self.n]()
        assert method == 'GET', 'the adapter must only read'
        coll = path.rsplit('/', 1)[1]
        page, per = params['page'], min(params['per_page'], self.cap)
        if (coll, page) in self.status:
            return self.status[(coll, page)], {}, {'error': {'code': 'x'}}
        rows = self.data.get(coll, [])
        chunk = rows[(page - 1) * per: page * per]
        last = max(1, -(-len(rows) // per))
        pg = {'page': page, 'per_page': per, 'previous_page': page - 1 if page > 1 else None, 'next_page': page + 1 if page < last else None,
              'last_page': None if self.null_totals else last, 'total_entries': None if self.null_totals else len(rows)}
        if (coll, page) in self.drop_next:
            del pg['next_page']
        if (coll, page) in self.jump:
            pg['next_page'] = self.jump[(coll, page)]
        return 200, dict(self.headers), {coll: [dict(r) for r in chunk], 'meta': {'pagination': pg}}


def item(i, name=None):
    return {'id': i, 'name': name or 'n%s' % i, 'status': 'running'}


def listing(api, kinds=None, **kw):
    return HM.HetznerListing(api, 'proj', kinds or VERIFIED_KINDS, per_page=2, **kw)


def ids(ls):
    return {(r['kind'], r['id']) for r in ls['resources']}


class Mapping(unittest.TestCase):
    def test_every_collection_is_walked_to_its_last_page_and_the_source_on_the_last_page_of_the_last_one_is_found(self):
        api = Api({'servers': [item(1), item(2), item(3)], 'volumes': [item(10)], 'floating_ips': [item(20), item(21), item(22)]})
        ls = listing(api).list_project('proj')
        self.assertTrue(ls['complete'], ls)
        self.assertEqual(ids(ls), {('server', '1'), ('server', '2'), ('server', '3'), ('volume', '10'), ('floating_ip', '20'), ('floating_ip', '21'), ('floating_ip', '22')})
        self.assertEqual(ls['passes'], 2, 'two identical passes are required')
        self.assertTrue(all(m == 'GET' for m, _, _ in api.log))

    def test_an_empty_project_is_a_complete_empty_listing(self):
        ls = listing(Api({})).list_project('proj')
        self.assertTrue(ls['complete'] and ls['resources'] == [], ls)

    def test_a_failing_collection_makes_it_unknown_whichever_it_is_and_whatever_the_status(self):
        for status in (401, 403, 429, 500, 503):
            for coll in ('servers', 'volumes', 'floating_ips'):
                api = Api({'servers': [item(1)], 'volumes': [item(2)], 'floating_ips': [item(3)]})
                api.status[(coll, 1)] = status
                ls = listing(api).list_project('proj')
                self.assertFalse(ls['complete'], (coll, status))

    def test_a_page_that_does_not_say_whether_it_is_last_or_jumps_is_unknown(self):
        api = Api({'servers': [item(1), item(2), item(3)]})
        api.drop_next.add(('servers', 2))
        self.assertFalse(listing(api, ['server']).list_project('proj')['complete'])
        api = Api({'servers': [item(1), item(2), item(3), item(4), item(5)]})
        api.jump[('servers', 1)] = 3                       # skips a page
        ls = listing(api, ['server']).list_project('proj')
        self.assertFalse(ls['complete'])
        self.assertTrue(any('not the next number' in p for p in ls['problems']), ls)

    def test_a_used_up_rate_limit_stops_the_listing(self):
        api = Api({'servers': [item(1)]})
        api.headers = {'RateLimit-Remaining': '0'}
        self.assertFalse(listing(api, ['server']).list_project('proj')['complete'])

    def test_a_malformed_answer_is_unknown(self):
        for bad in ({'servers': 'x', 'meta': {}}, {'meta': {'pagination': {'page': 1, 'next_page': None}}}, {'servers': [{'name': 'no id'}], 'meta': {'pagination': {'page': 1, 'next_page': None}}}, []):
            ls = HM.HetznerListing(lambda m, p, q, b=bad: (200, {}, b), 'proj', ['server'], per_page=2).list_project('proj')
            self.assertFalse(ls['complete'], bad)

    def test_null_totals_are_allowed_but_the_two_pass_rule_still_holds(self):
        api = Api({'servers': [item(1), item(2), item(3)]}, null_totals=True)
        ls = listing(api, ['server']).list_project('proj')
        self.assertTrue(ls['complete'], ls)
        self.assertEqual(ls['passes'], 2)


class ChangeWhilePaging(unittest.TestCase):
    def test_a_deletion_behind_the_reader_changes_the_total_and_the_listing_settles_on_the_true_state(self):
        api = Api({'servers': [item(i) for i in range(1, 6)]})
        api.before[2] = lambda: api.data['servers'].pop(0)          # after page 1 was read, server 1 is deleted: page 2 now starts one item later
        ls = listing(api, ['server']).list_project('proj')
        self.assertTrue(ls['complete'], ls)
        self.assertEqual(ids(ls), {('server', str(i)) for i in range(2, 6)}, 'the settled state, not the skipped one')

    def test_a_creation_while_paging_is_a_duplicate_or_a_new_total_and_is_never_taken_as_it_stands(self):
        api = Api({'servers': [item(i) for i in range(1, 6)]})
        api.before[2] = lambda: api.data['servers'].insert(0, item(99))      # a new item at the front pushes one already-read item onto page 2
        ls = listing(api, ['server']).list_project('proj')
        self.assertTrue(ls['complete'], ls)
        self.assertEqual(ids(ls), {('server', str(i)) for i in [99, 1, 2, 3, 4, 5]})

    def test_a_delete_plus_a_create_that_keep_every_count_right_is_caught_only_by_the_second_pass(self):
        base = [item(i) for i in range(1, 6)]
        api = Api({'servers': list(base)})

        def swap():
            api.data['servers'].pop(0)
            api.data['servers'].append(item(77))
        api.before[2] = swap
        one = PL.collect(listing(api, ['server']).fetch_page, 'proj', ['server'])
        self.assertTrue(one['complete'], 'one pass sees nothing wrong with it (totals agree, no duplicate) ...')
        self.assertNotIn(('server', '3'), ids(one), '... although it skipped a server that exists')
        self.assertIn(('server', '1'), ids(one), '... and listed one that was already deleted')
        api2 = Api({'servers': list(base)})
        api2.before[2] = lambda: (api2.data['servers'].pop(0), api2.data['servers'].append(item(77)))
        ls = listing(api2, ['server']).list_project('proj')
        self.assertTrue(ls['complete'], ls)
        self.assertEqual(ids(ls), {('server', str(i)) for i in [2, 3, 4, 5, 77]}, 'the second pass found the true state')

    def test_a_project_that_never_stops_changing_is_unknown_not_complete(self):
        api = Api({'servers': [item(i) for i in range(1, 6)]})
        counter = [100]

        def churn():
            counter[0] += 1
            api.data['servers'].append(item(counter[0]))
        for n in range(1, 60):
            api.before[n] = churn
        ls = listing(api, ['server'], attempts=3).list_project('proj')
        self.assertFalse(ls['complete'], ls)
        self.assertTrue(ls['retryable'])
        self.assertTrue(any('did not settle' in p for p in ls['problems']), ls)

    def test_a_total_that_disagrees_with_the_count_seen_is_a_change(self):
        api = Api({'servers': [item(i) for i in range(1, 5)]})
        orig = api.__call__

        def lying(method, path, params):
            st, h, b = orig(method, path, params)
            b['meta']['pagination']['total_entries'] = 9
            return st, h, b
        ls = PL.collect(HM.HetznerListing(lying, 'proj', ['server'], per_page=2).fetch_page, 'proj', ['server'])
        self.assertFalse(ls['complete'])
        self.assertTrue(ls['retryable'], ls)


class WhichProjectAndWhichKinds(unittest.TestCase):
    def test_the_project_marker_must_be_in_a_complete_listing(self):
        api = Api({'servers': [item(1)], 'ssh_keys': [item(500, 'dfl-plan-marker')]})
        ok = listing(api, ['server', 'ssh_key'], marker=('ssh_key', 500), allow_unverified=True).list_project('proj')
        self.assertTrue(ok['complete'], ok)
        other = Api({'servers': [item(1)], 'ssh_keys': [item(900, 'someone elses key')]})          # a token of another project: it answers, politely, with something else
        bad = listing(other, ['server', 'ssh_key'], marker=('ssh_key', 500), allow_unverified=True).list_project('proj')
        self.assertFalse(bad['complete'])
        self.assertTrue(any('marker' in p for p in bad['problems']), bad)

    def test_a_kind_whose_collection_was_not_verified_is_held_unless_someone_allows_it_after_reading_it(self):
        api = Api({'primary_ips': []})
        ls = listing(api, ['primary_ip']).list_project('proj')
        self.assertFalse(ls['complete'])
        self.assertEqual(api.log, [], 'no request is made for a collection that was not verified')
        self.assertTrue(HM.VERIFIED and 'primary_ip' not in HM.VERIFIED and 'server' in HM.VERIFIED)

    def test_a_plan_that_records_a_kind_the_listing_does_not_walk_is_incomplete(self):
        api = Api({'servers': []})
        ls = listing(api, ['server'], expected=['server', 'volume']).list_project('proj')
        self.assertFalse(ls['complete'])
        self.assertTrue(any('scope' in p for p in ls['problems']), ls)

    def test_another_project_name_and_an_unknown_kind_are_refused(self):
        self.assertFalse(listing(Api({})).list_project('other')['complete'])
        self.assertFalse(HM.HetznerListing(Api({}), 'proj', ['spaceship']).list_project('proj')['complete'])

    def test_per_page_is_bounded_by_the_documented_maximum(self):
        with self.assertRaises(ValueError):
            HM.HetznerListing(Api({}), 'proj', ['server'], per_page=51)

    def test_live_operations_are_disabled_and_the_module_cannot_reach_a_network(self):
        with self.assertRaises(HM.LiveDisabled):
            listing(Api({})).delete('proj', 'server', '1')
        tree = ast.parse((ROOT / 'tools' / 'hetzner_map.py').read_text())
        imported = {n.names[0].name.split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.Import)} | {n.module.split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
        self.assertFalse(imported & {'socket', 'http', 'urllib', 'ssl', 'requests', 'subprocess', 'os', 'ftplib', 'smtplib'}, imported)


class WithTheModel(unittest.TestCase):
    """The model reads the provider only through list_project: an unsettled or marker-less listing blocks the bypass exactly as an incomplete fixture listing does."""

    def test_the_source_check_bypass_needs_a_settled_listing_with_the_marker(self):
        plan = T.Plan(DEADLINE, hourly_cost=0.05, project='proj', source=('proj', 'server', '1'), resources={('proj', 'server', '1')})
        api = Api({'servers': [], 'ssh_keys': [item(500)]})
        prov = HM.HetznerListing(api, 'proj', ['server', 'ssh_key'], per_page=2, marker=('ssh_key', 500), allow_unverified=True)
        self.assertTrue(T.source_removed(plan, prov), 'absent from a complete listing that holds the marker')
        gone = HM.HetznerListing(Api({'servers': [], 'ssh_keys': []}), 'proj', ['server', 'ssh_key'], per_page=2, marker=('ssh_key', 500), allow_unverified=True)
        self.assertFalse(T.source_removed(plan, gone), 'absent only because the token reads another project: unknown, not gone')

    def _prov(self, api):
        return HM.HetznerListing(api, 'proj', ['server', 'ssh_key'], per_page=2, marker=('ssh_key', 500), allow_unverified=True)

    def test_a_missing_marker_leaves_cleanup_pending_and_never_finishes_the_job(self):
        """Recorded resources are already gone and the project reads empty, but only because the marker is not in the listing (a token of another project, or the marker removed): cleanup stays
        pending (manual confirmation needed), an alert says so, and nothing is deleted. A listing that holds the marker reports it as an unexpected remainder (see below)."""
        p = T.Plan(DEADLINE, hourly_cost=0.05, project='proj', source=('proj', 'server', '1'), resources={('proj', 'server', '1')})
        st = T.State(None)
        st.recorded_gone = True
        api = Api({'servers': [], 'ssh_keys': []})
        for t in (DEADLINE, DEADLINE + T.HOUR):
            T.step(p, st, None, self._prov(api), t)
        self.assertFalse(st.done)
        self.assertTrue(any('cleanup is NOT declared complete' in a[1] for a in st.alerts), st.alerts)
        self.assertEqual([c for c in api.log if c[0] != 'GET'], [], 'only reads')
        good = Api({'servers': [], 'ssh_keys': [item(500, 'dfl-plan-marker')]})
        T.step(p, st, None, self._prov(good), DEADLINE + 2 * T.HOUR)
        # With the marker present the listing is complete, but the marker itself is a resource the model does not know: it is reported as an unexpected remainder and kept. The model has no step that
        # deletes the marker last and then expects a 404 on it (documented in hetzner_map.py, not modelled): so cleanup stays pending a manual confirmation, never declared complete on its own.
        self.assertFalse(st.done)
        self.assertTrue(any('unexpected resources remain and are kept: ssh_key:500' in a[1] for a in st.alerts), st.alerts)

    def test_a_marker_that_disappears_between_the_two_passes_is_not_a_settled_listing(self):
        api = Api({'servers': [], 'ssh_keys': [item(500, 'dfl-plan-marker')]})
        state = {'calls': 0}
        real = api.__call__

        def flaky(method, path, params):
            if path.endswith('ssh_keys') and state['calls'] >= 1:
                state['calls'] += 1
                return 200, {}, {'ssh_keys': [], 'meta': {'pagination': {'page': 1, 'per_page': 2, 'previous_page': None, 'next_page': None, 'last_page': 1, 'total_entries': 0}}}
            if path.endswith('ssh_keys'):
                state['calls'] += 1
            return real(method, path, params)
        ls = self._prov(flaky).list_project('proj')
        self.assertFalse(ls['complete'], ls)

    def test_a_finished_job_that_can_no_longer_read_the_marker_alerts_and_stays_unconfirmed(self):
        p = T.Plan(DEADLINE, hourly_cost=0.05, project='proj', source=('proj', 'server', '1'), resources={('proj', 'server', '1')})
        st = T.State(None)
        st.done = True
        T.step(p, st, None, self._prov(Api({'servers': [], 'ssh_keys': []})), DEADLINE)
        self.assertTrue(st.done, 'a finished job stays finished, but it says it can no longer confirm')
        self.assertTrue(any('cannot confirm that the project is still clean' in a[1] for a in st.alerts), st.alerts)


if __name__ == '__main__':
    unittest.main()

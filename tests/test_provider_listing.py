"""The provider adapter's listing rule against a LOCAL paged fixture: a source on the last page, a failed or repeated page, a wrong project, an incomplete scope. Unknown blocks both the
source-removed bypass and declaring cleanup complete. No provider is contacted."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'tests'))
import provider_listing as PL
import teardown_model as T
from test_teardown_model import FakeHost, FakeStore, H, DEADLINE, run

KINDS = ('server', 'primary_ip', 'volume')
SERVER = ('proj', 'server', 's1')


def res(*items):
    return [{'project': 'proj', 'kind': k, 'id': i} for k, i in items]


def plan(**kw):
    return T.Plan(DEADLINE, hourly_cost=0.05, project='proj', source=SERVER, resources={SERVER, ('proj', 'primary_ip', 'ip1'), ('proj', 'volume', 'vol1')}, **kw)


class CollectChange(unittest.TestCase):
    """The optional page keys `kind` and `total` (a provider whose pages are numbered can move while it is read)."""
    def pages(self, specs):
        it = iter(specs)

        def fetch(cursor):
            kind, total, ids, nxt = next(it)
            return {'project': 'proj', 'scope': {'kinds': list(KINDS)}, 'kind': kind, 'total': total, 'resources': res(*[(kind, i) for i in ids]), 'next': nxt}
        return fetch

    def test_the_count_seen_must_equal_the_providers_total_and_the_total_must_not_change(self):
        ok = PL.collect(self.pages([('server', 3, ['a', 'b'], '2'), ('server', 3, ['c'], None)]), 'proj', ['server'])
        self.assertTrue(ok['complete'], ok)
        short = PL.collect(self.pages([('server', 4, ['a', 'b'], '2'), ('server', 4, ['c'], None)]), 'proj', ['server'])
        self.assertFalse(short['complete'])
        self.assertTrue(short['retryable'], short)
        moved = PL.collect(self.pages([('server', 3, ['a', 'b'], '2'), ('server', 2, ['c'], None)]), 'proj', ['server'])
        self.assertFalse(moved['complete'])
        self.assertTrue(moved['retryable'], moved)

    def test_a_resource_on_two_pages_means_the_listing_moved_only_when_the_adapter_says_which_kind_it_is(self):
        dup = PL.collect(self.pages([('server', 3, ['a', 'b'], '2'), ('server', 3, ['b'], None)]), 'proj', ['server'])
        self.assertFalse(dup['complete'])
        self.assertTrue(dup['retryable'], dup)
        plain = PL.PagedProvider(res(('server', 's1'), ('server', 's1')), 'proj', page_size=1)        # the old fixture names no kind on its pages: unchanged behaviour
        self.assertTrue(PL.collect(plain.fetch_page, 'proj', KINDS)['complete'])

    def test_a_hard_problem_is_never_retried_and_a_settled_listing_needs_two_identical_passes(self):
        calls = []

        def failing(cursor):
            calls.append(cursor)
            raise OSError('down')
        r = PL.collect_stable(failing, 'proj', ['server'])
        self.assertFalse(r['complete'])
        self.assertEqual(len(calls), 1, 'a failed page is not retried inside the rule')
        pp = PL.PagedProvider(res(('server', 's1')), 'proj')
        self.assertEqual(PL.collect_stable(pp.fetch_page, 'proj', KINDS)['passes'], 2)


class Collect(unittest.TestCase):
    def test_a_source_on_the_last_page_is_found(self):
        pp = PL.PagedProvider(res(('primary_ip', 'ip1'), ('volume', 'vol1'), ('server', 's1')), 'proj', page_size=1)
        ls = PL.collect(pp.fetch_page, 'proj', KINDS)
        self.assertTrue(ls['complete'], ls)
        self.assertIn(SERVER, {(r['project'], r['kind'], r['id']) for r in ls['resources']})
        self.assertEqual(pp.calls, 3)

    def test_a_failed_page_makes_the_listing_incomplete_and_keeps_what_was_seen_as_evidence_only(self):
        pp = PL.PagedProvider(res(('primary_ip', 'ip1'), ('volume', 'vol1'), ('server', 's1')), 'proj', page_size=1)
        pp.fail_page = 3
        ls = PL.collect(pp.fetch_page, 'proj', KINDS)
        self.assertFalse(ls['complete'])
        self.assertTrue(any('failed' in p for p in ls['problems']), ls)

    def test_a_repeated_page_or_a_looping_cursor_is_incomplete(self):
        pp = PL.PagedProvider(res(('primary_ip', 'ip1'), ('volume', 'vol1'), ('server', 's1')), 'proj', page_size=1)
        pp.repeat_page = 2
        ls = PL.collect(pp.fetch_page, 'proj', KINDS)
        self.assertFalse(ls['complete'])
        self.assertTrue(any('repeated' in p for p in ls['problems']), ls)

    def test_a_page_that_does_not_say_whether_it_is_the_last_is_incomplete(self):
        pp = PL.PagedProvider(res(('primary_ip', 'ip1'), ('server', 's1')), 'proj', page_size=1)
        pp.drop_next_on = 2
        self.assertFalse(PL.collect(pp.fetch_page, 'proj', KINDS)['complete'])

    def test_a_wrong_project_or_a_foreign_resource_or_a_narrow_scope_is_incomplete(self):
        pp = PL.PagedProvider(res(('server', 's1')), 'proj')
        pp.foreign = True
        self.assertFalse(PL.collect(pp.fetch_page, 'proj', KINDS)['complete'], 'a listing of another project')
        mixed = PL.PagedProvider(res(('server', 's1')) + [{'project': 'jeph-main', 'kind': 'server', 'id': 'x'}], 'proj')
        self.assertFalse(PL.collect(mixed.fetch_page, 'proj', KINDS)['complete'], 'a resource of another project on the page')
        narrow = PL.PagedProvider(res(('server', 's1')), 'proj', kinds=('server',))     # the token cannot see volumes or addresses
        ls = PL.collect(narrow.fetch_page, 'proj', KINDS)
        self.assertFalse(ls['complete'])
        self.assertTrue(any('scope' in p for p in ls['problems']), ls)

    def test_the_same_resource_twice_with_different_content_and_an_endless_listing_are_incomplete(self):
        a = {'project': 'proj', 'kind': 'server', 'id': 's1', 'status': 'running'}
        b = dict(a, status='deleting')
        pp = PL.PagedProvider([a, b], 'proj', page_size=1)
        self.assertFalse(PL.collect(pp.fetch_page, 'proj', KINDS)['complete'])
        many = PL.PagedProvider(res(*[('volume', 'v%d' % i) for i in range(30)]), 'proj', page_size=1)
        self.assertFalse(PL.collect(many.fetch_page, 'proj', KINDS, max_pages=5)['complete'])


class Model(unittest.TestCase):
    """The same provider, driven through the teardown model: unknown must hold."""

    def verified(self, items, page_size=1):
        pp = PL.PagedProvider(res(*items), 'proj', page_size=page_size)
        p, st, host = plan(), T.State(FakeStore()), FakeHost()
        run(p, st, host, pp, [0, p.quiesce_at, p.quiesce_at + H])
        self.assertTrue(st.verified_final)
        return p, st, host, pp

    def test_a_source_on_the_last_page_is_still_a_source_so_the_check_is_not_bypassed(self):
        p, st, host, pp = self.verified([('primary_ip', 'ip1'), ('volume', 'vol1'), ('server', 's1')])
        self.assertFalse(T.source_removed(p, pp), 'the server is on page 3')
        host.restart()
        host.late_write('notes.jsonl', b'one\na late note\n')
        run(p, st, host, pp, [DEADLINE])
        self.assertEqual(pp.deleted, [], 'a restarted source is frozen and compared again before anything is deleted')

    def test_a_listing_that_cannot_be_completed_blocks_the_bypass_and_never_declares_cleanup_complete(self):
        p, st, host, pp = self.verified([('primary_ip', 'ip1'), ('volume', 'vol1'), ('server', 's1')])
        run(p, st, host, pp, [DEADLINE])                                           # the first deletion: source first, then the rest
        self.assertEqual(pp.deleted[0], SERVER)
        self.assertTrue(st.done, 'a complete listing of an empty project is the only thing that finishes the job')
        for bad in ('fail_page', 'repeat_page', 'foreign', 'narrow'):
            pp2 = PL.PagedProvider(res(('primary_ip', 'ip1')), 'proj', page_size=1)   # the server is gone; only the address is left, and the listing cannot be trusted
            p2, st2, host2 = plan(), T.State(FakeStore()), FakeHost()
            run(p2, st2, host2, PL.PagedProvider(res(('primary_ip', 'ip1'), ('volume', 'vol1'), ('server', 's1')), 'proj', page_size=1), [0, p2.quiesce_at, p2.quiesce_at + H])
            host2.restart()
            host2.late_write('notes.jsonl', b'one\na note after verification\n')
            if bad == 'fail_page':
                pp2.fail_page = 1
            elif bad == 'repeat_page':
                pp2.repeat_page = 1
            elif bad == 'foreign':
                pp2.foreign = True
            else:
                pp2.kinds = ['server']
            self.assertFalse(T.source_removed(p2, pp2), bad)
            run(p2, st2, host2, pp2, [DEADLINE, DEADLINE + H])
            self.assertFalse(st2.done, bad + ': unknown never finishes the job')
            self.assertEqual(pp2.deleted, [], bad + ': and nothing is deleted on a listing that cannot be trusted')
            self.assertTrue(any('cannot be listed completely' in a[1] or 'unknown' in a[1] or 'frozen' in a[1] or 'changed' in a[1] for a in st2.alerts), (bad, st2.alerts))

    def test_after_a_deletion_an_untrustworthy_listing_does_not_declare_cleanup_complete_and_a_later_good_one_does(self):
        p, st, host, pp = self.verified([('primary_ip', 'ip1'), ('server', 's1')])
        real = pp.fetch_page
        state = {'n': 0}

        def flaky(cursor):
            if pp.deleted and state['n'] < 3:                                      # the listing right after the deletion fails
                state['n'] += 1
                raise OSError('provider error')
            return real(cursor)
        pp.fetch_page = flaky
        pp.list_project = lambda project: PL.collect(flaky, project, KINDS)
        run(p, st, host, pp, [DEADLINE])
        self.assertEqual(pp.deleted[0], SERVER)
        self.assertFalse(st.done, 'the deletions happened but the project cannot be confirmed empty')
        self.assertTrue(any('NOT declared complete' in a[1] or 'cannot confirm' in a[1] for a in st.alerts), st.alerts)
        run(p, st, host, pp, [DEADLINE + H, DEADLINE + 2 * H, DEADLINE + 3 * H, DEADLINE + 4 * H])
        self.assertTrue(st.done)


if __name__ == '__main__':
    unittest.main()

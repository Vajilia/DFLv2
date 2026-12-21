"""Export of a recovery set as immutable generations (tools/export_readonly.py pull --set): the previous known-good generation is never overwritten, and a generation is promoted only
after an exact-manifest check and deep verification. Built on the recovery-set fixture (real engine and builder, 13 events, once per run). Local loopback only; no provider."""
import os
import shutil
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'tests'))
import export_readonly as X
import recovery_set as RS
from test_recovery_set import Fixture

TOKEN = 'b' * 40


def deep(d):
    return RS.verify(d, deep=True)


class Gen(Fixture):
    def setUp(self):
        super().setUp()
        self.tokfile = os.path.join(self.w, 'tok')
        Path(self.tokfile).write_text(TOKEN)
        self.into = os.path.join(self.w, 'offhost')
        self.servers = []
        r = RS.create(self.root, self.public, self.set_path('a/set'), fsync=False) if os.makedirs(self.set_path('a'), exist_ok=True) is None else None
        self.assertTrue(r['ok'], r)
        self.set1 = self.set_path('a/set')

    def tearDown(self):
        for s in self.servers:
            s.shutdown()
            s.server_close()
        for d in os.listdir(os.path.join(self.into, 'generations')) if os.path.isdir(os.path.join(self.into, 'generations')) else []:
            for dp, dn, fn in os.walk(os.path.join(self.into, 'generations', d)):
                os.chmod(dp, 0o755)
        shutil.rmtree(self.w, ignore_errors=True)      # this test's own folder only; a set is about half a gigabyte

    def serve(self, folder):
        srv = X.serve([folder], self.tokfile, hidden_ok=True)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.servers.append(srv)
        return 'http://127.0.0.1:%d' % srv.server_address[1]

    def later_set(self, name='b'):
        """A second set with the same folder name, taken later (so its descriptor and some files differ)."""
        os.makedirs(self.set_path(name), exist_ok=True)
        p = os.path.join(self.set_path(name), 'set')
        r = RS.create(self.root, self.public, p, fsync=False)
        self.assertTrue(r['ok'], r)
        return p

    def pull(self, url, **kw):
        return X.pull(url, TOKEN, self.into, sealed_set=True, verify_set=deep, **kw)

    def restores(self, gen):
        dest = os.path.join(self.w, 'rest-' + os.path.basename(gen))
        r = RS.restore(os.path.join(gen, 'set'), dest, fsync=False)
        self.assertTrue(r['ok'], r)
        for rel in ('league/league.db', 'league/league.db.archive', 'store/builds.json', 'public/latest.json'):
            self.assertTrue(os.path.isfile(os.path.join(dest, rel)), rel)
        shutil.rmtree(dest)

    def listing(self, top):
        return sorted(os.path.relpath(os.path.join(d, n), top) for d, _, ns in os.walk(top) for n in ns)

    def test_the_export_holds_every_recovery_file_and_the_generation_restores(self):
        r = self.pull(self.serve(self.set1))
        self.assertTrue(r['ok'] and r['promoted'], r)
        g = X.current_generation(self.into)
        self.assertEqual(self.listing(os.path.join(g, 'set')), self.listing(self.set1), 'every file of the set, nothing more, nothing less')
        for rel in ('RECOVERY_SET.json', 'league/league.db', 'league/archive.db', 'league/BACKUP_MANIFEST.json', 'store/BACKUP_MANIFEST.json', 'store/files/builds.json', 'store/files/feed/.export_inputs.json', 'public/files/latest.json'):
            self.assertTrue(os.path.isfile(os.path.join(self.set1, rel)), 'in the source set: ' + rel)
            self.assertTrue(os.path.isfile(os.path.join(g, 'set', rel)), 'in the export: ' + rel)
        self.assertTrue(deep(os.path.join(g, 'set'))['ok'])
        self.restores(g)

    def test_an_interrupted_delta_leaves_the_previous_generation_current_and_restorable_and_a_retry_succeeds(self):
        self.assertTrue(self.pull(self.serve(self.set1))['ok'])
        g1 = X.current_generation(self.into)
        url2 = self.serve(self.later_set())

        def cut(n, rel):
            raise X.Interrupted(rel)
        with self.assertRaises(X.Interrupted):
            self.pull(url2, hook=cut)                              # after ONE changed file
        self.assertEqual(X.current_generation(self.into), g1, 'the pointer did not move')
        stagings = [d for d in os.listdir(os.path.join(self.into, 'generations')) if d.endswith('.staging')]
        self.assertEqual(len(stagings), 1)
        self.assertTrue(deep(os.path.join(g1, 'set'))['ok'], 'the earlier generation is still whole')
        self.restores(g1)
        r = self.pull(url2)                                        # retry
        self.assertTrue(r['ok'] and r['promoted'], r)
        g2 = X.current_generation(self.into)
        self.assertNotEqual(g2, g1)
        self.assertTrue(os.path.isdir(g1), 'the earlier generation is kept')
        self.restores(g2)
        self.restores(g1)

    def test_an_omitted_required_file_is_refused_and_nothing_is_promoted(self):
        self.assertTrue(self.pull(self.serve(self.set1))['ok'])
        g1 = X.current_generation(self.into)
        bad = self.later_set('omit')
        url = self.serve(bad)
        for victim in ('league/league.db', 'store/BACKUP_MANIFEST.json', 'store/files/feed/.export_inputs.json', 'RECOVERY_SET.json'):
            hidden = os.path.join(self.w, 'hidden-away')
            src = os.path.join(bad, victim)
            os.replace(src, hidden)
            r = self.pull(url)
            os.replace(hidden, src)
            self.assertFalse(r['ok'], victim)
            self.assertTrue(r['problems'], victim)
            self.assertFalse(r['promoted'])
            self.assertEqual(X.current_generation(self.into), g1, victim)
        self.assertTrue(deep(os.path.join(g1, 'set'))['ok'])
        self.restores(g1)

    def test_a_stale_file_is_never_carried_forward_and_one_that_appears_in_staging_fails_the_exact_check(self):
        self.assertTrue(self.pull(self.serve(self.set1))['ok'])
        g1 = X.current_generation(self.into)
        stale = os.path.join(g1, 'set', 'STALE_FROM_THE_PAST.txt')
        os.chmod(os.path.join(g1, 'set'), 0o755)
        Path(stale).write_text('left behind in the old generation')
        url2 = self.serve(self.later_set())
        r = self.pull(url2)
        self.assertTrue(r['ok'], r)
        g2 = X.current_generation(self.into)
        self.assertFalse(os.path.exists(os.path.join(g2, 'set', 'STALE_FROM_THE_PAST.txt')), 'a fresh generation holds the manifest and only the manifest')
        self.assertEqual(self.listing(os.path.join(g2, 'set')), self.listing(os.path.join(self.set_path('b'), 'set')))

        def plant(n, rel):
            for d in os.listdir(os.path.join(self.into, 'generations')):
                if d.endswith('.staging'):
                    Path(self.into, 'generations', d, 'set', 'planted.txt').write_text('stale')
        url3 = self.serve(self.later_set('c'))
        r = self.pull(url3, hook=plant)
        self.assertFalse(r['ok'])
        self.assertTrue(any('stale' in p for p in r['problems']), r['problems'])
        self.assertEqual(X.current_generation(self.into), g2)
        self.assertTrue(any(d.endswith('.rejected') for d in os.listdir(os.path.join(self.into, 'generations'))), 'kept as evidence, not deleted')
        self.restores(g2)

    def test_a_half_written_set_is_not_served_as_a_set(self):
        part = self.set_path('a/set.partial')
        shutil.copytree(self.set1, part)
        os.remove(os.path.join(part, 'RECOVERY_SET.json'))
        r = self.pull(self.serve(part))
        self.assertFalse(r['ok'])
        self.assertIsNone(X.current_generation(self.into))


if __name__ == '__main__':
    unittest.main()

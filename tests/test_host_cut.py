"""The host cut (tools/host_cut.py) when an owner note arrives while it is taken.

The operator's pause stops the broadcast clock, not the owner page: a note can be saved at any moment. The cut must be coherent (its recorded state describes the bytes it holds) or refused with
a reason. Small stores in a temporary folder; the host's status is replaced by a held clock. Nothing here touches a running host.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import host_cut as HC
import public_backup as PBK

NOTES = HC.NOTES


def line(seq, text='x'):
    return json.dumps({'seq': seq, 'text': text}, sort_keys=True) + '\n'


class Cut(unittest.TestCase):
    def setUp(self):
        self.w = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.w, True)
        w = self.w
        self.root, self.store = w + '/root', w + '/root/store'
        os.makedirs(self.store + '/owner_control/review')
        for d in ('public', 'guard', 'ev'):
            os.makedirs(os.path.join(w, d))
        with open(self.store + '/builds.json', 'w') as f:
            json.dump({'league_id': 'L'}, f)
        with open(self.store + '/plan.json', 'w') as f:
            f.write('{}')
        with open(w + '/PACKAGE.json', 'w') as f:
            json.dump({'id': 'p', 'commit': 'c'}, f)
        HC.baseline(self.root, w + '/base.json')
        open(self.store + '/PAUSE', 'w').close()
        self.notes = self.store + '/' + NOTES
        with open(self.notes, 'w') as f:
            f.write(line(1))
        p = mock.patch.object(HC, 'status', lambda r: {'position_now': 10.0, 'clock': {'state': 'paused'}, 'paused_file': True})
        p.start()
        self.addCleanup(p.stop)

    def add_note(self, seq):
        with open(self.notes, 'a') as f:
            f.write(line(seq, 'late'))

    def cut(self, name='out'):
        return HC.cut(self.root, self.w + '/public', self.w + '/guard', self.w + '/ev', self.w + '/PACKAGE.json', self.w + '/base.json', self.w + '/' + name, fsync=False)

    def delta_notes_sha(self, out):
        import tarfile
        with tarfile.open(os.path.join(out, 'cut.tar')) as tf:
            f = tf.extractfile('store_delta/' + NOTES)
            return HC.sha_bytes(f.read())

    def test_a_quiet_cut_binds_the_notes_it_holds(self):
        r = self.cut()
        self.assertEqual((r['state']['owner_notes']['count'], r['state']['owner_notes']['last_seq']), (1, 1))
        self.assertEqual(self.delta_notes_sha(r['cut']), r['state']['owner_notes']['file_sha256'])
        self.assertTrue(HC.verify(r['cut'], self.w + '/PACKAGE.json')['ok'])

    def test_a_note_saved_during_the_capture_is_refused_and_nothing_is_published(self):
        real = HC.PBK.create

        def create_then_note(*a, **k):
            out = real(*a, **k)
            self.add_note(2)                                                       # saved while the cut is being copied
            return out
        with mock.patch.object(HC.PBK, 'create', create_then_note):
            with self.assertRaises(HC.Refused) as c:
                self.cut()
        self.assertIn('the freeze did not hold', str(c.exception))
        self.assertIn(NOTES, str(c.exception).replace(os.sep, '/'))
        self.assertFalse(os.path.exists(self.w + '/out'), 'no cut is committed')
        self.assertTrue(os.path.isdir(self.w + '/out.partial'), 'the partial is kept as evidence')

    def test_a_note_saved_after_the_capture_does_not_make_the_cut_describe_bytes_it_does_not_hold(self):
        real = HC.shutil.rmtree
        state = {'n': 0}

        def rmtree_then_note(path, *a, **k):
            if str(path).endswith('/work') and not state['n']:
                state['n'] = 1
                self.add_note(2)                                                   # saved between the capture check and the end of the cut
            return real(path, *a, **k)
        with mock.patch.object(HC.shutil, 'rmtree', rmtree_then_note):
            r = self.cut()
        self.assertEqual(state['n'], 1)
        facts = r['state']['owner_notes']
        self.assertEqual((facts['count'], facts['last_seq']), (1, 1), 'the cut records the notes it holds')
        self.assertEqual(self.delta_notes_sha(r['cut']), facts['file_sha256'], 'its recorded notes digest is the digest of the notes file inside it')
        self.assertEqual(r['state']['owner_notes_after_capture'], {'count': 2, 'last_seq': 2})
        self.assertTrue(HC.verify(r['cut'], self.w + '/PACKAGE.json')['ok'])
        later = self.cut('out2')                                                   # the next cut holds both notes
        self.assertEqual(later['state']['owner_notes']['count'], 2)
        self.assertNotIn('owner_notes_after_capture', later['state'])

    def test_the_public_release_recorded_is_the_one_in_the_captured_public_folder(self):
        pub = self.w + '/public'
        os.makedirs(pub + '/releases/e00001-aa')
        with open(pub + '/releases/e00001-aa/manifest.json', 'w') as f:
            json.dump({'files': {}}, f)
        with open(pub + '/latest.json', 'w') as f:
            json.dump({'release': 'e00001-aa'}, f)
        real = HC.shutil.rmtree

        def rmtree_then_publish(path, *a, **k):
            if str(path).endswith('/work'):
                with open(pub + '/latest.json', 'w') as f:
                    json.dump({'release': 'e00002-bb'}, f)                          # the live folder moves on after the capture
            return real(path, *a, **k)
        with mock.patch.object(HC.shutil, 'rmtree', rmtree_then_publish):
            r = self.cut()
        self.assertEqual(r['state']['public_latest_release'], 'e00001-aa')


if __name__ == '__main__':
    unittest.main()

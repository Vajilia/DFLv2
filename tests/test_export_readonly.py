"""The read-only export route (tools/export_readonly.py): loopback only, read verbs only, verified incremental pull, nothing written to the host."""
import hashlib
import http.client
import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import export_readonly as X

TOKEN = 'a' * 40


class Route(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.ev = t / 'evidence'
        self.st = t / 'store'
        (self.ev / 'sub').mkdir(parents=True)
        (self.st / 'owner_control' / 'review').mkdir(parents=True)
        (self.ev / 'a.json').write_text('{"a": 1}')
        (self.ev / 'sub' / 'b.txt').write_text('bee')
        (self.ev / '.hidden').write_text('no')
        (self.ev / 'id_rsa').write_text('PRIVATE')
        (self.ev / 'owner_control.token').write_text('tok')
        (self.st / 'owner_control' / 'review' / 'notes.jsonl').write_text('{"seq": 1}\n')
        os.symlink('/etc/hostname', self.ev / 'link')
        self.tokfile = t / 'tok'
        self.tokfile.write_text(TOKEN)
        self.srv = X.serve([str(self.ev), str(self.st)], str(self.tokfile))
        self.port = self.srv.server_address[1]
        self.th = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.th.start()
        self.url = 'http://127.0.0.1:%d' % self.port

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.th.join(5)
        self.tmp.cleanup()

    def req(self, method, path, token=TOKEN):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        c.request(method, path, body=b'x' if method in ('POST', 'PUT', 'PATCH') else None, headers={'Authorization': 'Bearer ' + token} if token else {})
        r = c.getresponse()
        b = r.read()
        c.close()
        return r.status, b

    def test_only_the_safe_files_are_listed_and_only_with_the_token(self):
        self.assertEqual(self.req('GET', '/manifest', None)[0], 401)
        self.assertEqual(self.req('GET', '/manifest', 'wrong' * 10)[0], 401)
        st, b = self.req('GET', '/manifest')
        self.assertEqual(st, 200)
        files = json.loads(b)['files']
        self.assertEqual(sorted(files), ['evidence/a.json', 'evidence/sub/b.txt', 'store/owner_control/review/notes.jsonl'])
        self.assertEqual(files['evidence/a.json']['sha256'], hashlib.sha256(b'{"a": 1}').hexdigest())

    def test_no_verb_writes_and_no_path_leaves_the_chosen_folders(self):
        for m in ('POST', 'PUT', 'DELETE', 'PATCH', 'OPTIONS'):
            self.assertEqual(self.req(m, '/file?path=evidence/a.json')[0], 405, m)
            self.assertEqual(self.req(m, '/manifest')[0], 405, m)
        for p in ('../store/owner_control/review/notes.jsonl', '/etc/passwd', 'evidence/../../etc/passwd', 'evidence/id_rsa', 'evidence/.hidden', 'evidence/link',
                  'evidence/owner_control.token', 'evidence//a.json', 'evidence/sub', 'store/../evidence/a.json'):
            st, _ = self.req('GET', '/file?path=' + p.replace('/', '%2F') if '%' not in p else p)
            self.assertEqual(st, 404, p)
        self.assertEqual((self.ev / 'a.json').read_text(), '{"a": 1}', 'nothing on the host changed')
        self.assertEqual(self.req('GET', '/file?path=evidence/a.json')[1], b'{"a": 1}')

    def test_the_server_refuses_to_listen_on_anything_but_the_loopback_address(self):
        with self.assertRaises(SystemExit):
            X.serve([str(self.ev)], str(self.tokfile), 0, '0.0.0.0')
        with self.assertRaises(SystemExit):
            X.serve([str(self.ev)], str(self.tokfile), 0, '192.0.2.1')
        self.assertEqual(self.srv.server_address[0], '127.0.0.1')

    def test_pull_is_incremental_verified_and_never_leaves_a_half_file(self):
        into = Path(self.tmp.name) / 'copy'
        r = X.pull(self.url, TOKEN, str(into))
        self.assertTrue(r['ok'], r)
        self.assertEqual((r['fetched'], r['unchanged']), (3, 0))
        self.assertEqual((into / 'evidence' / 'sub' / 'b.txt').read_text(), 'bee')
        r = X.pull(self.url, TOKEN, str(into))
        self.assertEqual((r['fetched'], r['unchanged']), (0, 3), 'a repeat copies nothing')
        (self.st / 'owner_control' / 'review' / 'notes.jsonl').write_text('{"seq": 1}\n{"seq": 2}\n')      # a late note
        r = X.pull(self.url, TOKEN, str(into))
        self.assertEqual((r['fetched'], r['unchanged']), (1, 2))
        self.assertEqual((into / 'store' / 'owner_control' / 'review' / 'notes.jsonl').read_text().count('\n'), 2)
        self.assertEqual([p for p in into.rglob('*.partial')], [])

    def test_a_corrupted_transfer_or_a_hostile_manifest_is_a_failure_not_a_copy(self):
        into = Path(self.tmp.name) / 'copy2'
        r0 = X.pull(self.url, TOKEN, str(into))
        self.assertTrue(r0['ok'])
        p = into / 'evidence' / 'a.json'
        p.write_text('tampered locally')
        r = X.pull(self.url, TOKEN, str(into))
        self.assertTrue(r['ok'] and r['fetched'] == 1, 'a differing local file is replaced by the verified one')
        self.assertEqual(p.read_text(), '{"a": 1}')
        with self.assertRaises(SystemExit):
            X.pull(self.url, 'nope' * 12, str(Path(self.tmp.name) / 'copy3'))
        # a manifest naming a path outside the target is refused by the client
        self.assertFalse(X.allowed_rel('../x'))
        self.assertFalse(X.allowed_rel('/abs'))
        self.assertTrue(X.allowed_rel('evidence/a.json'))


if __name__ == '__main__':
    unittest.main()

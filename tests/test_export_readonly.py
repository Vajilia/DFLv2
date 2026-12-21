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

    def test_pull_stages_generations_links_what_is_unchanged_and_never_leaves_a_half_file(self):
        into = Path(self.tmp.name) / 'copy'
        r = X.pull(self.url, TOKEN, str(into))
        self.assertTrue(r['ok'] and r['promoted'], r)
        self.assertEqual((r['fetched'], r['linked']), (3, 0))
        g1 = X.current_generation(str(into))
        self.assertEqual((Path(g1) / 'evidence' / 'sub' / 'b.txt').read_text(), 'bee')
        r = X.pull(self.url, TOKEN, str(into))
        self.assertTrue(r['ok'] and not r['promoted'] and r['fetched'] == 0, 'a repeat makes no new generation')
        self.assertEqual(X.current_generation(str(into)), g1)
        (self.st / 'owner_control' / 'review' / 'notes.jsonl').write_text('{"seq": 1}\n{"seq": 2}\n')      # a late note
        r = X.pull(self.url, TOKEN, str(into))
        self.assertEqual((r['fetched'], r['linked'], r['promoted']), (1, 2, True))
        g2 = X.current_generation(str(into))
        self.assertNotEqual(g1, g2)
        self.assertEqual((Path(g2) / 'store' / 'owner_control' / 'review' / 'notes.jsonl').read_text().count('\n'), 2)
        self.assertEqual((Path(g1) / 'store' / 'owner_control' / 'review' / 'notes.jsonl').read_text().count('\n'), 1, 'the earlier generation is untouched')
        self.assertEqual([p for p in into.rglob('*.partial')], [])
        self.assertEqual(oct((Path(g2) / 'evidence' / 'a.json').stat().st_mode & 0o777), '0o444')

    def test_a_tampered_or_hostile_copy_is_a_failure_not_a_copy_and_the_url_is_checked_before_the_token_is_sent(self):
        into = Path(self.tmp.name) / 'copy2'
        self.assertTrue(X.pull(self.url, TOKEN, str(into))['ok'])
        g1 = X.current_generation(str(into))
        a = Path(g1) / 'evidence' / 'a.json'
        os.chmod(a, 0o644)
        a.write_text('tampered locally')
        (self.ev / 'c.txt').write_text('new file')
        r = X.pull(self.url, TOKEN, str(into))
        self.assertTrue(r['ok'] and r['fetched'] == 2, 'a differing earlier file is fetched again, not linked: %r' % r)
        self.assertEqual((Path(X.current_generation(str(into))) / 'evidence' / 'a.json').read_text(), '{"a": 1}')
        with self.assertRaises(SystemExit):
            X.pull(self.url, 'nope' * 12, str(Path(self.tmp.name) / 'copy3'))
        self.assertFalse(X.allowed_rel('../x'))
        self.assertFalse(X.allowed_rel('/abs'))
        self.assertTrue(X.allowed_rel('evidence/a.json'))

    def test_only_cleartext_loopback_is_allowed_and_nothing_is_sent_to_anything_else(self):
        seen = []
        real = http.client.HTTPConnection.request
        http.client.HTTPConnection.request = lambda *a, **k: seen.append(a)
        try:
            for bad in ('https://127.0.0.1:%d' % self.port, 'http://192.0.2.1:80', 'http://example.com:80', 'ftp://127.0.0.1:21',
                        'http://user:pw@127.0.0.1:%d' % self.port, 'http://127.0.0.1:%d/x?y=1' % self.port, 'http://127.0.0.1', 'http://[bad'):
                with self.assertRaises(SystemExit, msg=bad):
                    X.pull(bad, TOKEN, str(Path(self.tmp.name) / 'never'))
        finally:
            http.client.HTTPConnection.request = real
        self.assertEqual(seen, [], 'no request, so no credential, left for a refused URL')
        self.assertFalse((Path(self.tmp.name) / 'never').exists())


if __name__ == '__main__':
    unittest.main()

"""The remote-backup client over VERIFIED HTTPS, on loopback only: a disposable test CA, a stand-in access layer with a machine (service-token) policy, and the read-only export route behind it.
Nothing here contacts an external service. Cleartext loopback fixtures stay in tests/test_export_readonly.py."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'tests'))
import access_machine_standin as AM
import credential_binding as CB
import export_readonly as X
import tls_fixture as TF

TOKEN = 'export-bearer-token-0123456789abcdef'
AID = 'machine-id-0123456789abcdef'
ASECRET = 'machine-secret-fedcba9876543210'
SECRETS = (TOKEN, AID, ASECRET)


def private(path, text):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        f.write(text + '\n')
    return path


class Https(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.certs = tempfile.mkdtemp(prefix='dfl-tls-')
        cls.ca = TF.CA(cls.certs)
        cls.other_ca = TF.CA(cls.certs, 'Unrelated CA')
        cls.good = cls.ca.issue('good')
        cls.wrong_host = cls.ca.issue('wronghost', dns=('other.test',), ips=())
        cls.expired = cls.ca.issue('expired', expired=True)
        cls.untrusted = cls.other_ca.issue('untrusted')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.certs, ignore_errors=True)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.src = t / 'src'
        (self.src / 'sub').mkdir(parents=True)
        (self.src / 'a.txt').write_text('alpha\n')
        (self.src / 'sub' / 'b.txt').write_text('bravo\n')
        (self.src / 'big.bin').write_bytes(os.urandom(300_000))
        self.paths = (str(t / 'export.token'), str(t / 'access.id'), str(t / 'access.secret'))
        self.token_file, self.id_file, self.secret_file = self.paths
        self.nb = time.time() - 60
        self.into = str(t / 'copy')
        self.up_hits = []
        srv = X.serve([str(self.src)], private(str(t / 'server.token'), TOKEN))       # the export route's own copy of its token (the client's files are the bound ones)
        orig = srv.RequestHandlerClass.do_GET

        def counted(h):
            self.up_hits.append(h.path.split('?')[0])
            return orig(h)
        srv.RequestHandlerClass.do_GET = counted
        self.up = srv
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.now = [time.time()]
        self.tokens = AM.Tokens(clock=lambda: self.now[0])
        self.tokens.add(AID, ASECRET, 3600)
        self.sink = AM.Sink()
        self.gate = None
        self.gates = []

    def tearDown(self):
        for g in self.gates:
            g.stop()
        self.sink.stop()
        self.up.shutdown(); self.up.server_close()
        self.tmp.cleanup()

    def bind(self, url, not_after=None, nb=None, token_origin=None):
        o = CB.origin_of(url)
        na = not_after or (self.nb + 86400)
        CB.write(self.token_file, 'export_token', token_origin or o, TOKEN, nb or self.nb, na)
        CB.write(self.id_file, 'machine_id', o, AID, nb or self.nb, na)
        CB.write(self.secret_file, 'machine_secret', o, ASECRET, nb or self.nb, na)

    def start(self, cert=None, fault=None):
        cf, kf = cert or self.good
        g = AM.Gate(self.up.server_address[:2], self.tokens, 'http://127.0.0.1:%d/login' % self.sink.port, cf, kf, fault=fault).start()
        self.gates.append(g)
        self.gate = g
        url = 'https://localhost:%d' % g.port
        self.bind(url)
        return url

    def pull(self, url, ca=None, **kw):
        return X.pull(url, TOKEN, self.into, ca_file=ca or self.ca.ca_file, access={'id': AID, 'secret': ASECRET}, **kw)

    def refused(self, url, ca=None, token=TOKEN, access=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), self.assertRaises(SystemExit) as cm:
            X.pull(url, token, self.into, ca_file=ca or self.ca.ca_file, access=access if access is not None else {'id': AID, 'secret': ASECRET})
        self.text = str(cm.exception) + out.getvalue()
        for s in SECRETS:
            self.assertNotIn(s, self.text, 'a credential appeared in a refusal message')
        return str(cm.exception)

    def current(self):
        return X.current_generation(self.into)

    def tree(self, top):
        return {r: X.sha(os.path.join(top, r)) for r in X._walk_files(top)}      # digests, so a failure prints short lines, not binary

    def source_tree(self):
        return {'src/' + r: h for r, h in self.tree(str(self.src)).items()}      # the route serves a folder under its own name

    # ---- the good path ----
    def test_a_verified_https_pull_with_both_credentials_stages_verifies_and_promotes(self):
        url = self.start()
        r = self.pull(url)
        self.assertTrue(r['ok'] and r['promoted'], r)
        self.assertEqual(self.tree(self.current()), self.source_tree())
        self.assertEqual(self.gate.counts['forwarded'], 1 + 3)
        for s in SECRETS:
            self.assertNotIn(s, json.dumps(r))
            self.assertFalse(any(s in line for line in self.gate.log), 'a credential reached the gate log')

    # ---- TLS refusals: nothing authenticated reaches the gate or the export route ----
    def _tls_refusal(self, cert, ca, want):
        url = self.start(cert)
        msg = self.refused(url, ca=ca)
        self.assertIn(want, msg)
        self.assertEqual(self.gate.counts['requests'], 0, 'no request (and so no credential) went over an unverified channel')
        self.assertEqual(self.up_hits, [])
        self.assertFalse(os.path.exists(self.into) and os.listdir(self.into), 'nothing was staged')

    def test_an_untrusted_certificate_is_refused_before_any_credential_is_sent(self):
        self._tls_refusal(self.untrusted, self.ca.ca_file, 'not trusted')

    def test_a_certificate_for_another_host_name_is_refused(self):
        self._tls_refusal(self.wrong_host, self.ca.ca_file, 'not for this host name')

    def test_an_expired_certificate_is_refused(self):
        self._tls_refusal(self.expired, self.ca.ca_file, 'expired')

    def test_a_server_certificate_is_not_trusted_just_because_a_different_ca_file_is_given(self):
        self._tls_refusal(self.good, self.other_ca.ca_file, 'not trusted')

    # ---- access layer refusals ----
    def test_an_expired_machine_credential_gets_a_sign_in_redirect_that_is_not_followed_and_nothing_is_forwarded(self):
        url = self.start()
        self.now[0] += 7200
        msg = self.refused(url)
        self.assertIn('redirected', msg)
        self.assertEqual(self.gate.counts['authenticated'], 0)
        self.assertEqual(self.up_hits, [])
        time.sleep(0.3)
        self.assertEqual(self.sink.seen, [], 'the redirect target received nothing: no request, no credential')

    def test_a_revoked_machine_token_is_refused_by_the_access_layer_and_the_export_route_is_never_reached(self):
        url = self.start()
        self.tokens.revoke(AID)
        msg = self.refused(url)
        self.assertIn('revoked', msg)
        self.assertEqual(self.up_hits, [])

    def test_a_wrong_machine_secret_is_a_redirect_refusal_and_never_reaches_the_export_route(self):
        url = self.start()
        msg = self.refused(url, access={'id': AID, 'secret': 'x' * 32})
        self.assertIn('redirected', msg)
        self.assertEqual(self.up_hits, [])
        self.assertEqual(self.sink.seen, [])

    def test_a_valid_machine_credential_does_not_replace_the_export_token(self):
        url = self.start()
        msg = self.refused(url, token='wrong-export-token-0123456789abcdef')
        self.assertIn('export route refused the export token', msg)
        self.assertEqual(self.up_hits, ['/manifest'], 'the access layer let it through; the export route itself said no')

    def test_the_two_credentials_must_be_separate_secrets_and_cleartext_never_carries_the_machine_credential(self):
        url = self.start()
        with self.assertRaises(SystemExit) as cm:
            X.pull(url, ASECRET, self.into, ca_file=self.ca.ca_file, access={'id': AID, 'secret': ASECRET})
        self.assertIn('separate', str(cm.exception))
        with self.assertRaises(SystemExit) as cm:
            X.pull(url, TOKEN, self.into, ca_file=self.ca.ca_file, access=None)
        self.assertIn('machine credential', str(cm.exception))
        with self.assertRaises(SystemExit) as cm:
            X.pull('http://127.0.0.1:%d' % self.up.server_address[1], TOKEN, self.into, access={'id': AID, 'secret': ASECRET})
        self.assertIn('cleartext', str(cm.exception))
        self.assertEqual(self.gate.counts['requests'], 0)
        for bad in ('https://user:pw@localhost:1', 'https://localhost:1/x', 'https://localhost:1/?a=b', 'ftp://localhost', 'http://example.com:80'):
            with self.assertRaises(SystemExit):
                X.pull(bad, TOKEN, self.into, ca_file=self.ca.ca_file, access={'id': AID, 'secret': ASECRET})

    # ---- interrupted transfer, verified retry, last good generation, restore ----
    def test_an_interrupted_transfer_keeps_the_last_good_generation_and_a_verified_retry_then_promotes_and_restores(self):
        url = self.start()
        first = self.pull(url)
        self.assertTrue(first['ok'])
        good1 = self.current()
        before = self.tree(good1)
        (self.src / 'a.txt').write_text('alpha, changed\n')
        (self.src / 'big.bin').write_bytes(os.urandom(300_000))
        cut = {'on': True}

        def fault(path, n):
            return ('cut', 100_000) if cut['on'] and 'big.bin' in path else None
        self.gate.stop(); self.gates.remove(self.gate)
        url = self.start(fault=fault)
        r = self.pull(url)
        self.assertFalse(r['ok'])
        self.assertTrue(r.get('interrupted'), r)
        self.assertFalse(r['promoted'])
        self.assertEqual(self.current(), good1, 'CURRENT is still the last good generation')
        self.assertEqual(self.tree(good1), before, 'the last good generation is unchanged byte for byte')
        gens = os.listdir(os.path.join(self.into, 'generations'))
        self.assertTrue(any(g.endswith('.staging') for g in gens), gens)
        cut['on'] = False                                                           # the retry
        r2 = self.pull(url)
        self.assertTrue(r2['ok'] and r2['promoted'], r2)
        self.assertNotEqual(self.current(), good1)
        self.assertEqual(self.tree(self.current()), self.source_tree())
        self.assertEqual(self.tree(good1), before, 'the earlier generation is still there and unchanged')
        restored = os.path.join(self.tmp.name, 'restored')                          # restore = copy the CURRENT generation back out and compare it with the source
        shutil.copytree(self.current(), restored)
        self.assertEqual(self.tree(restored), self.source_tree())

    # ---- real command line: files only, no secrets on the command line or in any output ----
    def _cli(self, url, ca, id_file=None):
        cmd = [sys.executable, '-I', str(ROOT / 'tools/export_readonly.py'), 'pull', '--url', url, '--token-file', self.token_file, '--ca-file', ca,
               '--access-id-file', id_file or self.id_file, '--access-secret-file', self.secret_file, '--into', self.into]
        return subprocess.run(cmd, capture_output=True, text=True, timeout=60, env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))

    def test_the_command_line_takes_secrets_from_private_files_and_prints_none_of_them(self):
        url = self.start()
        p = self._cli(url, self.ca.ca_file)
        self.assertEqual(p.returncode, 0, p.stderr)
        for s in SECRETS:
            self.assertNotIn(s, p.stdout + p.stderr)
        bad = self._cli(url, self.other_ca.ca_file)
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn('not trusted', bad.stdout + bad.stderr)
        for s in SECRETS:
            self.assertNotIn(s, bad.stdout + bad.stderr)
        os.chmod(self.id_file, 0o644)
        loose = self._cli(url, self.ca.ca_file)
        self.assertNotEqual(loose.returncode, 0)
        self.assertIn('private', loose.stdout + loose.stderr)
        self.assertNotIn(AID, loose.stdout + loose.stderr)

    # ---- credentials are bound to one approved origin and expire ----
    def _cli_text(self, url, ca=None):
        p = self._cli(url, ca or self.ca.ca_file)
        return p.returncode, p.stdout + p.stderr

    def test_a_credential_bound_to_another_origin_is_refused_before_any_connection(self):
        url = self.start()
        other = self.start()                                                       # a second gate: a different port is a different origin
        self.assertNotEqual(url, other)
        self.bind(other)                                                           # the files are now bound to the SECOND origin
        before = self.gates[0].counts['requests']
        code, text = self._cli_text(url)                                           # ... and are used against the FIRST
        self.assertNotEqual(code, 0)
        self.assertIn('bound to', text)
        self.assertEqual(self.gates[0].counts['requests'], before, 'nothing was sent to the wrong origin')
        for s in SECRETS:
            self.assertNotIn(s, text)
        self.bind(url, token_origin='https://localhost:1')                         # one of the three bound elsewhere
        code, text = self._cli_text(url)
        self.assertNotEqual(code, 0)
        self.assertIn('bound to', text)
        self.assertEqual(self.gates[0].counts['requests'], before)

    def test_an_expired_not_yet_valid_overlong_or_plain_credential_is_refused_locally(self):
        url = self.start()
        n = self.gate.counts['requests']
        self.bind(url, not_after=time.time() - 5)
        code, text = self._cli_text(url)
        self.assertNotEqual(code, 0)
        self.assertIn('expired', text)
        self.bind(url, nb=time.time() + 3600, not_after=time.time() + 7200)
        self.assertIn('not valid yet', self._cli_text(url)[1])
        self.bind(url, nb=time.time() - 60, not_after=time.time() + 40 * 86400)
        self.assertIn('longer than', self._cli_text(url)[1])
        private(self.token_file, TOKEN)                                            # a plain, unbound secret file
        self.assertIn('not a bound credential', self._cli_text(url)[1])
        self.assertEqual(self.gate.counts['requests'], n, 'nothing was sent in any of these cases')
        for s in SECRETS:
            self.assertNotIn(s, self._cli_text(url)[1])

    def test_a_credential_file_of_the_wrong_kind_is_refused_before_any_connection(self):
        url = self.start()
        n = self.gate.counts['requests']
        shutil.copy(self.secret_file, self.id_file)                                # the secret file given where the id is expected
        os.chmod(self.id_file, 0o600)
        code, text = self._cli_text(url)
        self.assertNotEqual(code, 0)
        self.assertIn("not 'machine_id'", text)
        self.assertEqual(self.gate.counts['requests'], n)
        self.assertNotIn(ASECRET, text)

    def test_a_rotated_credential_works_and_the_old_one_is_then_revoked_at_the_gate(self):
        url = self.start()
        self.assertEqual(self._cli_text(url)[0], 0)
        self.tokens.add('machine-id-rotated-0123456789', 'machine-secret-rotated-0123456789', 3600)        # a new credential, valid alongside the old one
        o = CB.origin_of(url)
        CB.write(self.id_file, 'machine_id', o, 'machine-id-rotated-0123456789', self.nb, self.nb + 86400)
        CB.write(self.secret_file, 'machine_secret', o, 'machine-secret-rotated-0123456789', self.nb, self.nb + 86400)
        self.assertEqual(self._cli_text(url)[0], 0, 'the new credential is verified by a real pull first')
        self.tokens.revoke(AID)                                                    # only then is the old one revoked
        self.assertEqual(self._cli_text(url)[0], 0, 'the new credential is unaffected')
        CB.write(self.id_file, 'machine_id', o, AID, self.nb, self.nb + 86400)
        CB.write(self.secret_file, 'machine_secret', o, ASECRET, self.nb, self.nb + 86400)
        code, text = self._cli_text(url)
        self.assertNotEqual(code, 0)
        self.assertIn('revoked', text)

    def test_the_gate_and_the_export_route_write_no_credential_into_any_log(self):
        url = self.start()
        self.pull(url)
        self.tokens.revoke(AID)
        with self.assertRaises(SystemExit):
            self.pull(url)
        blob = '\n'.join(self.gate.log)
        for s in SECRETS:
            self.assertNotIn(s, blob)


if __name__ == '__main__':
    unittest.main()

"""The ACCESS PHASE dry run: deploy/rehearsal/access_gate.sh from a CLEAN, TOOLS-ONLY layout (two Python tools, the scripts and the two Caddy templates: no src/, no site/, no store, no league, no package,
no daemon, no systemd), with recording stand-ins for caddy and systemctl and a STAND-IN HTTPS server (not Caddy). Then the roots are switched and the gate is run again.
What this proves: the script's order, refusals and rollbacks, and that nothing but the tools is needed. What it does not prove: anything about real Caddy (tests/test_caddy_integration.py, run on the host)."""
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
import rehearsal_tls_standin as S
from test_render_rehearsal_caddy import make_pair, GOOD
sys.path.insert(0, str(ROOT / 'tools'))
import render_rehearsal_caddy as R

HOST = '8.8.8.8'


def stub(path, body):
    Path(path).write_text('#!/bin/sh\n' + body)
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)



def as_root(test, argv, env):
    """The cases that switch ALLOW_NON_ROOT off test what the script does on a real host, which starts after its root guard. A non-root runner is stopped by that guard first ('STOPPED: run as root'),
    so the script is run through passwordless sudo with the same environment; with neither root nor sudo the case is skipped, naming why (found 2026-12-30: CI failed both cases for this reason alone)."""
    if os.geteuid() == 0:
        return argv, env
    if not shutil.which('sudo') or subprocess.run(['sudo', '-n', 'true'], capture_output=True).returncode:
        test.skipTest('needs root or passwordless sudo: the script refuses a non-root user before the check under test')
    return ['sudo', '-n', 'env'] + ['%s=%s' % kv for kv in env.items()] + argv, dict(os.environ)

@unittest.skipUnless(shutil.which('openssl'), 'no openssl')
class AccessPhase(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        # the clean layout: exactly what git archive of tools/ + deploy/rehearsal/ would give, minus everything the access phase does not use
        self.lay = os.path.join(self.d, 'layout')
        os.makedirs(os.path.join(self.lay, 'tools')); os.makedirs(os.path.join(self.lay, 'deploy', 'rehearsal'))
        for n in ('render_rehearsal_caddy.py', 'rehearsal_tls_gate.py'):
            shutil.copy(ROOT / 'tools' / n, os.path.join(self.lay, 'tools', n))
        for n in os.listdir(ROOT / 'deploy' / 'rehearsal'):
            if n in ('access_gate.sh', 'issue_certificate.sh', 'certbot_deploy_hook.sh') or n.endswith('.template'):
                shutil.copy(ROOT / 'deploy' / 'rehearsal' / n, os.path.join(self.lay, 'deploy', 'rehearsal', n))
        self.bin = os.path.join(self.d, 'bin'); os.makedirs(self.bin)
        self.log = os.path.join(self.d, 'calls.log')
        stub(os.path.join(self.bin, 'caddy'), 'echo "caddy $*" >> %s\nexit ${CADDY_RC:-0}\n' % self.log)
        stub(os.path.join(self.bin, 'systemctl'), 'echo "systemctl $*" >> %s\n' % self.log)
        self.conf = os.path.join(self.d, 'caddy', 'conf.d'); os.makedirs(self.conf)
        Path(self.d, 'caddy', 'Caddyfile').write_text(R.render_toplevel())
        self.tls = os.path.join(self.d, 'tls'); make_pair(os.path.join(self.tls, HOST), HOST)
        self.auth = os.path.join(self.d, 'auth.caddy'); Path(self.auth).write_text(GOOD); os.chmod(self.auth, 0o640)
        self.access = os.path.join(self.d, 'access')
        self.cert, self.key = S.make_cert(self.d, names='DNS:localhost,IP:127.0.0.1')

    def serve(self, mode):
        srv = S.start(mode, self.cert, self.key)
        self.addCleanup(srv.server_close); self.addCleanup(srv.shutdown)
        return 'https://127.0.0.1:%d' % srv.server_address[1]

    def sh(self, action, url, basic=S.USER + ':' + S.PW, **env):
        e = dict(os.environ, PATH=self.bin + os.pathsep + os.environ['PATH'], ALLOW_NON_ROOT='1', HOST=HOST, TLS_DIR=self.tls, AUTH_FILE=self.auth, ACCESS_ROOT=self.access,
                 CADDY_DIR=os.path.join(self.d, 'caddy'), CADDYFILE=os.path.join(self.d, 'caddy', 'Caddyfile'), CHECK_URL=url, CAFILE=self.cert, HTTP_PORT='1', WAIT_S='0',
                 DFL_REHEARSAL_BASIC=basic)
        e.update(env)
        argv = ['sh', os.path.join(self.lay, 'deploy', 'rehearsal', 'access_gate.sh'), action]
        if e.get('ALLOW_NON_ROOT') != '1':
            argv, e = as_root(self, argv, e)                                   # the real-host cases only mean something once the script's own root guard is passed
        return subprocess.run(argv, capture_output=True, text=True, env=e, timeout=120)

    def calls(self):
        return Path(self.log).read_text() if os.path.exists(self.log) else ''

    def snippet(self):
        return os.path.join(self.conf, 'dflv2-rehearsal.caddy')

    def test_the_layout_really_is_tools_only(self):
        have = set()
        for dp, dn, fn in os.walk(self.lay):
            have.update(os.path.relpath(os.path.join(dp, f), self.lay) for f in fn)
        for banned in ('src', 'site', 'docs', 'tests', 'PACKAGE.json', 'store.tar.gz', 'requirements.txt'):
            self.assertFalse(any(h == banned or h.startswith(banned + os.sep) for h in have), banned)
        self.assertLessEqual(len([h for h in have if h.startswith('tools')]), 2)

    def test_up_with_inert_roots_passes_and_leaves_one_private_block_and_nothing_else(self):
        url = self.serve('closed')
        r = self.sh('up', url)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('ACCESS GATE PASSED', r.stdout)
        text = Path(self.snippet()).read_text()
        self.assertIn('import ' + self.auth, text)
        self.assertIn('tls %s/%s/fullchain.pem' % (self.tls, HOST), text)
        self.assertIn(self.access + '/feed', text); self.assertIn(self.access + '/site', text)
        self.assertEqual(sorted(os.listdir(os.path.join(self.access, 'feed'))), [], 'the dummy file is removed again')
        self.assertEqual(os.listdir(os.path.join(self.access, 'site')), ['index.html'])
        calls = self.calls()
        self.assertIn('caddy validate', calls); self.assertEqual(calls.count('systemctl reload caddy'), 1); self.assertNotIn('restart', calls)
        self.assertNotIn(S.PW, r.stdout + r.stderr + text)

    def test_an_open_server_fails_the_gate_and_the_block_is_taken_out_again(self):
        r = self.sh('up', self.serve('open'))
        self.assertEqual(r.returncode, 7, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(self.snippet()))
        self.assertEqual(self.calls().count('systemctl reload caddy'), 2, 'reloaded once to install, once to take it out')

    def test_an_untrusted_certificate_is_a_stop_and_no_trust_override_is_accepted_on_a_real_host(self):
        url = self.serve('closed')
        r = self.sh('up', url, CAFILE='')                                         # the system's trust does not know the test certificate
        self.assertEqual(r.returncode, 7, r.stdout + r.stderr)
        r = self.sh('up', url, ALLOW_NON_ROOT='', CAFILE=self.cert)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn('stop', r.stderr)

    def test_refusals_change_nothing(self):
        url = self.serve('closed')
        os.remove(self.auth)
        r = self.sh('up', url); self.assertEqual(r.returncode, 2); self.assertFalse(os.path.exists(self.snippet()))
        Path(self.auth).write_text(GOOD); os.chmod(self.auth, 0o640)
        r = self.sh('up', url, basic=''); self.assertEqual(r.returncode, 2); self.assertIn('DFL_REHEARSAL_BASIC', r.stderr)
        r = self.sh('up', url, TLS_DIR=os.path.join(self.d, 'nowhere')); self.assertEqual(r.returncode, 6)
        r = self.sh('up', url, FEED_ROOT='/srv/dflv2/feed', SITE_ROOT='/srv/dflv2/site', ALLOW_REAL_ROOTS='1'); self.assertEqual(r.returncode, 2)
        r = self.sh('up', url, FEED_ROOT=self.d + '/other-feed', SITE_ROOT=self.d + '/other-site'); self.assertEqual(r.returncode, 2, 'other roots need ALLOW_REAL_ROOTS=1')
        r = self.sh('up', url, CADDY_RC='1'); self.assertEqual(r.returncode, 6)
        self.assertFalse(os.path.exists(self.snippet()))
        self.assertNotIn('reload', self.calls())
        os.makedirs(os.path.join(self.access, 'feed'), exist_ok=True); Path(self.access, 'feed', 'latest.json').write_text('{}')
        r = self.sh('up', url); self.assertEqual(r.returncode, 2); self.assertIn('inert', r.stderr)

    def test_switching_roots_runs_the_gate_again_anonymous_and_authenticated(self):
        url = self.serve('closed')
        self.assertEqual(self.sh('up', url).returncode, 0)
        before = Path(self.snippet()).read_text()
        real_feed, real_site = os.path.join(self.d, 'srv', 'dflv2-rehearsal', 'feed'), os.path.join(self.d, 'srv', 'dflv2-rehearsal', 'site')
        os.makedirs(real_feed); os.makedirs(real_site)
        r = self.sh('up', url, FEED_ROOT=real_feed, SITE_ROOT=real_site, ALLOW_REAL_ROOTS='1')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        after = Path(self.snippet()).read_text()
        self.assertNotEqual(before, after)
        self.assertIn(real_feed, after); self.assertNotIn(self.access + '/feed', after)
        self.assertEqual(os.listdir(real_feed), [], 'the dummy file is removed from the real feed again')
        # a switch that the gate does not like puts the PREVIOUS (inert) block back
        r = self.sh('up', self.serve('open'), FEED_ROOT=real_feed, SITE_ROOT=real_site, ALLOW_REAL_ROOTS='1')
        self.assertEqual(r.returncode, 7)
        self.assertEqual(Path(self.snippet()).read_text(), after)
        self.assertEqual(os.listdir(real_feed), [])

    def test_wrong_credentials_in_the_environment_fail_the_authenticated_half(self):
        r = self.sh('up', self.serve('closed'), basic='viewer:not-the-password')
        self.assertEqual(r.returncode, 7, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(self.snippet()))

    def test_down_removes_the_block_and_the_dummy_file(self):
        url = self.serve('closed')
        self.assertEqual(self.sh('up', url).returncode, 0)
        r = self.sh('down', url)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(self.snippet()))


if __name__ == '__main__':
    unittest.main()

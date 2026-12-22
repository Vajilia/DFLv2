"""deploy/rehearsal/issue_certificate.sh and certbot_deploy_hook.sh against a scratch tree, with recording stand-ins for certbot, caddy and systemctl.
NO certificate authority is contacted and no real Caddy runs: the 'issued' pair is made here with a local test CA (openssl) and is labelled as such. These tests prove the
script's ordering, refusals and rollbacks; they do not prove that Let's Encrypt issues for the pinned Certbot or that Caddy accepts the block (that is the gate on the host)."""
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
from test_render_rehearsal_caddy import make_pair
DEPLOY = ROOT / 'deploy' / 'rehearsal'
HOST = '8.8.8.8'


def stub(path, body):
    Path(path).write_text('#!/bin/sh\n' + body)
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)


@unittest.skipUnless(shutil.which('openssl'), 'no openssl')
class Issuance(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.bin = os.path.join(self.d, 'bin'); os.makedirs(self.bin)
        self.log = os.path.join(self.d, 'calls.log')
        self.live = os.path.join(self.d, 'live')
        stub(os.path.join(self.bin, 'caddy'), 'echo "caddy $*" >> %s\nexit ${CADDY_RC:-0}\n' % self.log)
        stub(os.path.join(self.bin, 'systemctl'), 'echo "systemctl $*" >> %s\n' % self.log)
        # a stand-in Certbot: version from CERTBOT_VERSION; 'certonly' records its arguments, 'issues' a pair from a local test CA into $LIVE/<lineage>, then runs the deploy hook the way Certbot does
        stub(os.path.join(self.bin, 'certbot'),
             'if [ "$1" = --version ]; then echo "certbot ${CERTBOT_VERSION:-5.4.0}"; exit 0; fi\n'
             'echo "certbot $*" >> %s\n'
             '[ "${CERTBOT_RC:-0}" = 0 ] || exit "$CERTBOT_RC"\n'
             'lin=""; hook=""; while [ $# -gt 0 ]; do case "$1" in --cert-name) lin="$2";; --deploy-hook) hook="$2";; esac; shift; done\n'
             'mkdir -p %s/$lin && cp %s/pair/fullchain.pem %s/pair/privkey.pem %s/$lin/ && chmod 600 %s/$lin/privkey.pem\n'
             'RENEWED_LINEAGE=%s/$lin sh -c "$hook"\n' % (self.log, self.live, self.d, self.d, self.live, self.live, self.live))
        make_pair(os.path.join(self.d, 'pair'), HOST)
        self.lay = os.path.join(self.d, 'layout')                          # tools-only: two tools, the scripts and templates; no package, no repo/ folder
        os.makedirs(os.path.join(self.lay, 'tools')); os.makedirs(os.path.join(self.lay, 'deploy', 'rehearsal'))
        for n in ('render_rehearsal_caddy.py',):
            shutil.copy(ROOT / 'tools' / n, os.path.join(self.lay, 'tools', n))
        for n in os.listdir(DEPLOY):
            if n.endswith('.sh') or n.endswith('.template'):
                shutil.copy(DEPLOY / n, os.path.join(self.lay, 'deploy', 'rehearsal', n))
        self.conf = os.path.join(self.d, 'caddy', 'conf.d'); os.makedirs(self.conf)
        Path(self.d, 'caddy', 'Caddyfile').write_text('import /etc/caddy/conf.d/*.caddy\n')
        self.web = os.path.join(self.d, 'var', 'lib', 'dfl-acme', 'webroot')
        self.tls = os.path.join(self.d, 'etc-dfl-tls')
        self.acc = os.path.join(self.d, 'le-accounts')
        for srv in ('acme-v02.api.letsencrypt.org', 'acme-staging-v02.api.letsencrypt.org'):
            os.makedirs(os.path.join(self.acc, srv, 'directory', 'owner-registered-account'))

    def run_sh(self, **env):
        e = dict(os.environ, PATH=self.bin + os.pathsep + os.environ['PATH'], ALLOW_NON_ROOT='1', HOST=HOST, CERT_MODE='production', WEBROOT=self.web.replace(self.d, '/tmp/' + os.path.basename(self.d), 1),
                 TLS_DIR=self.tls, CADDY_GROUP='root', LE_ACCOUNTS=self.acc, CADDY_DIR=os.path.join(self.d, 'caddy'), CADDYFILE=os.path.join(self.d, 'caddy', 'Caddyfile'), CERTBOT='certbot')
        e.update(env)
        return subprocess.run(['sh', os.path.join(self.lay, 'deploy', 'rehearsal', 'issue_certificate.sh')], capture_output=True, text=True, env=e)

    def calls(self):
        return Path(self.log).read_text() if os.path.exists(self.log) else ''

    def block(self):
        return os.path.join(self.conf, 'dflv2-acme80.caddy')

    def test_production_issuance_in_order_with_the_deploy_hook_and_a_checked_pair(self):
        r = self.run_sh()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        calls = self.calls().splitlines()
        i_validate = next(i for i, c in enumerate(calls) if c.startswith('caddy validate'))
        i_reload = next(i for i, c in enumerate(calls) if c == 'systemctl reload caddy')
        i_certbot = next(i for i, c in enumerate(calls) if c.startswith('certbot certonly'))
        self.assertLess(i_validate, i_reload)
        self.assertLess(i_reload, i_certbot, 'the challenge block must be live before Certbot asks the CA')
        cb = calls[i_certbot]
        for want in ('--preferred-profile shortlived', '--webroot', '--ip-address ' + HOST, '--deploy-hook', '--cert-name ' + HOST + ' '):
            self.assertIn(want, cb)
        self.assertNotIn('--staging', cb)
        for never in ('--agree-tos', '--email', '--register-unsafely-without-email', 'register'):
            self.assertNotIn(never, cb, 'the owner accepts the subscriber agreement, never this script')
        self.assertNotIn('restart', self.calls())
        self.assertTrue(os.path.exists(os.path.join(self.tls, HOST, 'fullchain.pem')))
        self.assertEqual(os.stat(os.path.join(self.tls, HOST, 'privkey.pem')).st_mode & 0o777, 0o640)
        self.assertIn('challenge block installed', r.stdout)
        self.assertIn('PRODUCTION pair installed', r.stdout)
        text = Path(self.block()).read_text()
        code = '\n'.join(ln for ln in text.splitlines() if not ln.lstrip().startswith('#'))
        self.assertIn('http://' + HOST, code)
        for word in ('feed', 'site', 'private', 'monitor', 'auth', 'log'):
            self.assertNotIn(word, code.replace('dfl-acme', ''), word)

    def test_staging_is_named_apart_and_says_it_is_not_trusted(self):
        r = self.run_sh(CERT_MODE='staging')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('--staging', self.calls())
        self.assertNotIn('--agree-tos', self.calls())
        self.assertIn('--cert-name %s-staging' % HOST, self.calls())
        self.assertIn('NOT trusted', r.stdout)
        self.assertTrue(os.path.exists(os.path.join(self.tls, HOST, 'fullchain.pem')), 'the hook strips the -staging suffix: same place as the real pair, replaced by it later')

    def test_certbot_too_old_or_missing_changes_nothing(self):
        for v in ('5.3.9', '4.9.0', 'x'):
            r = self.run_sh(CERTBOT_VERSION=v)
            self.assertEqual(r.returncode, 3, (v, r.stdout + r.stderr))
        self.assertFalse(os.path.exists(self.block()))
        self.assertNotIn('reload', self.calls())
        r = self.run_sh(CERTBOT='no-such-certbot')
        self.assertEqual(r.returncode, 3)
        for v in ('5.4.0', '5.10.2', '6.0.0'):
            self.assertEqual(self.run_sh(CERTBOT_VERSION=v).returncode, 0, v)
            shutil.rmtree(self.tls, ignore_errors=True)

    def test_bad_hosts_modes_and_webroots_are_refused_before_any_change(self):
        for env in ({'HOST': '10.0.0.1'}, {'HOST': 'example.org'}, {'CERT_MODE': 'maybe'}, {'WEBROOT': '/srv/dflv2-rehearsal/feed'}, {'WEBROOT': '/etc/caddy'}):
            r = self.run_sh(**env)
            self.assertNotEqual(r.returncode, 0, env)
            self.assertFalse(os.path.exists(self.block()), env)
            self.assertNotIn('reload', self.calls(), env)

    def test_a_webroot_with_other_content_is_refused(self):
        w = self.web.replace(self.d, '/tmp/' + os.path.basename(self.d), 1)
        os.makedirs(w)
        Path(w, 'index.html').write_text('x')
        self.addCleanup(shutil.rmtree, os.path.join('/tmp', os.path.basename(self.d)), True)
        r = self.run_sh()
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(self.block()))
        self.assertNotIn('certbot certonly', self.calls())

    def test_without_the_owners_account_nothing_is_requested_and_nothing_is_registered(self):
        shutil.rmtree(os.path.join(self.acc, 'acme-v02.api.letsencrypt.org'))
        r = self.run_sh()
        self.assertEqual(r.returncode, 11, r.stdout + r.stderr)
        self.assertIn('subscriber agreement', r.stderr)
        self.assertNotIn('certbot certonly', self.calls())
        self.assertNotIn('certbot register', self.calls())
        self.assertFalse(os.path.exists(os.path.join(self.tls, HOST)))
        self.assertEqual(self.run_sh(CERT_MODE='staging').returncode, 0, 'the staging account is separate and exists')

    def test_caddy_rejecting_the_block_removes_it_and_never_asks_the_ca(self):
        r = self.run_sh(CADDY_RC='1')
        self.assertEqual(r.returncode, 6, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(self.block()))
        self.assertNotIn('reload', self.calls())
        self.assertNotIn('certbot certonly', self.calls())

    def test_a_failed_certbot_installs_no_pair(self):
        r = self.run_sh(CERTBOT_RC='1')
        self.assertEqual(r.returncode, 9, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.tls, HOST)))

    def test_a_pair_that_fails_its_checks_never_reaches_caddy(self):
        make_pair(os.path.join(self.d, 'pair'), '1.1.1.1')                      # a certificate for another address
        r = self.run_sh()
        self.assertEqual(r.returncode, 9, r.stdout + r.stderr)                   # the hook refused it, so Certbot's deploy step failed
        self.assertIn('not usable', r.stderr + r.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.tls, HOST)))
        self.assertEqual(self.calls().count('systemctl reload caddy'), 1, 'only the challenge block reload; the bad pair never triggered one')

    def test_a_hook_that_cannot_validate_puts_the_old_pair_back(self):
        self.assertEqual(self.run_sh().returncode, 0)
        before = Path(self.tls, HOST, 'fullchain.pem').read_text()
        make_pair(os.path.join(self.d, 'pair'), HOST)                            # a fresh pair, different key
        r = self.run_sh(CADDY_RC='1')                                            # validation now fails (the challenge block is already in place, so only the hook validates)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(Path(self.tls, HOST, 'fullchain.pem').read_text(), before, 'the previous pair is back')
        self.assertFalse(os.path.exists(os.path.join(self.tls, HOST + '.old')))

    def test_nothing_printed_holds_key_material(self):
        r = self.run_sh()
        self.assertNotIn('PRIVATE KEY', r.stdout + r.stderr + self.calls())


if __name__ == '__main__':
    unittest.main()

"""tools/caddy_tests_receipt.py: a skipped real-Caddy test is never a pass, and a receipt is only as good as its fields. No Caddy runs here."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
TOOL = str(ROOT / 'tools' / 'caddy_tests_receipt.py')


def good(**kw):
    r = {"format": "dfl-caddy-tests-receipt", "ok": True, "commit": "abc", "caddy_version": "v2.x test", "tests_run": 16, "skipped": 0, "failures": 0, "errors": 0, "min_tests": 16, "time": time.time()}
    r.update(kw)
    return r


class Receipt(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(subprocess.run, ['rm', '-rf', self.d])

    def verify(self, rec, *args):
        p = os.path.join(self.d, 'r.json')
        Path(p).write_text(json.dumps(rec) if not isinstance(rec, str) else rec)
        r = subprocess.run([sys.executable, '-I', TOOL, 'verify', p, *args], capture_output=True, text=True)
        os.remove(p)
        return r

    def test_a_complete_receipt_passes(self):
        self.assertEqual(self.verify(good(), '--commit', 'abc').returncode, 0)

    def test_each_weakness_is_refused(self):
        cases = {"skipped": good(skipped=16, ok=False), "one skipped but ok claimed": good(skipped=1), "failures": good(failures=1, ok=False), "too few tests": good(tests_run=7),
                 "not ok": good(ok=False), "no version": good(caddy_version=""), "other commit": good(commit="zzz"), "old": good(time=time.time() - 3 * 86400),
                 "future": good(time=time.time() + 86400), "not json": "nope", "wrong format": good(format="x")}
        for name, rec in cases.items():
            self.assertEqual(self.verify(rec, '--commit', 'abc').returncode, 1, name)
        self.assertEqual(subprocess.run([sys.executable, '-I', TOOL, 'verify', os.path.join(self.d, 'missing.json')], capture_output=True).returncode, 1)

    def test_without_a_caddy_binary_run_refuses_and_writes_nothing(self):
        out = os.path.join(self.d, 'r.json')
        r = subprocess.run([sys.executable, '-I', TOOL, 'run', '--caddy', '/nonexistent/caddy', '--out', out], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertFalse(os.path.exists(out))

    def test_run_with_a_stand_in_that_is_not_caddy_produces_no_passing_receipt(self):
        fake = os.path.join(self.d, 'caddy')
        Path(fake).write_text('#!/bin/sh\necho "not caddy"; exit 1\n'); os.chmod(fake, 0o755)
        out = os.path.join(self.d, 'r.json')
        r = subprocess.run([sys.executable, '-I', TOOL, 'run', '--caddy', fake, '--out', out], capture_output=True, text=True, cwd=str(ROOT), timeout=300)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr[-500:])
        self.assertEqual(self.verify(json.loads(Path(out).read_text()) if os.path.exists(out) else "x").returncode, 1)


if __name__ == '__main__':
    unittest.main()

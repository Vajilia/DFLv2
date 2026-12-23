#!/usr/bin/env python3
"""Proof that the REAL-Caddy tests actually ran and passed on the rehearsal host, before anything is built.

    caddy_tests_receipt.py run --caddy /usr/bin/caddy --out RECEIPT.json [--commit SHA]     (from a checkout of the pinned commit: needs tests/ and tools/; standard library + openssl)
    caddy_tests_receipt.py verify RECEIPT.json [--commit SHA] [--min-tests 16] [--max-age-h 24]

`run` executes tests/test_caddy_integration.py with DFL_CADDY set and writes a receipt ONLY if every test ran (none skipped, none failed, at least --min-tests of them) with the named binary.
A skipped test is NOT a pass: the receipt says ok=false and `verify` refuses it. The receipt holds the binary's version line, the commit, counts and a time: no credentials, no certificate, no key.
install_rehearsal.sh refuses to go on without a verified receipt for its own commit (tests-only bypass: SKIP_CADDY_RECEIPT=1 together with ALLOW_NON_ROOT=1)."""
import argparse
import json
import os
import subprocess
import sys
import time
import unittest

MIN_TESTS = 16
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(caddy, out, commit=None, min_tests=MIN_TESTS):
    if not (os.path.isfile(caddy) and os.access(caddy, os.X_OK)):
        print("FAIL: %s is not an executable file" % caddy)
        return 1
    os.environ["DFL_CADDY"] = caddy
    sys.path.insert(0, ROOT)
    if commit is None:
        r = subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True, text=True)
        commit = r.stdout.strip() if r.returncode == 0 else ""
    v = subprocess.run([caddy, "version"], capture_output=True, text=True, timeout=30)
    version = v.stdout.strip().split("\n")[0] if v.returncode == 0 else ""
    suite = unittest.defaultTestLoader.loadTestsFromName("tests.test_caddy_integration")
    res = unittest.TextTestRunner(stream=sys.stderr, verbosity=1).run(suite)
    ok = bool(version) and bool(commit) and res.wasSuccessful() and not res.skipped and res.testsRun >= min_tests
    receipt = {"format": "dfl-caddy-tests-receipt", "ok": ok, "commit": commit, "caddy_version": version, "tests_run": res.testsRun, "skipped": len(res.skipped),
               "failures": len(res.failures), "errors": len(res.errors), "min_tests": min_tests, "time": time.time()}
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, "w") as f:
        json.dump(receipt, f, indent=1)
    print(("PASS" if ok else "FAIL") + ": %d real-Caddy tests ran, %d skipped, %d failed, %d errors (%s)" % (res.testsRun, len(res.skipped), len(res.failures), len(res.errors), version or "no version"))
    return 0 if ok else 1


def verify(path, commit=None, min_tests=MIN_TESTS, max_age_h=24.0):
    try:
        with open(path) as f:
            r = json.load(f)
    except (OSError, ValueError) as e:
        print("FAIL: no readable receipt (%s)" % e)
        return 1
    bad = []
    if r.get("format") != "dfl-caddy-tests-receipt":
        bad.append("not a receipt")
    if r.get("ok") is not True:
        bad.append("the real-Caddy tests did not all run and pass (ok is not true)")
    if r.get("skipped") != 0 or r.get("failures") != 0 or r.get("errors") != 0:
        bad.append("skipped %s, failures %s, errors %s: all must be 0" % (r.get("skipped"), r.get("failures"), r.get("errors")))
    if not isinstance(r.get("tests_run"), int) or r["tests_run"] < min_tests:
        bad.append("only %s tests ran; at least %d are required" % (r.get("tests_run"), min_tests))
    if not r.get("caddy_version"):
        bad.append("no Caddy version recorded")
    if commit and r.get("commit") != commit:
        bad.append("the receipt is for another commit")
    if not isinstance(r.get("time"), (int, float)) or time.time() - r["time"] > max_age_h * 3600 or r["time"] > time.time() + 300:
        bad.append("the receipt is older than %.0f hours or from the future" % max_age_h)
    for b in bad:
        print("FAIL: " + b)
    if not bad:
        print("PASS: %d real-Caddy tests ran and passed on %s" % (r["tests_run"], r["caddy_version"]))
    return 1 if bad else 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("run"); a.add_argument("--caddy", required=True); a.add_argument("--out", required=True); a.add_argument("--commit"); a.add_argument("--min-tests", type=int, default=MIN_TESTS)
    b = sub.add_parser("verify"); b.add_argument("receipt"); b.add_argument("--commit"); b.add_argument("--min-tests", type=int, default=MIN_TESTS); b.add_argument("--max-age-h", type=float, default=24.0)
    a = p.parse_args(argv)
    if a.cmd == "run":
        return run(a.caddy, a.out, a.commit, a.min_tests)
    return verify(a.receipt, a.commit, a.min_tests, a.max_age_h)


if __name__ == "__main__":
    sys.exit(main())

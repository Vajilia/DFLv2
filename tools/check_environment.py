#!/usr/bin/env python3
"""Checks that a computer can run the DFL experiments reliably (standard library only). Prints pass/fail lines and no simulation results.

  python3 tools/check_environment.py --private-dir /path/to/private/folder

Checks: Python version, optional numpy (needed only for the 22-player engine), writable private folder with owner-only permissions, free disk space,
core count, and a 1-year disposable league whose result must be byte-identical to the one recorded on the reference machine (cross-platform determinism).
The disposable league uses a test seed, never the viewing league's.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXPECTED_ROWS_SHA256 = {1.0: "674422caac59a8ffe5772aebc5eef2af844507a563d8cec746a08eb95987b006", 0.5: "52455cb0e1199c376ec9c1835df440fa4cf32451a130a7bb68954c5c00d68424"}      # seed 990001, 1 year; recorded on the reference machine
SEED, YEARS = 990001, 1


def line(ok, text):
    print(("PASS  " if ok else "FAIL  ") + text)
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--private-dir", required=True)
    a = ap.parse_args()
    ok = True
    ok &= line(sys.version_info >= (3, 11), "Python %d.%d.%d (3.11 or newer expected; developed on 3.13)" % sys.version_info[:3])
    try:
        import numpy
        line(True, "numpy %s present (needed only for the 22-player engine)" % numpy.__version__)
    except ImportError:
        line(True, "numpy absent: fine for the play-level scouting study, required later for the 22-player engine")
    os.makedirs(a.private_dir, exist_ok=True)
    try:
        os.chmod(a.private_dir, 0o700)
    except OSError:
        pass
    mode = os.stat(a.private_dir).st_mode & 0o077
    ok &= line(mode == 0 or os.name == "nt", "private folder is owner-only (on Windows rely on the account's own folder permissions)")
    inside = os.path.abspath(a.private_dir).startswith(ROOT + os.sep)
    ok &= line(not inside, "private folder is outside the repository")
    free_gb = shutil.disk_usage(a.private_dir).free / 1e9
    ok &= line(free_gb >= 5, "free disk %.0f GB (at least 5 GB wanted; much more for long benchmarks)" % free_gb)
    line((os.cpu_count() or 1) >= 2, "%d logical cores" % (os.cpu_count() or 1))
    for mult in (1.0, 0.5):
        with tempfile.TemporaryDirectory(dir=a.private_dir) as d:
            out = os.path.join(d, "r.json")
            t0 = time.time()
            r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "scouting_study.py"), "run", "--seed", str(SEED), "--mult", str(mult), "--years", str(YEARS), "--out", out], capture_output=True, text=True)
            if r.returncode != 0:
                ok &= line(False, "disposable league (arm %s) failed to run" % mult)
                continue
            rows = json.load(open(out))["rows"]
            digest = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
            want = EXPECTED_ROWS_SHA256[mult]
            ok &= line(digest == want, "disposable league (arm %s) is identical to the reference machine's (%.0f s)" % (mult, time.time() - t0))
    print("\nOVERALL: " + ("READY" if ok else "NOT READY - fix the FAIL lines above"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

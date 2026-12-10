#!/usr/bin/env python3
"""Resumable, checkpointed job runner for long experiments (standard library only).

Guarantees
  * Checkpoint per job: a result is written to a temporary file, validated, then moved into place atomically. A killed job leaves nothing that looks complete.
  * Corruption detection: on every start, every finished result is re-validated; a bad one is moved to `.corrupt/` and its job is re-queued.
  * No duplicate work: each job holds an exclusive lock while it runs (two runners, or a runner started twice, never run the same job), and a job with a valid result is skipped.
  * Retry cap: a job that fails `MAX_FAILURES` times is parked and reported, not retried forever.
  * Time budget: `budget` seconds. No new job starts unless it is expected to finish inside the budget, so a session limit does not cut a job in half.
  * Benchmark lease: `lease acquire` stops new jobs from starting and waits until running jobs finish, so timing benchmarks have the machine to themselves. `lease release` resumes.
  * Ledger: `ledger.jsonl` records each completed job (id, seconds, sha256). Reports print counts only, never contents.

Used as a library (`run_jobs`) by experiment scripts, and from the command line for `status` and `lease`.
"""
import argparse
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

MAX_FAILURES = 3
DEFAULT_JOB_SECONDS = 400


class Job:
    """id: unique name. argv: command; the literal token {out} is replaced by the temporary output path. final: file name of the result inside the work directory."""

    def __init__(self, id, argv, final):
        self.id, self.argv, self.final = id, argv, final


def _p(workdir, *parts):
    return os.path.join(workdir, *parts)


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _append_ledger(workdir, rec):
    with open(_p(workdir, "ledger.jsonl"), "a") as f:
        f.write(json.dumps(rec) + "\n")
        f.flush()
        os.fsync(f.fileno())


def _ledger(workdir):
    out = []
    try:
        with open(_p(workdir, "ledger.jsonl")) as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass                      # a half-written last line from a killed process is ignored
    except FileNotFoundError:
        pass
    return out


def _setup(workdir):
    for d in (".locks", ".tmp", ".corrupt", ".failed", ".running"):
        os.makedirs(_p(workdir, d), exist_ok=True)


def audit(workdir, jobs, validate):
    """Re-validate finished results; quarantine bad ones; clear stale temporary files. Returns (valid_ids, corrupt_ids)."""
    _setup(workdir)
    valid, corrupt = set(), []
    for j in jobs:
        path = _p(workdir, j.final)
        if not os.path.exists(path):
            continue
        ok = False
        try:
            ok = bool(validate(j, path))
        except Exception:
            ok = False
        if ok:
            valid.add(j.id)
        else:
            shutil.move(path, _p(workdir, ".corrupt", "%s.%d" % (j.final, int(time.time()))))
            corrupt.append(j.id)
    for name in os.listdir(_p(workdir, ".tmp")):
        try:
            os.remove(_p(workdir, ".tmp", name))
        except OSError:
            pass
    for name in os.listdir(_p(workdir, ".running")):
        try:
            with open(_p(workdir, ".running", name)) as f:
                os.kill(int(f.read().strip() or 0), 0)
        except (OSError, ValueError):
            os.remove(_p(workdir, ".running", name))     # owner process is gone
    return valid, corrupt


def _failures(workdir, job_id):
    return len([n for n in os.listdir(_p(workdir, ".failed")) if n.startswith(job_id + ".")])


def _paused(workdir):
    return os.path.exists(_p(workdir, "PAUSE"))


def _expected_seconds(workdir):
    done = sorted(r["seconds"] for r in _ledger(workdir) if "seconds" in r)
    return done[len(done) // 2] * 1.25 if done else DEFAULT_JOB_SECONDS


def run_jobs(jobs, workdir, validate, workers=2, budget=540, poll=1.0, log=print):
    """Run missing jobs until the budget is used or all are done. Returns {"done", "total", "pending", "parked", "corrupt_found"} (counts only)."""
    t_start = time.time()
    valid, corrupt = audit(workdir, jobs, validate)
    todo = [j for j in jobs if j.id not in valid]
    running = {}                                   # id -> (Popen, lock file object, tmp path, start time, job)
    parked = []

    def finish(jid):
        proc, lockf, tmp, t0, job = running.pop(jid)
        secs = round(time.time() - t0)
        ok = False
        if proc.returncode == 0 and os.path.exists(tmp):
            try:
                ok = bool(validate(job, tmp))
            except Exception:
                ok = False
        if ok:
            os.replace(tmp, _p(workdir, job.final))
            _append_ledger(workdir, {"id": job.id, "seconds": secs, "sha256": _sha(_p(workdir, job.final))})
            valid.add(job.id)
        else:
            if os.path.exists(tmp):
                shutil.move(tmp, _p(workdir, ".failed", "%s.%d.partial" % (job.id, time.time_ns())))
            else:
                open(_p(workdir, ".failed", "%s.%d" % (job.id, time.time_ns())), "w").close()
        try:
            os.remove(_p(workdir, ".running", job.id))
        except OSError:
            pass
        fcntl.flock(lockf, fcntl.LOCK_UN)
        lockf.close()

    queue = list(todo)
    while queue or running:
        for jid in [k for k, v in running.items() if v[0].poll() is not None]:
            finish(jid)
        elapsed = time.time() - t_start
        can_start = (not _paused(workdir)) and len(running) < workers and elapsed + _expected_seconds(workdir) <= budget
        if can_start and queue:
            job = queue.pop(0)
            if job.id in valid:
                continue
            if _failures(workdir, job.id) >= MAX_FAILURES:
                parked.append(job.id)
                continue
            lockf = open(_p(workdir, ".locks", job.id + ".lock"), "w")
            try:
                fcntl.flock(lockf, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                lockf.close()                  # another runner has this job
                continue
            if os.path.exists(_p(workdir, job.final)):     # finished by another runner between audit and now
                fcntl.flock(lockf, fcntl.LOCK_UN)
                lockf.close()
                continue
            tmp = _p(workdir, ".tmp", "%s.%d.json" % (job.id, os.getpid()))
            with open(_p(workdir, ".running", job.id), "w") as f:
                f.write(str(os.getpid()))
            proc = subprocess.Popen([a.replace("{out}", tmp) for a in job.argv], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            running[job.id] = (proc, lockf, tmp, time.time(), job)
            continue
        if not running and (not can_start):
            break                              # nothing running and nothing may start (budget used, or paused)
        time.sleep(poll)
    pending = [j.id for j in jobs if j.id not in valid and j.id not in parked]
    return {"done": len(valid), "total": len(jobs), "pending": len(pending), "parked": len(parked), "corrupt_found": len(corrupt)}


def lease_acquire(workdir, wait=True, timeout=900):
    """Pause new jobs and wait for running ones to end. Returns True once the machine is free of this runner's jobs."""
    _setup(workdir)
    open(_p(workdir, "PAUSE"), "w").close()
    t0 = time.time()
    while wait and time.time() - t0 < timeout:
        live = 0
        for name in os.listdir(_p(workdir, ".running")):
            try:
                with open(_p(workdir, ".running", name)) as f:
                    os.kill(int(f.read().strip() or 0), 0)
                live += 1
            except (OSError, ValueError):
                pass
        if live == 0:
            return True
        time.sleep(2)
    return not wait


def lease_release(workdir):
    try:
        os.remove(_p(workdir, "PAUSE"))
    except FileNotFoundError:
        pass


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("lease")
    s.add_argument("action", choices=["acquire", "release", "status"])
    s.add_argument("--dir", required=True)
    s.add_argument("--timeout", type=int, default=900)
    a = ap.parse_args()
    if a.action == "acquire":
        ok = lease_acquire(a.dir, timeout=a.timeout)
        print("lease acquired" if ok else "lease NOT acquired: jobs still running")
        return 0 if ok else 1
    if a.action == "release":
        lease_release(a.dir)
        print("lease released")
        return 0
    print("paused" if _paused(a.dir) else "running")
    return 0


if __name__ == "__main__":
    sys.exit(main())

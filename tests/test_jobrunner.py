"""Resumable job runner: checkpoints, corruption detection, duplicate protection, retry cap, budget and benchmark lease."""
import fcntl
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import jobrunner as JR


def ok_validate(job, path):
    return json.load(open(path)).get("ok") is True


def make_jobs(wd, n, body='json.dump({"ok": True}, open(sys.argv[1], "w"))'):
    count = os.path.join(wd, "runs.txt")
    code = "import json,sys\nopen(%r,'a').write('x')\n%s" % (count, body)
    return [JR.Job("j%d" % i, [sys.executable, "-c", code, "{out}"], "j%d.json" % i) for i in range(n)]


def runs(wd):
    p = os.path.join(wd, "runs.txt")
    return len(open(p).read()) if os.path.exists(p) else 0


class T(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.wd = self._d.name

    def tearDown(self):
        self._d.cleanup()

    def test_completes_then_skips_finished_work(self):
        jobs = make_jobs(self.wd, 4)
        r = JR.run_jobs(jobs, self.wd, ok_validate, workers=2, budget=1000, poll=0.05)
        self.assertEqual((r["done"], r["pending"]), (4, 0))
        self.assertEqual(runs(self.wd), 4)
        r = JR.run_jobs(jobs, self.wd, ok_validate, workers=2, budget=1000, poll=0.05)
        self.assertEqual(runs(self.wd), 4, "finished jobs must not run again")
        self.assertEqual(len(JR._ledger(self.wd)), 4)

    def test_partial_output_never_becomes_a_result_and_failures_are_capped(self):
        jobs = make_jobs(self.wd, 1, body='open(sys.argv[1], "w").write("{\\"ok\\": tr")')   # truncated JSON, exit code 0
        for _ in range(JR.MAX_FAILURES + 2):
            r = JR.run_jobs(jobs, self.wd, ok_validate, workers=1, budget=1000, poll=0.05)
        self.assertFalse(os.path.exists(os.path.join(self.wd, "j0.json")))
        self.assertEqual(runs(self.wd), JR.MAX_FAILURES)
        self.assertEqual(r["parked"], 1)

    def test_corrupt_finished_result_is_quarantined_and_redone(self):
        jobs = make_jobs(self.wd, 2)
        JR.run_jobs(jobs, self.wd, ok_validate, workers=2, budget=1000, poll=0.05)
        with open(os.path.join(self.wd, "j1.json"), "w") as f:
            f.write("{truncated")
        r = JR.run_jobs(jobs, self.wd, ok_validate, workers=2, budget=1000, poll=0.05)
        self.assertEqual(r["corrupt_found"], 1)
        self.assertEqual((r["done"], r["pending"]), (2, 0))
        self.assertEqual(runs(self.wd), 3)
        self.assertEqual(len(os.listdir(os.path.join(self.wd, ".corrupt"))), 1)

    def test_a_job_locked_by_another_runner_is_not_duplicated(self):
        jobs = make_jobs(self.wd, 2)
        JR._setup(self.wd)
        held = open(os.path.join(self.wd, ".locks", "j0.lock"), "w")
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        r = JR.run_jobs(jobs, self.wd, ok_validate, workers=2, budget=1000, poll=0.05)
        self.assertEqual(runs(self.wd), 1)
        self.assertEqual((r["done"], r["pending"]), (1, 1))
        held.close()

    def test_lease_stops_new_jobs_until_released(self):
        jobs = make_jobs(self.wd, 2)
        self.assertTrue(JR.lease_acquire(self.wd, timeout=5))
        r = JR.run_jobs(jobs, self.wd, ok_validate, workers=2, budget=1000, poll=0.05)
        self.assertEqual((runs(self.wd), r["pending"]), (0, 2))
        JR.lease_release(self.wd)
        r = JR.run_jobs(jobs, self.wd, ok_validate, workers=2, budget=1000, poll=0.05)
        self.assertEqual((r["done"], r["pending"]), (2, 0))

    def test_no_job_starts_that_cannot_finish_inside_the_budget(self):
        jobs = make_jobs(self.wd, 2)
        r = JR.run_jobs(jobs, self.wd, ok_validate, workers=2, budget=JR.DEFAULT_JOB_SECONDS - 1, poll=0.05)
        self.assertEqual((runs(self.wd), r["pending"]), (0, 2))

    def test_stale_running_marker_from_a_dead_process_is_cleared(self):
        JR._setup(self.wd)
        with open(os.path.join(self.wd, ".running", "ghost"), "w") as f:
            f.write("999999")
        JR.audit(self.wd, [], ok_validate)
        self.assertEqual(os.listdir(os.path.join(self.wd, ".running")), [])


if __name__ == "__main__":
    unittest.main()

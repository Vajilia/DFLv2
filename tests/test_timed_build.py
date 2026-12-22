import json
import os
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
import timed_build as TB  # noqa: E402

PY = sys.executable
CUR = "%d.%d" % sys.version_info[:2]


def sleeping(pid):
    try:
        with open("/proc/%d/cmdline" % pid) as f:
            return "sleep" in f.read()
    except OSError:
        return False


def cmd(code):
    return [PY, "-c", code]


HAVE_NUMPY = subprocess.run([PY, "-I", "-c", "import numpy"], capture_output=True).returncode == 0


class Env(unittest.TestCase):
    @unittest.skipUnless(HAVE_NUMPY, "this interpreter has no NumPy")
    def test_current_interpreter_passes_when_requirements_match(self):
        ok, facts, msgs = TB.check_env(PY, CUR, "0.1")
        self.assertTrue(ok, msgs)
        self.assertTrue(facts["flags_isolated"])
        self.assertEqual(facts["version"][:2], list(sys.version_info[:2]))

    def test_wrong_python_minor_fails(self):
        ok, _f, msgs = TB.check_env(PY, "3.99", "0.1")
        self.assertFalse(ok)
        self.assertTrue(any("need 3.99" in m for m in msgs))

    @unittest.skipUnless(HAVE_NUMPY, "this interpreter has no NumPy")
    def test_numpy_too_old_fails(self):
        ok, _f, msgs = TB.check_env(PY, CUR, "99.0")
        self.assertFalse(ok)
        self.assertTrue(any("older than" in m for m in msgs))

    def test_missing_numpy_in_the_isolated_interpreter_fails(self):
        other = "/usr/bin/python3.12" if os.path.exists("/usr/bin/python3.12") else None
        if not other:
            self.skipTest("no second interpreter")
        probe = subprocess.run([other, "-I", "-c", "import numpy"], capture_output=True)
        if probe.returncode == 0:
            self.skipTest("the second interpreter has numpy")
        ok, _f, msgs = TB.check_env(other, "3.12", "1.26")
        self.assertFalse(ok)
        self.assertTrue(any("NumPy cannot be imported" in m for m in msgs))

    def test_a_missing_interpreter_fails_cleanly(self):
        ok, _f, msgs = TB.check_env("/nonexistent/python", "3.12", "1.26")
        self.assertFalse(ok)
        self.assertTrue(msgs)


class Run(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.log, self.report = os.path.join(self.t.name, "log"), os.path.join(self.t.name, "report.json")
        self.said = []

    def go(self, phases, **kw):
        kw.setdefault("sample_s", 0.2)
        kw.setdefault("poll_s", 0.05)
        kw.setdefault("min_free_bytes", 0)
        kw.setdefault("min_inodes", 0)
        code = TB.run_phases(phases, self.t.name, self.log, self.report, say=self.said.append, **kw)
        with open(self.report) as f:
            return code, json.load(f)

    def test_two_phases_complete_and_the_files_are_private(self):
        code, rep = self.go([("init", cmd("print('x')")), ("step", cmd("import time; time.sleep(0.3)"))], deadline_s=30, warn_s=20)
        self.assertEqual(code, 0)
        self.assertEqual(rep["outcome"], "complete")
        self.assertEqual([p["rc"] for p in rep["phases"]], [0, 0])
        self.assertEqual(rep["leftover_processes"], 0)
        for path in (self.log, self.report):
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        for k in ("peak_process_tree_rss_mb", "min_mem_available_mb", "min_disk_free_mb", "min_inodes_free", "samples"):
            self.assertIsNotNone(rep[k], k)
        self.assertGreater(rep["phases"][1]["wall_s"], 0.25)

    def test_the_report_holds_no_seed_and_no_builder_output(self):
        argv = [PY, "-c", "import sys; print('SECRET-OUTPUT-9701')", "--seed", "970123"]
        _code, rep = self.go([("init", argv)], deadline_s=30)
        text = json.dumps(rep)
        self.assertNotIn("970123", text)
        self.assertNotIn("SECRET-OUTPUT", text)
        with open(self.log) as f:
            self.assertIn("SECRET-OUTPUT-9701", f.read())

    def test_failed_init_never_starts_the_step(self):
        marker = os.path.join(self.t.name, "step-ran")
        code, rep = self.go([("init", cmd("import sys; sys.exit(3)")), ("step", cmd("open(%r, 'w').close()" % marker))], deadline_s=30)
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists(marker))
        self.assertFalse(rep["phases"][1]["started"])
        self.assertEqual(rep["phases"][0]["rc"], 3)

    def test_one_deadline_covers_both_phases(self):
        # two commands of 1.5 s each under a 2.2 s deadline: the second gets what is left, not a fresh allowance
        t0 = time.monotonic()
        code, rep = self.go([("init", cmd("import time; time.sleep(1.5)")), ("step", cmd("import time; time.sleep(30)"))], deadline_s=2.2, warn_s=100)
        self.assertEqual(code, 2)
        self.assertEqual(rep["outcome"], "deadline")
        self.assertLess(time.monotonic() - t0, 6.0)
        self.assertEqual(rep["phases"][1]["stopped"], "deadline")
        self.assertLess(rep["total_wall_s"], 4.0)
        self.assertEqual(rep["leftover_processes"], 0)

    def test_nothing_is_started_when_the_deadline_has_already_passed(self):
        marker = os.path.join(self.t.name, "ran")
        code, rep = self.go([("init", cmd("open(%r, 'w').close()" % marker))], deadline_s=0.0)
        self.assertEqual(code, 2)
        self.assertFalse(os.path.exists(marker))
        self.assertFalse(rep["phases"][0]["started"])

    def test_second_phase_not_started_after_the_deadline(self):
        marker = os.path.join(self.t.name, "step-ran")
        code, rep = self.go([("init", cmd("import time; time.sleep(1.0)")), ("step", cmd("open(%r, 'w').close()" % marker))], deadline_s=0.5)
        self.assertEqual(code, 2)
        self.assertFalse(os.path.exists(marker))
        self.assertFalse(rep["phases"][1]["started"])

    def test_deadline_stops_grandchildren_too(self):
        pidfile = os.path.join(self.t.name, "pid")
        code_str = ("import subprocess, time\n"
                    "p = subprocess.Popen(['sleep', '60'])\n"
                    "open(%r, 'w').write(str(p.pid))\n"
                    "time.sleep(60)\n" % pidfile)
        code, rep = self.go([("init", cmd(code_str))], deadline_s=1.5)
        self.assertEqual(code, 2)
        with open(pidfile) as f:
            pid = int(f.read())
        time.sleep(0.3)
        self.assertFalse(sleeping(pid), "the grandchild is still running")
        self.assertEqual(rep["leftover_processes"], 0)

    def test_a_finished_command_that_leaves_a_child_behind_is_cleaned_up(self):
        pidfile = os.path.join(self.t.name, "pid")
        code_str = "import subprocess\np = subprocess.Popen(['sleep', '60'])\nopen(%r, 'w').write(str(p.pid))\n" % pidfile
        code, _rep = self.go([("init", cmd(code_str))], deadline_s=30)
        with open(pidfile) as f:
            pid = int(f.read())
        time.sleep(0.3)
        self.assertEqual(code, 0)
        self.assertFalse(sleeping(pid))

    def test_warning_once_at_the_warn_time(self):
        code, rep = self.go([("init", cmd("import time; time.sleep(1.2)"))], deadline_s=30, warn_s=0.4)
        self.assertEqual(code, 0)
        self.assertIsNotNone(rep["warned_at_s"])
        self.assertGreaterEqual(rep["warned_at_s"], 0.4)
        self.assertEqual(len([s for s in self.said if s.startswith("WARNING")]), 1)

    def test_no_warning_when_the_build_is_on_time(self):
        _code, rep = self.go([("init", cmd("pass"))], deadline_s=30, warn_s=20)
        self.assertIsNone(rep["warned_at_s"])

    def test_low_disk_before_start_refuses_to_start(self):
        code, rep = self.go([("init", cmd("pass"))], deadline_s=30, min_free_bytes=1e18)
        self.assertEqual(code, 3)
        self.assertFalse(rep["phases"][0]["started"])

    def test_disk_falling_below_the_floor_stops_the_build(self):
        real = TB.shutil.disk_usage
        calls = []

        def fake(path):
            calls.append(1)
            u = real(path)
            if len(calls) <= 2:
                return u
            return type(u)(u.total, u.total - 1000, 1000)

        with mock.patch.object(TB.shutil, "disk_usage", fake):
            code, rep = self.go([("init", cmd("import time; time.sleep(30)"))], deadline_s=30, min_free_bytes=1e6)
        self.assertEqual(code, 3)
        self.assertEqual(rep["phases"][0]["stopped"], "disk")
        self.assertEqual(rep["leftover_processes"], 0)

    def test_a_signal_stops_the_children_and_gives_status_4(self):
        threading.Timer(0.6, lambda: os.kill(os.getpid(), signal.SIGTERM)).start()
        old = signal.getsignal(signal.SIGTERM)
        code, rep = self.go([("init", cmd("import time; time.sleep(60)"))], deadline_s=30)
        self.assertEqual(code, 4)
        self.assertEqual(rep["outcome"], "interrupted")
        self.assertEqual(rep["leftover_processes"], 0)
        self.assertEqual(signal.getsignal(signal.SIGTERM), old)

    def test_memory_of_the_whole_process_tree_is_captured(self):
        code_str = ("import subprocess, sys, time\n"
                    "child = subprocess.Popen([sys.executable, '-c', 'b = bytearray(80_000_000); import time; time.sleep(2)'])\n"
                    "time.sleep(2)\n")
        _code, rep = self.go([("init", cmd(code_str))], deadline_s=30)
        self.assertGreater(rep["peak_process_tree_rss_mb"], 70)

    def test_process_table_reads_this_process(self):
        table = TB.proc_table()
        self.assertIn(os.getpid(), table)
        self.assertIn(os.getpid(), TB.tree_pids(table, os.getppid()))


class Cli(unittest.TestCase):
    @unittest.skipUnless(HAVE_NUMPY, "this interpreter has no NumPy")
    def test_run_builds_the_two_commands_with_the_isolated_flags(self):
        with tempfile.TemporaryDirectory() as d:
            fake = os.path.join(d, "fake_builder.py")
            with open(fake, "w") as f:
                f.write("import sys, os\nroot = sys.argv[sys.argv.index('--root') + 1]\nos.makedirs(root, exist_ok=True)\n"
                        "open(os.path.join(root, sys.argv[1] + '.args'), 'w').write(' '.join(sys.argv[1:]) + ' isolated=%s' % sys.flags.isolated + ' nobytecode=%s' % sys.flags.dont_write_bytecode)\n")
            root, rep, log = os.path.join(d, "root"), os.path.join(d, "rep.json"), os.path.join(d, "log")
            code = TB.main(["run", "--root", root, "--seed", "970555", "--events", "7", "--report", rep, "--log", log, "--builder", fake, "--require-python", CUR, "--min-numpy", "0.1",
                            "--deadline-s", "60", "--warn-s", "50", "--min-free-gb", "0", "--min-free-inodes", "0", "--sample-s", "0.2"])
            self.assertEqual(code, 0)
            self.assertIn("--seed 970555", open(os.path.join(root, "init.args")).read())
            step = open(os.path.join(root, "step.args")).read()
            self.assertIn("--events 7", step)
            self.assertIn("isolated=1", step)
            self.assertIn("nobytecode=1", step)
            self.assertNotIn("970555", open(rep).read())

    def test_run_refuses_to_start_when_the_environment_is_wrong(self):
        with tempfile.TemporaryDirectory() as d:
            code = TB.main(["run", "--root", os.path.join(d, "r"), "--seed", "970555", "--events", "1", "--report", os.path.join(d, "rep"), "--log", os.path.join(d, "log"),
                            "--require-python", "3.99"])
            self.assertEqual(code, 5)
            self.assertFalse(os.path.exists(os.path.join(d, "r")))
            self.assertFalse(os.path.exists(os.path.join(d, "log")))


if __name__ == "__main__":
    unittest.main()

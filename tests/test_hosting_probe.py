import io, json, os, re, stat, sys, tempfile, unittest
from contextlib import redirect_stdout
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import hosting_probe as hp

TINY = ["--scale", "0.002", "--cpu-seconds", "1"]


def slurp(path):
    with open(path) as f:
        return f.read()


class HostingProbe(unittest.TestCase):
    def setUp(self):
        # the probe refuses root with no override; the tests pretend to be an ordinary user
        patcher = mock.patch.object(hp.os, "geteuid", return_value=1000)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.work = os.path.join(self.t.name, "work")
        self.out = os.path.join(self.t.name, "res.json")

    def run_main(self, *extra, out=None, work=None):
        argv = ["--dir", work or self.work, "--out", out or self.out, *extra]
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = hp.main(argv)
        return code, buf.getvalue()

    def test_tiny_run_writes_private_result_and_removes_only_its_folder(self):
        other = os.path.join(self.t.name, "other.txt")
        open(other, "w").close()
        code, printed = self.run_main(*TINY)
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(self.work))
        self.assertTrue(os.path.exists(other))
        self.assertEqual(stat.S_IMODE(os.stat(self.out).st_mode), 0o600)
        r = json.loads(slurp(self.out))
        for k in ("facts", "fsync", "sequential", "create_public", "create_store", "cut_copy_public", "cpu", "memory", "notes", "skipped"):
            self.assertIn(k, r)
        self.assertIn("synthetic_reader_max_gap_ms", r["cut_copy_public"])
        self.assertFalse(r["sequential"]["global_cache_changed"])
        self.assertIn("inodes_free", r["facts"])

    def test_source_never_writes_system_settings(self):
        src = slurp(hp.__file__)
        code_only = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith(("#", '"""')))
        self.assertNotIn("drop_caches", code_only.replace('"global_cache_changed"', ""))
        self.assertNotIn("/proc/sys", code_only)

    def test_refuses_existing_result_file_without_damage(self):
        with open(self.out, "w") as f:
            f.write("precious")
        with self.assertRaises(SystemExit):
            self.run_main(*TINY)
        self.assertEqual(slurp(self.out), "precious")
        self.assertFalse(os.path.exists(self.work))

    def test_refuses_symlink_result_file_without_touching_target(self):
        target = os.path.join(self.t.name, "target.txt")
        with open(target, "w") as f:
            f.write("keep")
        os.symlink(target, self.out)
        with self.assertRaises(SystemExit):
            self.run_main(*TINY)
        self.assertEqual(slurp(target), "keep")
        self.assertFalse(os.path.exists(self.work))

    def test_refuses_dangling_symlink_result_file(self):
        os.symlink(os.path.join(self.t.name, "nowhere"), self.out)
        with self.assertRaises(SystemExit):
            self.run_main(*TINY)
        self.assertFalse(os.path.exists(os.path.join(self.t.name, "nowhere")))

    def test_refuses_existing_work_folder_and_leaves_it_alone(self):
        os.makedirs(self.work)
        keep = os.path.join(self.work, "keep.txt")
        open(keep, "w").close()
        with self.assertRaises(SystemExit):
            self.run_main(*TINY)
        self.assertTrue(os.path.exists(keep))
        self.assertFalse(os.path.exists(self.out))

    def test_refuses_work_folder_under_a_symlinked_parent(self):
        real = os.path.join(self.t.name, "real")
        os.mkdir(real)
        link = os.path.join(self.t.name, "link")
        os.symlink(real, link)
        with self.assertRaises(SystemExit):
            self.run_main(*TINY, work=os.path.join(link, "w"))
        self.assertEqual(os.listdir(real), [])

    def test_refuses_result_inside_work_folder(self):
        with self.assertRaises(SystemExit):
            self.run_main(*TINY, out=os.path.join(self.work, "r.json"))
        self.assertFalse(os.path.exists(self.work))

    def test_bounds_on_scale_and_cpu_seconds(self):
        for bad in (["--scale", "0"], ["--scale", "1.5"], ["--scale", "-1"], ["--cpu-seconds", "0"], ["--cpu-seconds", "121"]):
            with self.assertRaises(SystemExit):
                self.run_main(*bad)
        self.assertFalse(os.path.exists(self.work))
        self.assertFalse(os.path.exists(self.out))

    def test_refuses_root_and_has_no_override(self):
        with mock.patch.object(hp.os, "geteuid", return_value=0):
            for extra in ([], ["--allow-privileged"]):
                with self.assertRaises(SystemExit):
                    self.run_main("--scale", "0.002", "--cpu-seconds", "1", *extra)
        self.assertFalse(os.path.exists(self.work))
        self.assertFalse(os.path.exists(self.out))
        self.assertNotIn("privileged", slurp(hp.__file__))

    def test_refuses_when_inodes_or_allocated_blocks_are_short(self):
        real = os.statvfs(self.t.name)
        few_inodes = mock.Mock(f_frsize=real.f_frsize, f_bavail=real.f_bavail, f_favail=10)
        few_blocks = mock.Mock(f_frsize=real.f_frsize, f_bavail=1, f_favail=10 ** 9)
        for fake in (few_inodes, few_blocks):
            with mock.patch.object(hp.os, "statvfs", return_value=fake):
                with self.assertRaises(SystemExit):
                    self.run_main(*TINY)
        self.assertFalse(os.path.exists(self.work))
        self.assertFalse(os.path.exists(self.out))

    def test_failure_mid_run_removes_folder_and_empty_result_file(self):
        with mock.patch.object(hp, "make_tree", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                self.run_main(*TINY)
        self.assertFalse(os.path.exists(self.work))
        self.assertFalse(os.path.exists(self.out))

    def test_cleanup_skips_a_replaced_folder(self):
        # if the work folder was swapped for another one, the probe must not delete it
        real_fsync = hp.fsync_latency

        def swap(work, n):
            os.rename(work, work + "_moved")
            os.mkdir(work)
            open(os.path.join(work, hp.MARKER), "w").close()
            open(os.path.join(work, "someone_elses.txt"), "w").close()
            return real_fsync(work, 3)
        with mock.patch.object(hp, "fsync_latency", side_effect=swap):
            try:
                self.run_main(*TINY)
            except Exception:
                pass
        self.assertTrue(os.path.exists(os.path.join(self.work, "someone_elses.txt")))

    def test_memory_skip_is_reported_at_top_level(self):
        with mock.patch.object(hp, "meminfo", return_value={"MemAvailable": 1 << 20, "MemTotal": 1 << 30}):
            code, printed = self.run_main(*TINY)
        r = json.loads(slurp(self.out))
        self.assertTrue(r["memory"]["skipped"])
        self.assertTrue(any("memory touch" in s for s in r["skipped"]))
        self.assertIn("SKIPPED:", printed)

    def test_plan_counts_whole_blocks(self):
        p = hp.plan(1.0, 4096)
        self.assertEqual(p["pub"][0], 59290)
        self.assertEqual(p["sto"][0], 268598)
        self.assertGreater(p["allocated_bytes"], 2 * 134e6 + 1.9e9)

    def test_percentile(self):
        self.assertEqual(hp.pct([1, 2, 3, 4], .5), 3)
        self.assertIsNone(hp.pct([], .5))


if __name__ == "__main__":
    unittest.main()

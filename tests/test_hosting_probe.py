import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import hosting_probe as hp


class HostingProbe(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.work = os.path.join(self.t.name, "work")
        self.out = os.path.join(self.t.name, "res.json")

    def test_small_run_writes_result_and_removes_own_folder(self):
        with open(os.devnull, "w") as dn:
            old, sys.stdout = sys.stdout, dn
            try:
                self.assertEqual(hp.main(["--dir", self.work, "--out", self.out, "--scale", "0.002", "--cpu-seconds", "1"]), 0)
            finally:
                sys.stdout = old
        self.assertFalse(os.path.exists(self.work))
        with open(self.out) as f:
            r = json.load(f)
        for k in ("facts", "fsync", "sequential", "create_public_s", "create_store_s", "cut_copy_public", "cpu", "memory"):
            self.assertIn(k, r)
        self.assertIn("reader_max_gap_ms", r["cut_copy_public"])

    def test_refuses_existing_folder_and_leaves_it_alone(self):
        os.makedirs(self.work)
        keep = os.path.join(self.work, "keep.txt")
        open(keep, "w").close()
        with self.assertRaises(SystemExit):
            hp.main(["--dir", self.work, "--out", self.out])
        self.assertTrue(os.path.exists(keep))

    def test_refuses_result_inside_work_folder(self):
        with self.assertRaises(SystemExit):
            hp.main(["--dir", self.work, "--out", os.path.join(self.work, "r.json")])
        self.assertFalse(os.path.exists(self.work))

    def test_memory_request_skipped_when_unsafe(self):
        r = hp.memory_touch(10 ** 9)
        self.assertIn("skipped", r)

    def test_percentile(self):
        self.assertEqual(hp.pct([1, 2, 3, 4], .5), 3)
        self.assertIsNone(hp.pct([], .5))


if __name__ == "__main__":
    unittest.main()

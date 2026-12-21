"""Negative controls for the release-order check of the same-run recovery rehearsal (tools/same_run_recovery.py: release_order_problems). Pure functions; nothing is started."""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("srr", os.path.join(HERE, "..", "tools", "same_run_recovery.py"))
srr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(srr)

E11, E13, E14, E15 = "e00011-aaaaaaaaaa", "e00013-bbbbbbbbbb", "e00014-cccccccccc", "e00015-dddddddddd"


def h(*rels):
    return [{"release": r, "playback": [], "release_dirs": [], "at": i, "position": None, "label": "x"} for i, r in enumerate(rels)]


class ReleaseOrder(unittest.TestCase):
    def check(self, recs, **kw):
        return srr.release_order_problems(recs, E13, E14, **kw)

    def test_good_restored(self):
        self.assertEqual(self.check(h(E13, E13, E14, E14)), [])

    def test_good_restored_with_a_later_release(self):
        self.assertEqual(self.check(h(E13, E14, E15)), [])

    def test_good_original(self):
        self.assertEqual(self.check(h(E11, E11, E13, E14), original=True), [])

    def test_restored_starting_before_the_cut_rejected(self):
        self.assertTrue(any("start at the cut" in p for p in self.check(h(E11, E13, E14))))
        self.assertEqual(self.check(h(E11, E13, E14), original=True), [])

    def test_late_start_rejected(self):
        self.assertTrue(any("start at the cut" in p or "never observed" in p for p in self.check(h(E14, E14))))

    def test_late_start_with_the_cut_seen_afterwards_is_regressed(self):
        self.assertTrue(self.check(h(E14, E13)))

    def test_empty_rejected(self):
        self.assertTrue(any("no release" in p for p in self.check([])))
        self.assertTrue(any("no release" in p for p in self.check(h(None, None))))

    def test_none_input_rejected(self):
        self.assertTrue(self.check(None))

    def test_unknown_name_rejected(self):
        self.assertTrue(any("unknown" in p for p in self.check(h(E13, "bogus"))))
        self.assertTrue(any("unknown" in p for p in self.check(h("e13-x", E14))))

    def test_regression_and_reorder_rejected(self):
        self.assertTrue(any("regressed" in p for p in self.check(h(E13, E14, E13))))
        self.assertTrue(self.check(h(E14, E13), original=True))

    def test_repeat_after_gap_rejected(self):
        self.assertTrue(any("regressed or repeated" in p for p in self.check(h(E13, E14, E15, E14))))

    def test_missing_next_rejected(self):
        self.assertTrue(any("never observed after" in p for p in self.check(h(E13, E13))))

    def test_wrong_next_rejected(self):
        self.assertTrue(any("expected" in p for p in self.check(h(E13, E15))))

    def test_original_without_cut_rejected(self):
        self.assertTrue(self.check(h(E11, E14), original=True))

    def test_unknown_anchor_rejected(self):
        self.assertTrue(srr.release_order_problems(h(E13, E14), None, E14))
        self.assertTrue(srr.release_order_problems(h(E13, E14), E13, "nope"))


class PackageSequence(unittest.TestCase):
    def test_next_release_follows_the_sequence_and_does_not_assume_single_event_blocks(self):
        seq = ["e00000-a000000000", E11, E13, E14]            # the block that ends at e00013 held two events: e00012 is never public
        self.assertEqual(srr.expected_next_from_sequence(seq, E11), E13)
        self.assertEqual(srr.expected_next_from_sequence(seq, E13), E14)

    def test_unknown_or_last_cut_release_gives_none(self):
        seq = [E11, E13, E14]
        self.assertIsNone(srr.expected_next_from_sequence(seq, E15))
        self.assertIsNone(srr.expected_next_from_sequence(seq, E14))
        self.assertIsNone(srr.expected_next_from_sequence([], E13))


if __name__ == "__main__":
    unittest.main()

"""V1 must judge only what happened during V1.

Found in the review of the first real run of candidate 5 (docs/V1_STALE_STATE_REVIEW_2026-12-02.md): V1 failed on a `memory_high` record that the V5 smoke
(run earlier on the same install) had written 50 minutes before V1 began, by design, and V1 read the monitor's whole log, kept since install. The same
install's broadcast clock was also past the first window, so the publication phase could not be judged. Stages V2 to V4 already compare the monitor's
records with a snapshot taken at their start (`lifecycle.new_lines`); V1 did not.

These tests use made-up records only (no evidence from any run).
"""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools' / 'vtest'))
sys.path.insert(0, str(ROOT / 'tools'))
import common as C            # noqa: E402
import evaluate as E          # noqa: E402
import stage_v1               # noqa: E402
import stage_v2               # noqa: E402

HB = {'at': 100.0, 'heartbeat': True, 'ok': True, 'mem': {'current': 100, 'anon': 60, 'file': 30, 'kernel': 10}}
STALE = {'at': 50.0, 'violation': 'memory_high', 'detail': 'sustained for 60 s ... (written by an earlier scenario)'}
FRESH = {'at': 5000.0, 'violation': 'memory_high', 'detail': 'sustained for 60 s ... (written during this stage)'}


class WatchSinceTheStageBegan(unittest.TestCase):
    def test_a_violation_written_before_the_stage_is_not_judged_but_is_reported(self):
        before = [dict(HB, at=10.0), STALE, dict(HB, at=60.0)]
        after = before + [dict(HB, at=200.0), dict(HB, at=230.0)]
        judged, prior = E.stage_watch(before, after)
        self.assertEqual(E.summarize_watch(judged)['violations'], [])
        self.assertEqual(prior, [STALE])
        self.assertEqual(E.summarize_watch(judged)['heartbeats'], 2)

    def test_a_violation_written_during_the_stage_is_still_judged(self):
        before = [STALE, dict(HB, at=60.0)]
        after = before + [dict(HB, at=200.0), FRESH]
        judged, prior = E.stage_watch(before, after)
        self.assertEqual(E.summarize_watch(judged)['violations'], [FRESH])
        self.assertEqual(prior, [STALE])

    def test_a_log_that_is_not_an_extension_of_the_snapshot_hides_nothing(self):
        """If the log was truncated or rewritten, nothing may be excluded: every violation in it is judged."""
        before = [STALE, dict(HB, at=60.0)]
        after = [dict(HB, at=70.0), STALE, FRESH]
        judged, prior = E.stage_watch(before, after)
        self.assertEqual(E.summarize_watch(judged)['violations'], [STALE, FRESH])
        self.assertEqual(prior, [])

    def test_no_snapshot_means_the_whole_log_is_judged(self):
        judged, prior = E.stage_watch(None, [STALE, HB])
        self.assertEqual(E.summarize_watch(judged)['violations'], [STALE])
        self.assertEqual(prior, [])

    def test_stage_v1_helper_gives_the_judge_the_windowed_summary_and_an_info_row(self):
        before = [STALE, dict(HB, at=60.0)]
        watch, row = stage_v1.watch_for_stage(before, before + [dict(HB, at=200.0)])
        self.assertEqual(watch['violations'], [])
        self.assertEqual((row[0], row[1], row[4]), ('V1.prior_violations_excluded', 'info', False))
        self.assertIn('memory_high', row[2])
        watch, row = stage_v1.watch_for_stage(before, before + [FRESH])
        self.assertEqual(len(watch['violations']), 1)

    def test_the_v1_run_has_no_unwindowed_read_of_the_monitor_log(self):
        import inspect
        src = inspect.getsource(stage_v1.run)
        self.assertNotIn('summarize_watch(ctx.watch_lines())', src)
        self.assertIn('watch0 = ctx.watch_lines()', src)


class FreshClock(unittest.TestCase):
    WINDOW = {'start_s': 200, 'end_pos': 878.45, 'next_start_s': 8300, 'segments': {}}

    def test_a_clock_already_past_the_first_window_cannot_be_judged(self):
        row = stage_v1.clock_fresh_row(3046.1, self.WINDOW)
        self.assertEqual((row[0], row[1]), ('V1.clock_fresh', 'invalid'))
        self.assertIn('teardown', row[2])

    def test_a_clock_before_the_window_is_fine_or_unknown(self):
        self.assertIsNone(stage_v1.clock_fresh_row(40.0, self.WINDOW))
        self.assertIsNone(stage_v1.clock_fresh_row(None, self.WINDOW))
        self.assertIsNone(stage_v1.clock_fresh_row(199.9, self.WINDOW))

    def test_the_run_stops_before_starting_anything_when_the_clock_is_past_the_window(self):
        rows = []

        class Rec:
            def check(self, cid, status, detail, data=None, required=True):
                rows.append((cid, status, detail))

            def add_all(self, rs):
                for r in rs:
                    self.check(*r[:3])

            def stop_if_failed(self):
                bad = [r for r in rows if r[1] in ('fail', 'invalid')]
                if bad:
                    raise C.StageStop('%s: %s' % (bad[0][0], bad[0][2]))
        plan = {'items': [{'kind': 'window', 'start_s': 200, 'key': 'w1'}], 'games': {'g1': 'w1'}}
        builds = {'games': {'S001/g1': {'length_s': 600, 'segments': []}}}
        files = {C.ROOT_DIR + '/store/plan.json': json.dumps(plan), C.ROOT_DIR + '/store/builds.json': json.dumps(builds)}
        ctx = mock.MagicMock()
        ctx.tree = str(ROOT)
        ctx.rec = Rec()
        ctx.cfg = dict(stage_v1.DEFAULTS['qualifying'])
        ctx.env.read.side_effect = lambda p, default=None: files.get(p, default)
        ctx.position.return_value = 3046.1
        ctx.watch_lines.return_value = []
        with self.assertRaises(C.StageStop):
            stage_v1.run(ctx)
        self.assertIn('V1.clock_fresh', {r[0] for r in rows})
        ctx.sampler.assert_not_called()
        ctx.probe.assert_not_called()
        ctx.env.sleep.assert_not_called()
        ctx.dataset.assert_not_called()


class FreshClockLead(unittest.TestCase):
    """The baseline phase runs before the publication phase, so a clock that would reach the window during the baseline is already too late."""
    WINDOW = FreshClock.WINDOW

    def test_a_clock_that_reaches_the_window_during_the_baseline_is_invalid(self):
        row = stage_v1.clock_fresh_row(150.0, self.WINDOW, lead_s=60)
        self.assertEqual((row[0], row[1]), ('V1.clock_fresh', 'invalid'))

    def test_a_clock_that_stays_clear_of_the_window_through_the_baseline_is_fine(self):
        self.assertIsNone(stage_v1.clock_fresh_row(139.0, self.WINDOW, lead_s=60))
        self.assertIsNone(stage_v1.clock_fresh_row(None, self.WINDOW, lead_s=60))

    def test_the_run_passes_the_baseline_length_as_the_lead(self):
        import inspect
        self.assertIn('cfg["baseline_s"]', inspect.getsource(stage_v1.run).split('clock_fresh_row')[1].split('\n')[0])


class V2aPicksOnlyNewTripEvidence(unittest.TestCase):
    OLD = 'trip-20261122T010000Z-memory_high'
    NEW = 'trip-20261122T031500Z-memory_high'

    def test_a_folder_left_by_an_earlier_stage_is_not_picked(self):
        self.assertEqual(stage_v2.new_trip_evidence_dir([self.OLD, self.NEW], [self.OLD]), self.NEW)

    def test_nothing_new_means_no_evidence_not_the_old_one(self):
        self.assertIsNone(stage_v2.new_trip_evidence_dir([self.OLD], [self.OLD]))

    def test_the_latest_of_several_new_folders_is_chosen_whatever_the_listing_order(self):
        newer = 'trip-20261122T040000Z-memory_high'
        self.assertEqual(stage_v2.new_trip_evidence_dir([newer, self.NEW, self.OLD], [self.OLD]), newer)

    def test_other_kinds_and_other_files_are_ignored(self):
        names = ['trip-20261122T050000Z-plateau', 'released', 'notes.txt', self.NEW]
        self.assertEqual(stage_v2.new_trip_evidence_dir(names, []), self.NEW)

    def test_v2a_snapshots_the_folder_before_the_load_starts(self):
        import inspect
        src = inspect.getsource(stage_v2.run)
        self.assertIn('evid_before', src)
        self.assertLess(src.index('evid_before ='), src.index('ctx.loader('))


if __name__ == '__main__':
    unittest.main()

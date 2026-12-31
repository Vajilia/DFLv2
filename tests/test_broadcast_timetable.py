"""The active viewing target, game groups and additive overruns, independently checked."""
import os
import sys
import unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), 'tools'))
import broadcast_timetable as T


class Timetable(unittest.TestCase):
    def test_default_season_fits_the_48_hour_budget_with_400_games_and_49_minute_offseason(self):
        params, segments = T.build()
        summary = T.summarize(params, segments)
        self.assertEqual(summary['total_s'], 117240)                         # 32.6 h: 15-minute slots, two-minute gaps, an Ambassador slot, no padding (owner ruling 2026-12-31)
        self.assertLessEqual(summary['total_s'], 48 * 3600)
        self.assertEqual(summary['games'], 400)
        self.assertEqual(summary['windows'], 109)
        self.assertEqual(summary['offseason_min'], 49)
        self.assertEqual({s['end_s']-s['start_s'] for s in segments if s['kind']=='window'}, {900})
        self.assertTrue(all(a['end_s'] <= b['start_s'] for a,b in zip(segments, segments[1:])))

    def test_no_more_than_two_minutes_between_weeks(self):
        _, segments = T.build()
        for s in segments:
            if s['kind'] in ('recap', 'break', 'trade_close'):
                self.assertLessEqual(s['end_s'] - s['start_s'], 120, s['label'])           # every week boundary, break week and the trading deadline
        windows = [i for i, s in enumerate(segments) if s['kind'] == 'window']
        for a, b in zip(windows, windows[1:]):
            first, second = segments[a], segments[b]
            if first.get('calendar_week') is None or second.get('calendar_week') is None or first['calendar_week'] == second['calendar_week']:
                continue                                                     # inside one week (five minutes) or around a ceremony or playoff round
            between = [s['kind'] for s in segments[a + 1:b]]
            self.assertEqual(between[0], 'recap')
            self.assertLessEqual(second['start_s'] - first['end_s'], 240, (first['label'], second['label']))   # the week's results, plus at most one break week or the trading deadline
            self.assertLessEqual(len(between), 2)

    def test_breaks_do_not_change_kickoff_groups_or_postseason_order(self):
        _, padded = T.build({'target_s': 48 * 3600})
        _, base = T.build()
        for a, b in zip(padded, base):
            self.assertEqual((a['kind'], a['label'], a.get('games'), a.get('tour_games')), (b['kind'], b['label'], b.get('games'), b.get('tour_games')))
        windows = [s for s in padded if s['kind']=='window']
        self.assertEqual([s['games'] for s in windows[-7:]], [2,2,2,2,2,1,1])

    def test_overruns_extend_the_finish_without_shortening_later_breaks(self):
        _, original = T.build()
        changed = T.apply_overruns(original, {0: 1000.1, 2: 1100})
        self.assertEqual(changed[-1]['end_s'] - original[-1]['end_s'], 301)           # 1001 - 900 and 1100 - 900
        self.assertEqual(original[-1]['end_s'], 117240)
        for i, (a,b) in enumerate(zip(original, changed)):
            if a['kind'] != 'window':
                self.assertEqual(a['end_s']-a['start_s'], b['end_s']-b['start_s'])
            if i:
                self.assertEqual(a['start_s'] - original[i-1]['end_s'], b['start_s'] - changed[i-1]['end_s'])

    def test_invalid_overrun_is_refused(self):
        _, segments = T.build()
        for n in (-1, float('inf'), float('nan')):
            with self.assertRaises(ValueError):
                T.apply_overruns(segments, {0:n})

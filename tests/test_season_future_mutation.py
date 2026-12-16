"""The spoiler invariant, tested directly: change a result that has not been broadcast yet and the public tree must stay byte-identical until its release time.

Two worlds are built from the same synthetic year (tests/test_season.py's rig, season-901 identities, virtual time). World B differs from world A only in a result the
broadcast has not reached. Both daemons are ticked through the same virtual seconds and the whole public tree (every file, every byte) is compared. A negative control
requires the worlds to differ once the result is released, so the comparison has power. This covers every result-bearing surface the daemon writes: releases, pointers,
status, latest, indexes, live recordings and replays.
"""
import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'tests'))
import test_season as TS  # noqa: E402
from dflsite import broadcast as B  # noqa: E402

T0 = TS.T0


def tree(public):
    out = {}
    for d, _, names in os.walk(public):
        for n in names:
            p = os.path.join(d, n)
            with open(p, 'rb') as f:
                out[os.path.relpath(p, public)] = hashlib.sha256(f.read()).hexdigest()
    return out


def world(tmp, flip=(), marker=None):
    """A rig whose games listed in `flip` have the opposite winner, other scores and another overtime flag; `marker` replaces event 3's secret marker."""
    real = TS.fixture_game

    def fixture(gid):
        g = real(gid)
        if gid in flip:
            f = g['final']
            g['final'] = {'away': f['home'] + 7, 'home': f['away'] + 3}
            g['winner'] = 'away' if g.get('winner') == 'home' else 'home'
            g['tie'] = not g['tie']
        return g
    with patch.object(TS, 'fixture_game', fixture):
        r = TS.Rig(tmp)
    if marker:
        m = os.path.join(r.store, 'feed/releases/e00003-0000000003/manifest.json')
        B.put(m, dict(B.get(m), secret_marker=marker))
    bc = r.daemon()
    bc.clock.start(T0, 0.0, B.LEASE_S, ready_until=0.0)
    return r, bc


class FutureMutation(unittest.TestCase):
    def setUp(self):
        self.t1, self.t2 = tempfile.TemporaryDirectory(), tempfile.TemporaryDirectory()
        self.addCleanup(self.t1.cleanup)
        self.addCleanup(self.t2.cleanup)
        B.FSYNC = False
        self.addCleanup(setattr, B, 'FSYNC', True)

    def compare(self, flip, marker, until, name):
        ra, a = world(self.t1.name)
        rb, b = world(self.t2.name, flip=flip, marker=marker)
        identical_until = until(ra)
        self.assertEqual(ra.t, rb.t)
        checked, differs_after = 0, False
        t = 0
        while t <= ra.plan['total_s'] + 5:
            a.tick(T0 + t)
            b.tick(T0 + t)
            if t < identical_until and (t % 11 == 0 or t >= identical_until - 3):
                ta, tb = tree(ra.public), tree(rb.public)
                self.assertEqual(ta, tb, f'{name}: the public tree differs at t={t}, before the result is released at t={identical_until}')
                checked += 1
            if t >= identical_until:
                differs_after = differs_after or tree(ra.public) != tree(rb.public)
            t += 1
        self.assertGreater(checked, 20)
        self.assertTrue(differs_after, f'{name}: negative control failed: the worlds never differ, so this test would not notice a leak')

    def test_a_later_week_cannot_change_anything_before_its_window(self):
        self.compare(('S901/reg:w02:g01',), 'ALTERED-MARKER', lambda r: r.t['w1'], 'week 2 result and release')

    def test_a_game_in_the_same_window_keeps_its_result_until_its_replay_is_revealed(self):
        self.compare(('S901/reg:w01:g02',), None, lambda r: r.t['w0'] + r.D - 20, 'result of a game in the current window')


if __name__ == '__main__':
    unittest.main()

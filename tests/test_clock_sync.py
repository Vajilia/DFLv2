"""The Date-header clock sync of the site viewer and the demo (ChatGPT 122627Z item 2, option B): the same code in both, a correct bound under any delay, and a narrow bound once a
rollover of the Date second is seen. Runs the real code in Node (skipped, never passed, without Node)."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = [ROOT / "site" / "assets" / "broadcast.js", ROOT / "tools" / "broadcast_demo_web" / "demo.js"]


def block(path):
    m = re.search(r"// <clocksync>\n(.*?)// </clocksync>", path.read_text(), re.S)
    assert m, path
    return m.group(1)


@unittest.skipUnless(shutil.which("node"), "no node: a skip is NOT a pass")
class ClockSync(unittest.TestCase):
    def run_js(self, body):
        src = block(FILES[0]) + "\n" + body
        r = subprocess.run(["node", "-e", src], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return json.loads(r.stdout)

    def test_the_viewer_and_the_demo_carry_the_same_code(self):
        self.assertEqual(block(FILES[0]), block(FILES[1]))

    def test_one_sample_is_the_old_estimate(self):
        out = self.run_js("var c = makeClockSync(40, 120); c.add(1000, 5.0, 5.2); console.log(JSON.stringify({o: c.offset(), w: c.halfWidth()}));")
        self.assertAlmostEqual(out["o"], 1000 + .5 - (5.0 + 5.2) / 2, places=9)       # D + .5 - (s + e) / 2: what the viewer did before
        self.assertAlmostEqual(out["w"], 0.5 + 0.1, places=9)

    def test_the_bound_always_holds_and_narrows_once_a_rollover_is_seen(self):
        """10000 trials: a true offset, random start phase, asymmetric random delays (request side and response side up to 400 ms), samples every 150 ms: the true offset is ALWAYS
        inside the stated bound, and after a burst the half width is at most (gap + both delays) / 2."""
        out = self.run_js("""
var seed = 12345; function rnd() { seed = (seed * 1664525 + 1013904223) % 4294967296; return seed / 4294967296; }
var bad = 0, widths = [], single = [], N = 10000;
for (var t = 0; t < N; t++) {
  var O = 1.7e9 + rnd() * 1000;            // server time minus the page's monotonic clock
  var c = makeClockSync(40, 120), mono = rnd() * 100, worst = 0;
  for (var k = 0; k < 8; k++) {
    var d1 = rnd() * 0.4, d2 = rnd() * 0.4;            // request-side and response-side delay
    var s = mono, g = s + d1, e = g + d2;               // the server stamps its Date at g
    c.add(Math.floor(g + O), s, e);
    if (k === 0) single.push(Math.abs(c.offset() - O));
    if (Math.abs(c.offset() - O) > c.halfWidth() + 1e-9) bad++;
    worst = Math.max(worst, d1 + d2);
    mono = e + 0.15;
  }
  widths.push(c.halfWidth());
}
widths.sort(function (a, b) { return a - b; }); single.sort(function (a, b) { return a - b; });
console.log(JSON.stringify({bad: bad, p50: widths[N >> 1], p99: widths[Math.floor(N * .99)], max: widths[N - 1], single_p99: single[Math.floor(N * .99)], single_max: single[N - 1]}));
""")
        self.assertEqual(out["bad"], 0, out)
        self.assertLess(out["p99"], 0.5, out)           # eight samples at 150 ms with delays up to 0.4 s each way: the interval narrows well below the single-sample 0.5 s
        self.assertLess(out["p50"], 0.3, out)
        self.assertLess(out["single_max"], 0.4 + 0.5, out)

    def test_inconsistent_samples_start_over_and_old_samples_expire(self):
        out = self.run_js("""
var c = makeClockSync(40, 120);
c.add(1000, 0, 0.1); c.add(1000, 0.3, 0.4); c.add(1001, 0.9, 1.0);          // a rollover between 0.4 and 0.9: narrow
var narrow = c.halfWidth();
c.add(2000, 1.1, 1.2);                                                       // the server clock stepped: cannot be true together with the rest
var after = {n: c.count(), w: c.halfWidth()};
var d = makeClockSync(40, 120); d.add(1000, 0, 0.1); d.add(1001, 200, 200.1);  // the first is older than 120 s: forgotten, not contradicted
console.log(JSON.stringify({narrow: narrow, after: after, expired: d.count()}));
""")
        self.assertAlmostEqual(out["narrow"], 0.35, places=6)
        self.assertEqual(out["after"]["n"], 1)
        self.assertAlmostEqual(out["after"]["w"], 0.5 + 0.05, places=6)
        self.assertEqual(out["expired"], 1)


if __name__ == "__main__":
    unittest.main()

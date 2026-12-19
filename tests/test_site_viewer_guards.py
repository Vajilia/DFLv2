"""Viewer guards found by the headless run (tools/viewer_probe.py, T1g): the page offers tickers on its FIRST render, before the viewer has built its stage (it builds after its file loads);
setTickers must return without touching the not-yet-built element (otherwise: an uncaught TypeError in broadcast.js render, and the dataset hooks of that render are never set)."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ViewerGuards(unittest.TestCase):
    def test_set_tickers_waits_for_the_stage(self):
        with open(os.path.join(ROOT, "site", "assets", "playback.js"), encoding="utf-8") as f:
            js = f.read()
        m = re.search(r"function setTickers\(t\) \{\n(.*?)\n      var key", js, re.S)
        self.assertIsNotNone(m, "setTickers not found")
        self.assertIn("if (!el.ticks) return;", m.group(1))


if __name__ == "__main__":
    unittest.main()

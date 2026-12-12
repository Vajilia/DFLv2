"""The viewer's temporary athlete sprites (site/assets/playback.js): the JavaScript appearance function agrees with src/dflsite/assets.py, the synchronous SHA-256 is correct, and drawing
an athlete works on a recording canvas. Needs Node; skipped without it."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from dflsite import assets as A  # noqa: E402

JS = os.path.join(ROOT, "site", "assets", "playback.js")
NODE = shutil.which("node")


def node(code):
    r = subprocess.run([NODE, "-e", "global.window={};global.document={};require(%s);var P=window.DFLPlayback;%s" % (json.dumps(JS), code)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@unittest.skipUnless(NODE, "node not installed")
class Sprites(unittest.TestCase):
    def test_sha256_matches_hashlib(self):
        for s in ("", "abc", "appearance|L|1", "x" * 55, "x" * 56, "x" * 64, "x" * 119, "é" * 40):
            self.assertEqual(node("console.log(JSON.stringify(P._sha256(%s)))" % json.dumps(s)), hashlib.sha256(s.encode()).hexdigest())

    def test_appearance_agrees_with_python(self):
        ids = [("DFL-A", i) for i in range(1, 121)] + [("", 7), ("league-two", 99999)]
        got = node("console.log(JSON.stringify(%s.map(function(x){return P._appearance(x[0], String(x[1]));})))" % json.dumps(ids))
        for (lg, pid), g in zip(ids, got):
            a = A.appearance(lg, str(pid))
            self.assertEqual((f"tone_{g['skin'] + 1}", f"style_{g['hairStyle'] + 1}", f"hair_{g['hair'] + 1}", g["build"], g["height"]),
                             (a["skin"], a["hair_style"], a["hair_color"], a["build"], a["height_scale"]), (lg, pid))

    def test_looks_do_not_depend_on_anything_but_league_and_player(self):
        got = node("console.log(JSON.stringify([P._appearance('L','5'), P._appearance('L','5'), P._appearance('M','5')]))")
        self.assertEqual(got[0], got[1])

    def test_drawing_one_athlete_uses_only_canvas_calls_and_the_jersey_colour(self):
        calls = node("""var log=[];var c=new Proxy({}, {get:function(t,k){return function(){log.push(String(k));};}, set:function(t,k,v){if(k==='fillStyle')log.push('fill:'+v);return true;}});
          P._drawAthlete(c, 50, 50, 10, P._appearance('L','5'), '#CC2233', '#FFFFFF', '#FFFFFF', '17'); console.log(JSON.stringify(log));""")
        self.assertIn("fill:#CC2233", calls)
        self.assertIn("fillText", calls)
        self.assertGreaterEqual(calls.count("arc"), 2)


if __name__ == "__main__":
    unittest.main()

"""Presentation helpers (site/assets/stagecraft.js): cosmetic huddles never move a player faster than a jog or change the recorded end pose, and nothing here reads beyond the play on screen
or beyond what the broadcast clock has released. Real play lists come from tests/fixtures/playback_plays_v1.json.gz (three real games, traces removed). Needs Node."""
import gzip
import json
import os
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = os.path.join(ROOT, "site", "assets", "stagecraft.js")
FIX = os.path.join(ROOT, "tests", "fixtures", "playback_plays_v1.json.gz")
NODE = shutil.which("node")


def node(code, data=None):
    r = subprocess.run([NODE, "-e", "var S=require(%s);var D=JSON.parse(require('fs').readFileSync(0,'utf8'));%s" % (json.dumps(JS), code)], input=json.dumps(data), capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@unittest.skipUnless(NODE, "node not installed")
class Stagecraft(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.games = json.load(gzip.open(FIX, "rt"))

    def test_cosmetic_pose_starts_at_the_recorded_pose_and_only_jogs(self):
        end = [round(20 + 3 * (i % 11) + (i // 22) + 0.37 * i % 5, 2) if i % 2 == 0 else round(10 + (i % 7) * 4.3, 2) for i in range(44)]
        res = node("""var e=new Float32Array(D.end), out=[]; var snap=Array.from(e);
          [0,0.1,0.4,0.8,1.2,3].forEach(function(t){out.push(Array.from(S.cosmeticPose(e,D.ball,t)));});
          out.push(Array.from(S.cosmeticPose(e,D.ball,0.8))); out.push(Array.from(e)); console.log(JSON.stringify({out:out,snap:snap,jog:S.JOG}));""", {"end": end, "ball": [40, 25]})
        out, jog = res["out"], res["jog"]
        self.assertEqual([round(x, 3) for x in out[0]], [round(x, 3) for x in res["snap"]])
        for t, pose in zip([0, 0.1, 0.4, 0.8, 1.2, 3], out[:6]):
            for k in range(22):
                dx, dy = pose[2 * k] - res["snap"][2 * k], pose[2 * k + 1] - res["snap"][2 * k + 1]
                self.assertLessEqual((dx * dx + dy * dy) ** 0.5, jog * t + 1e-3, (t, k))
                self.assertGreaterEqual(pose[2 * k + 1], -1e-3 if t == 0 else 0.9)
        self.assertEqual(out[3], out[6])                      # deterministic
        self.assertEqual([round(x, 3) for x in out[7]], [round(x, 3) for x in res["snap"]])        # the input was not touched

    def test_lower_thirds_never_read_past_the_play_on_screen(self):
        for g in self.games:
            n = len(g["plays"])
            full = node("var r=[];D.plays.forEach(function(p,i){r.push(S.lowerThird(D.plays,i,D.periods,D.teams,0,false));r.push(S.lowerThird(D.plays,i,D.periods,D.teams,5,true));});console.log(JSON.stringify(r))", g)
            cut = node("""var r=[];D.plays.forEach(function(p,i){var upTo=D.plays.slice(0,i+1);r.push(S.lowerThird(upTo,i,D.periods,D.teams,0,false));r.push(S.lowerThird(upTo,i,D.periods,D.teams,5,true));});console.log(JSON.stringify(r))""", g)
            self.assertEqual(full, cut)
            self.assertEqual(len(full), 2 * n)
            self.assertTrue(any(x for x in full))
            self.assertFalse([x for x in full[0::2] if x and x["kicker"] == "Drive summary"])           # not before the play that ends the drive has finished
            self.assertTrue([x for x in full[1::2] if x and x["kicker"] == "Drive summary"])

    def test_drive_summary_on_a_real_field_goal_drive(self):
        g = self.games[0]
        i = next(i for i, p in enumerate(g["plays"]) if p["kind"] == "field goal")
        s = node("console.log(JSON.stringify(S.driveSummary(D.plays, %d)))" % i, g)
        self.assertEqual(s["result"], "Field goal")
        self.assertEqual(s["team"], g["plays"][i]["off"])
        self.assertGreater(s["plays"], 0)
        # a play that does not end a drive has no summary
        j = next(j for j, p in enumerate(g["plays"]) if p["kind"] == "run")
        self.assertIsNone(node("console.log(JSON.stringify(S.driveSummary(D.plays, %d)))" % j, g))

    def test_period_start_only_on_the_first_play_of_a_period(self):
        g = self.games[0]
        res = node("var r=[];D.plays.forEach(function(p,i){r.push(S.periodStart(D.plays,i,D.periods));});console.log(JSON.stringify(r))", g)
        starts = [i for i, x in enumerate(res) if x]
        self.assertTrue(all(g["plays"][i]["period"] != g["plays"][i - 1]["period"] for i in starts))
        for i in starts:
            self.assertEqual(res[i]["score"], g["plays"][i - 1]["score"])

    def test_live_score_ignores_a_play_still_in_progress_and_everything_later(self):
        plays = [{"t0": 0, "dur": 10, "score": {"away": 0, "home": 0}, "period": 1, "clock": 890}, {"t0": 10, "dur": 10, "score": {"away": 7, "home": 0}, "period": 1, "clock": 850},
                 {"t0": 20, "dur": 10, "score": {"away": 7, "home": 7}, "period": 1, "clock": 800}]
        got = node("console.log(JSON.stringify([5,15,19.9,20,25,30,99].map(function(t){var s=S.liveScore(D,t);return [s.away,s.home];})))", plays)
        self.assertEqual(got, [[0, 0], [0, 0], [0, 0], [7, 0], [7, 0], [7, 7], [7, 7]])
        later = json.loads(json.dumps(plays))
        later[2]["score"] = {"away": 99, "home": 99}
        self.assertEqual(node("var s=S.liveScore(D,25);console.log(JSON.stringify([s.away,s.home]))", later), [7, 0])

    def test_live_ticker_excludes_the_watched_game_and_uses_each_games_own_time(self):
        mk = lambda a, b, **kw: dict({"gid": a + "-" + b, "away": a, "home": b}, **kw)
        schedule = {"windows": [{"start_s": 100, "games": [mk("AAA", "BBB"), mk("CCC", "DDD"), mk("EEE", "FFF")]}, {"start_s": 5000, "games": [mk("GGG", "HHH")]}]}
        plays = lambda: [{"t0": 0, "dur": 10, "score": {"away": 3, "home": 0}, "period": 1, "clock": 880}, {"t0": 10, "dur": 10, "score": {"away": 3, "home": 7}, "period": 1, "clock": 840}]
        games = {"CCC-DDD": {"man": {"delay_s": 5}, "plays": plays()}, "EEE-FFF": {"man": {"delay_s": 5}, "plays": plays()}}
        rows = node("console.log(JSON.stringify(S.liveTicker(D.s, D.g, D.done, 120, 'AAA-BBB')))", {"s": schedule, "g": games, "done": {"EEE-FFF": True}})
        self.assertEqual([r["gid"] for r in rows], ["CCC-DDD"])                       # watched game, finished game and a game that has not started are all absent
        self.assertEqual((rows[0]["away_score"], rows[0]["home_score"], rows[0]["status"]), (3, 0, "Q1 14:40"))       # position 120 - start 100 - delay 5 = 15 s: the first play is finished, the second is not
        later = json.loads(json.dumps(games)); later["CCC-DDD"]["plays"][1]["score"] = {"away": 50, "home": 50}
        rows2 = node("console.log(JSON.stringify(S.liveTicker(D.s, D.g, D.done, 120, 'AAA-BBB')))", {"s": schedule, "g": later, "done": {}})
        self.assertEqual([(r["gid"], r["away_score"], r["home_score"]) for r in rows2], [("CCC-DDD", 3, 0), ("EEE-FFF", 3, 0)])
        none = node("console.log(JSON.stringify(S.liveTicker(D.s, {}, {}, 120, null)))", {"s": schedule})
        self.assertTrue(all(r["away_score"] == "–" for r in none))

    def test_history_facts_come_only_from_seasons_before_the_one_on_air(self):
        h = {"seasons": [{"season": 1, "champion": "ATL"}, {"season": 2, "champion": "MON"}, {"season": 3, "champion": "ATL"}]}
        f = node("console.log(JSON.stringify(S.historyFacts(D,'ATL','MON',4,4)))", h)
        self.assertIn("ATL has won the Diamond Coronation 2 times in 3 seasons.", f)
        self.assertIn("MON has won the Diamond Coronation 1 time in 3 seasons.", f)
        self.assertEqual(node("console.log(JSON.stringify(S.historyFacts(D,'ATL','MON',4,4)))", {"seasons": []}), [])
        # the season on air is excluded even when the history already holds it (a season is published the moment it closes)
        f3 = node("console.log(JSON.stringify(S.historyFacts(D,'ATL','MON',4,3)))", h)
        self.assertIn("ATL has won the Diamond Coronation 1 time in 2 seasons.", f3)
        self.assertEqual(f3[-1], "The most recent champion: MON.")
        self.assertEqual(node("console.log(JSON.stringify(S.historyFacts(D,'ATL','MON',4,1)))", h), [])
        # no provable season on air: nothing qualifies
        for bad in ("undefined", "NaN", "0", "null"):
            self.assertEqual(node("console.log(JSON.stringify(S.historyFacts(D,'ATL','MON',4,%s)))" % bad, h), [])
        # entries without a numbered season never qualify
        self.assertEqual(node("console.log(JSON.stringify(S.historyFacts(D,'ATL','MON',4,9)))", {"seasons": [{"champion": "ATL"}]}), [])


    def test_the_page_hands_history_facts_the_season_on_air_and_does_not_wait_for_live(self):
        src = open(os.path.join(ROOT, "site", "assets", "broadcast.js")).read()
        self.assertIn("historyFacts(history, g0.away, g0.home, 4, seasonOf(selected))", src)
        self.assertNotIn("atLive() && g0 && history", src)
        self.assertIn("/^S(\\d+)\\//", src)


if __name__ == "__main__":
    unittest.main()

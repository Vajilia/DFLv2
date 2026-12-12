"""Narrative continuity and chronological isolation across a LONG real history (opt-in: DFL_LONG_JOURNAL=<journal file>; each generation of ten seasons takes tens of minutes; three are run).

* A game changed in season 8 changes nothing published before it, across seven seasons of institutional memory.
* Stories never cite anything later than themselves (memory references point backwards only).
* Regenerating the same journal gives byte-identical stories.
* Each season's calls are made once per desk and club, and every call is revisited at its own season's close, with ten seasons running.
* Repetition (exact repeats of a recap sentence pattern by the same desk) is measured per season and written to DFL_LONG_OUT as a private measurement file; it is reported, never forced.
"""
import json
import os
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
PATH = os.environ.get("DFL_LONG_JOURNAL")
OUT = os.environ.get("DFL_LONG_OUT")
S = {}

if PATH:
    import synth_league as L
    import test_news as T
    from dflnews import profiles as P
    from dflsite import journal as J

    def setUpModule():
        T.CLUBS = P.load_clubs(os.path.join(ROOT, "data", "season1"))
        T.OUTLETS = P.outlets(T.CLUBS)
        S["journal"] = J.load(PATH)
        S["seasons"] = sorted({r["season"] for r in S["journal"].rows if r["kind"] == "game"})
        S["closes"] = tuple(S["seasons"])
        t0 = time.time()
        S["base"] = T.generate(S["journal"], closes=S["closes"])
        S["seconds_base"] = round(time.time() - t0, 1)

    def tearDownModule():
        T.tearDownModule()

    class Long(unittest.TestCase):
        def test_the_history_is_long(self):
            self.assertGreaterEqual(len(S["seasons"]), 8)

        def test_a_late_change_alters_nothing_published_before_it(self):
            late = S["seasons"][7]
            games = sorted((r for r in S["journal"].rows if r["kind"] == "game" and r["season"] == late and r["data"]["stat_group"] == "regular"), key=lambda r: (r["step"], r["data"]["gid"]))
            g = games[len(games) // 2]
            other = T.generate(L.altered(S["journal"], g["data"]["gid"], 41, 0), closes=S["closes"])
            step = g["step"]
            before_a = [i for i in S["base"] if i["step"] < step]
            before_b = [i for i in other if i["step"] < step]
            self.assertGreater(len(before_a), 10000)
            self.assertEqual(T.strip(before_a), T.strip(before_b))
            self.assertNotEqual(T.strip(S["base"]), T.strip(other))

        def test_memory_only_points_backwards_and_stays_within_the_desk(self):
            by_id = {i["id"]: i for i in S["base"]}
            n = 0
            for it in S["base"]:
                for c in it["claims"]:
                    for s in c.get("src", []):
                        if s["t"] == "item":
                            n += 1
                            ref = by_id[s["id"]]
                            self.assertLessEqual(ref["step"], it["step"])
                            self.assertEqual(ref["outlet"], it["outlet"])
            self.assertGreater(n, 100)

        def test_regeneration_is_identical(self):
            again = T.generate(S["journal"], closes=S["closes"])
            self.assertEqual(T.strip(S["base"]), T.strip(again))

        def test_calls_are_made_once_a_season_and_revisited_each_season(self):
            seen, res = {}, {}
            for i in S["base"]:
                if i["kind"] == "prediction":
                    k = (i["outlet"], i["season"], i["subject"]["club"])
                    seen[k] = seen.get(k, 0) + 1
                if i["kind"] == "resolution":
                    res[i["subject"]["prediction"]] = i["season"]
            self.assertTrue(all(v == 1 for v in seen.values()))
            self.assertEqual({k[1] for k in seen}, set(S["seasons"]))
            preds = {i["id"]: i for i in S["base"] if i["kind"] == "prediction"}
            self.assertEqual(set(res), set(preds))
            for pid, season in res.items():
                self.assertEqual(preds[pid]["season"], season)

        def test_measure_repetition_and_growth(self):
            per = {}
            seen_text = {}
            for it in S["base"]:
                if it["kind"] != "recap":
                    continue
                d = per.setdefault(it["season"], {"recaps": 0, "words": 0, "repeat_headlines": 0})
                d["recaps"] += 1
                d["words"] += it["words"]
                key = (it["outlet"], it["headline"])
                if key in seen_text:
                    d["repeat_headlines"] += 1
                seen_text[key] = it["season"]
            if OUT:
                with open(OUT, "w") as f:
                    json.dump({"seasons": per, "items": len(S["base"]), "seconds_base_generation": S["seconds_base"]}, f, indent=1, sort_keys=True)
            self.assertEqual(sorted(per), S["seasons"])

if __name__ == "__main__":
    if not PATH:
        print("skipped: set DFL_LONG_JOURNAL")
    else:
        unittest.main()

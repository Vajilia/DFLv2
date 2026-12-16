"""The narrative layer (src/dflnews): isolation, traceability, labels, determinism, distinguishable outlets, memory across seasons, no live AI, append-only archive.

The league is synthetic (tests/synth_league.py): 2 seasons of 8 weeks, 24 games a week, real club abbreviations. The generator runs as a separate process that is handed only a
growing slice file; the tests prove that changing anything the generator was not allowed to see changes none of the coverage written before it."""
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import synth_league as L  # noqa: E402
from dflnews import archive as A  # noqa: E402
from dflnews import engine as E  # noqa: E402
from dflnews import feeder as F  # noqa: E402
from dflnews import horizon as H  # noqa: E402
from dflnews import pipeline as PL  # noqa: E402
from dflnews import profiles as P  # noqa: E402
from dflnews import reader as R  # noqa: E402
from dflsite import journal as J  # noqa: E402

CLUBS = L.CLUBS
OUTLETS = P.outlets(CLUBS)
TMP = tempfile.mkdtemp(prefix="dflnews_")
_N = [0]


def generate(journal, closes=(1, 2)):
    """Run the pipeline in a fresh directory; returns the items in archive order."""
    _N[0] += 1
    d = os.path.join(TMP, f"run{_N[0]}")
    os.makedirs(d)
    PL.run(journal, os.path.join(d, "narrative.db"), os.path.join(d, "work"), CLUBS, OUTLETS, close_seasons=closes)
    arc = A.Archive(os.path.join(d, "narrative.db"))
    items = arc.items()
    arc.close()
    return items


JOURNAL = BASE = BYGID = None


JOURNAL_IDENT = {}


def setUpModule():
    """Build the synthetic league and the baseline narrative once (about 25 seconds); done here so that merely importing the module (test discovery) costs nothing."""
    global JOURNAL, BASE, BYGID
    JOURNAL = L.build_with_league_activity()
    BASE = generate(JOURNAL)
    BYGID = {r["data"]["gid"]: r for r in JOURNAL.rows if r["kind"] == "game"}
    for r in JOURNAL.rows:
        if r["kind"] == "identity":
            JOURNAL_IDENT.setdefault(r["data"]["id"], r["data"]["name"])


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def strip(items):
    return [json.dumps(i, sort_keys=True) for i in items]


class Isolation(unittest.TestCase):
    SEGMENT_WEEK = 5            # a week with games in slots 3sunM, 4sunA and 5sunE (the real schedule has no games in week 5 of season 2)

    def pick(self, season, week, slot):
        return sorted((r for r in JOURNAL.rows if r["step"] == J.step_id(season, week, slot) and r["data"]["stat_group"] == "regular"), key=lambda r: r["data"]["gid"])

    def test_the_far_future_changes_nothing_published_before_it(self):
        g = self.pick(2, 6, "5sunE")[0]["data"]["gid"]
        other = generate(L.altered(JOURNAL, g, 41, 0), closes=(1, 2))
        step = BYGID[g]["step"]
        self.assertNotEqual(strip(BASE), strip(other))
        before_a = [i for i in BASE if i["step"] < step]
        before_b = [i for i in other if i["step"] < step]
        self.assertGreater(len(before_a), 500)
        self.assertEqual(strip(before_a), strip(before_b))

    def test_a_game_in_the_same_hard_gate_segment_is_invisible(self):
        """Segment B (Sunday): changing the 4sunA game must not change a word of the stories about the 3sunM and 5sunE games of that week."""
        season, week = 2, self.SEGMENT_WEEK
        mid = self.pick(season, week, "4sunA")[0]["data"]["gid"]
        other = generate(L.altered(JOURNAL, mid, 0, 38), closes=(1, 2))
        sib_gids = {r["data"]["gid"] for slot in ("3sunM", "5sunE") for r in self.pick(season, week, slot)}
        a = [i for i in BASE if i["kind"] == "recap" and i["subject"]["gid"] in sib_gids]
        b = [i for i in other if i["kind"] == "recap" and i["subject"]["gid"] in sib_gids]
        self.assertGreater(len(a), 5)
        self.assertEqual(strip(a), strip(b))
        # while the story about the changed game itself, and later coverage, does change
        self.assertNotEqual(strip([i for i in BASE if i["subject"].get("gid") == mid]), strip([i for i in other if i["subject"].get("gid") == mid]))
        self.assertNotEqual(strip([i for i in BASE if i["step"] > J.step_id(season, week, "5sunE")]), strip([i for i in other if i["step"] > J.step_id(season, week, "5sunE")]))

    def test_saturday_night_is_invisible_to_a_saturday_afternoon_story_in_the_same_segment(self):
        season, week = 1, 4
        night = self.pick(season, week, "2satN")[0]["data"]["gid"]
        other = generate(L.altered(JOURNAL, night, 55, 3), closes=(1, 2))
        # the Ambassador (tour) games of that afternoon share the segment: their stories (if any) must not move
        afternoon = [r["data"]["gid"] for r in JOURNAL.rows if r["step"] == J.step_id(season, week, "1satA")]
        a = [i for i in BASE if i["kind"] == "recap" and i["subject"]["gid"] in afternoon]
        b = [i for i in other if i["kind"] == "recap" and i["subject"]["gid"] in afternoon]
        self.assertEqual(strip(a), strip(b))
        # the second night game of the same segment is also unaffected
        sib = [r["data"]["gid"] for r in self.pick(season, week, "2satN")[1:]]
        self.assertEqual(strip([i for i in BASE if i["subject"].get("gid") in sib]), strip([i for i in other if i["subject"].get("gid") in sib]))

    def test_slice_never_holds_anything_past_the_horizon(self):
        d = tempfile.mkdtemp(dir=TMP)
        fe = F.Feeder(os.path.join(d, "s.db"))
        h = J.step_id(1, 3, "2satN")
        fe.advance(JOURNAL, h)
        db = sqlite3.connect(fe.path)
        self.assertEqual(db.execute("SELECT MAX(step) FROM journal").fetchone()[0], h)
        db.close()
        with self.assertRaises(J.JournalError):
            fe.advance(JOURNAL, J.step_id(1, 2, "2satN"))

    def test_reader_refuses_a_slice_past_its_horizon(self):
        d = tempfile.mkdtemp(dir=TMP)
        fe = F.Feeder(os.path.join(d, "s.db"))
        fe.advance(JOURNAL, J.step_id(1, 3, "2satN"))
        with self.assertRaises(R.HorizonError):
            R.Reader(fe.path).sync(J.step_id(1, 2, "2satN"))

    def test_overlay_must_be_a_game_row(self):
        d = tempfile.mkdtemp(dir=TMP)
        fe = F.Feeder(os.path.join(d, "s.db"))
        fe.advance(JOURNAL, J.step_id(1, 1, "0pre"))
        rd = R.Reader(fe.path).sync(J.step_id(1, 1, "0pre"))
        bad = {"n": 1, "step": J.step_id(1, 1, "0pre"), "kind": "identity", "season": 1, "data": {"id": 1, "name": "x", "pos": "QB"}}
        with self.assertRaises(R.HorizonError):
            rd.with_game(bad)

    def test_horizon_rule(self):
        self.assertEqual(H.horizon_before(J.step_id(3, 7, "1satA")), J.step_id(3, 7, "0pre"))
        self.assertEqual(H.horizon_before(J.step_id(3, 7, "2satN")), J.step_id(3, 7, "0pre"))
        self.assertEqual(H.horizon_before(J.step_id(3, 7, "4sunA")), J.step_id(3, 7, "2satN"))
        self.assertEqual(H.horizon_before(J.step_id(3, 7, "6mon")), J.step_id(3, 7, "5sunE"))
        self.assertEqual(H.segment_close(J.step_id(3, 7, "3sunM")), J.step_id(3, 7, "5sunE"))


class Traceability(unittest.TestCase):
    @staticmethod
    def games_upto(step, extra=None):
        return [r for r in JOURNAL.rows if r["kind"] == "game" and (r["step"] <= step or r["data"]["gid"] == extra)]

    @staticmethod
    def record(rows, club, season, through=None):
        w = l = t = 0
        for r in rows:
            d = r["data"]
            if r["season"] != season or d["stat_group"] != "regular" or club not in (d["home"], d["away"]):
                continue
            b = d["box"]
            side = "home" if d["home"] == club else "away"
            if b["tie"]:
                t += 1
            elif b["winner"] == side:
                w += 1
            else:
                l += 1
            if through and d["gid"] == through:
                break
        return [w, l, t]

    def test_every_fact_recomputes_from_the_journal_under_the_horizon_rule(self):
        by_id = {i["id"]: i for i in BASE}
        checked = 0
        for it in BASE:
            gid = it["subject"].get("gid")
            rows = self.games_upto(it["horizon"], extra=gid)
            if it["kind"] in ("weekly", "prediction", "resolution"):
                rows = self.games_upto(it["step"])
            for c in it["claims"]:
                if c["tag"] != "fact":
                    continue
                self.assertTrue(c["src"], it["id"])
                got, txvals = [], []
                for s in c["src"]:
                    if s["t"] == "box":
                        node = BYGID[s["gid"]]["data"]["box"]
                        for part in s["path"].split("."):
                            node = node[int(part)] if isinstance(node, list) else node[part]
                        got.append(node)
                    elif s["t"] == "game":
                        node = BYGID[s["gid"]]["data"][s["path"]]
                        self.assertEqual(c["vals"][0], node, (it["id"], c["text"]))
                        got = c["vals"]
                    elif s["t"] == "record":
                        self.assertEqual(c["vals"], self.record(rows, s["club"], s["season"], s["through"]), (it["id"], c["text"]))
                        got = c["vals"]
                    elif s["t"] == "series":
                        a, b, t = 0, 0, 0
                        for r in rows:
                            d = r["data"]
                            if d["stat_group"] == "regular" and {d["home"], d["away"]} == {s["a"], s["b"]}:
                                x = self.record([r], s["a"], r["season"])
                                a, b, t = a + x[0], b + x[1], t + x[2]
                        self.assertEqual(c["vals"], [a, b, t])
                        got = c["vals"]
                    elif s["t"] == "tx":
                        row = next(r for r in JOURNAL.rows if r["kind"] == "transaction" and r["data"].get("event") == s["event"])
                        self.assertLessEqual(row["step"], it["horizon"])
                        txvals.append(list(row["data"]["gives"][s["side"]]))
                    elif s["t"] == "award":
                        row = next(r for r in JOURNAL.rows if r["kind"] == "award" and r["step"] == s["step"] and r["data"]["award"] == s["award"])
                        self.assertLessEqual(row["step"], it["step"])
                        recs = row["data"]["recipients"]
                        if c["vals"][0] is None:
                            self.assertEqual(c["vals"][1], len([p for p in recs if p["club"] is None]))
                        elif isinstance(c["vals"][0], str):
                            self.assertEqual(c["vals"][1], len([p for p in recs if p["club"] == c["vals"][0]]))
                        else:
                            clubbed = [p for p in recs if p["club"] is not None]
                            self.assertEqual(c["vals"], [len(clubbed), len({p["club"] for p in clubbed})])
                        got = c["vals"]
                    elif s["t"] == "item":
                        ref = by_id[s["id"]]
                        self.assertEqual(ref["outlet"], it["outlet"])
                        self.assertIn(ref["kind"], ("prediction", "resolution"))
                        self.assertLessEqual(ref["step"], it["step"])
                        got = c["vals"]
                    else:
                        self.fail(f"unhandled source type {s['t']}")
                if txvals and c.get("derive") != "counts":
                    self.assertEqual(c["vals"], txvals, (it["id"], c["text"]))
                    names = {p: (JOURNAL_IDENT.get(p) or "an unnamed player") for side in txvals for p in side}
                    for p, n in names.items():
                        if p in c["vals"][0] + (c["vals"][1] if len(c["vals"]) > 1 else []):
                            self.assertIn(n, c["text"], (it["id"], c["text"]))
                if c["src"][0]["t"] == "box":
                    self.assertEqual(c["vals"], got)
                    if c.get("derive") == "sum_pairs":
                        v = c["vals"]
                        for total in (v[0] + v[1], v[2] + v[3]):
                            self.assertIn(str(total), c["text"], (it["id"], c["text"]))
                    else:
                        for v in c["vals"]:
                            if isinstance(v, (int, str)):
                                self.assertIn(str(v), c["text"], (it["id"], c["text"]))
                checked += 1
        self.assertGreater(checked, 3000)
        kinds = {i["kind"] for i in BASE}
        self.assertTrue({"recap", "weekly", "prediction", "resolution", "trade", "honors"} <= kinds, kinds)

    def test_tags_and_labels(self):
        for it in BASE:
            for i, c in enumerate(it["claims"]):
                self.assertIn(c["tag"], ("fact", "opinion", "speculation"))
                if c["tag"] == "opinion":
                    self.assertTrue(c["basis"], (it["id"], c["text"]))
                    for b in c["basis"]:
                        self.assertEqual(it["claims"][b]["tag"], "fact")
                if c["tag"] == "speculation":
                    self.assertEqual(it["kind"], "prediction")
                    self.assertTrue(it["claims"][c["basis"][0]]["tag"] == "fact")
            if it["kind"] == "prediction":
                self.assertIn("speculation", [c["tag"] for c in it["claims"]])

    def test_predictions_use_only_what_was_public_when_made(self):
        for it in BASE:
            if it["kind"] == "prediction":
                n = it["subject"]["games_played"]
                club, season = it["subject"]["club"], it["season"]
                rows = [r for r in JOURNAL.rows if r["kind"] == "game" and r["step"] <= it["step"]]
                self.assertEqual(sum(self.record(rows, club, season)), n)

    def test_no_hidden_words_and_no_invented_quotes(self):
        for it in BASE:
            text = it["text"]
            for name in sorted({n for n in JOURNAL_IDENT.values() if n}, key=len, reverse=True):          # a surname such as "Morales" is not the word it starts with
                text = text.replace(name, "")
            self.assertIsNone(J.HIDDEN_WORDS.search(text), it["text"])
            self.assertNotIn('"', it["text"])
            self.assertNotIn("“", it["text"])
            self.assertEqual(it["text"], " ".join(c["text"] for c in it["claims"]))


class Outlets(unittest.TestCase):
    def test_eleven_outlets_with_the_right_loyalties(self):
        self.assertEqual(len(OUTLETS), 11)
        scopes = [o["scope"] for o in OUTLETS]
        self.assertEqual((scopes.count("division"), scopes.count("conference"), scopes.count("league")), (8, 2, 1))
        div = [o for o in OUTLETS if o["scope"] == "division"]
        self.assertTrue(all(len(o["loyal"]) == 6 for o in div))
        self.assertEqual(sorted(c for o in div for c in o["loyal"]), sorted(CLUBS))
        self.assertTrue(all(len(o["loyal"]) == 24 for o in OUTLETS if o["scope"] == "conference"))
        self.assertTrue(all(o["name_status"] == "placeholder" for o in OUTLETS))

    def test_profiles_are_distinct(self):
        self.assertEqual(len({tuple(sorted(o["traits"].items())) for o in OUTLETS}), 11)
        self.assertEqual(len({o["name"] for o in OUTLETS}), 11)

    def test_different_outlets_tell_the_same_game_differently(self):
        by_gid = {}
        for i in BASE:
            if i["kind"] == "recap":
                by_gid.setdefault(i["subject"]["gid"], []).append(i)
        multi = [v for v in by_gid.values() if len(v) >= 2]
        self.assertGreater(len(multi), 100)
        differing = sum(1 for v in multi if len({x["text"] for x in v}) == len(v))
        self.assertGreater(differing / len(multi), 0.99)
        # the facts are common ground: every outlet that states the final states the same one
        for v in multi[:200]:
            finals = {tuple(c["vals"]) for x in v for c in x["claims"] if c["tag"] == "fact" and c["src"][0].get("path", "").startswith("final.")}
            self.assertLessEqual(len({tuple(sorted(f)) for f in finals}), 1)

    def test_silence_is_allowed(self):
        covered = {i["subject"]["gid"] for i in BASE if i["kind"] == "recap" and i["outlet"] == "league"}
        games = [r["data"]["gid"] for r in JOURNAL.rows if r["kind"] == "game"]
        self.assertGreater(len(covered), 0)
        self.assertLess(len(covered), len(games) * 0.6)
        self.assertEqual(sum(1 for i in BASE if i["kind"] == "recap" and i["outlet"] == "league" and i["subject"]["gid"] == next(iter(covered))), 1)

    def test_bias_never_changes_the_facts(self):
        for it in BASE:
            if it["kind"] != "recap":
                continue
            gid = it["subject"]["gid"]
            fin = BYGID[gid]["data"]["final"]
            lead = it["claims"][0]["vals"]
            self.assertEqual(sorted(lead), sorted([fin["home"], fin["away"]]))

    def test_recap_length_is_reported_not_padded(self):
        w = sorted(i["words"] for i in BASE if i["kind"] == "recap")
        self.assertLessEqual(w[-1], E.MAX_WORDS)
        for i in BASE:
            if i["kind"] == "recap":
                sentences = [c["text"] for c in i["claims"]]
                self.assertEqual(len(sentences), len(set(sentences)))


class LeagueActivity(unittest.TestCase):
    def test_trades_are_covered_by_the_desks_that_own_them(self):
        trades = [i for i in BASE if i["kind"] == "trade"]
        self.assertGreater(len(trades), 20)
        loyal = {o["id"]: set(o["loyal"]) for o in OUTLETS}
        for t in trades:
            clubs = set(t["subject"]["clubs"])
            if t["outlet"].startswith("div-"):
                self.assertTrue(clubs & loyal[t["outlet"]], t["id"])
        self.assertTrue({"div-"} <= {t["outlet"][:4] for t in trades})
        # a trade is covered by several desks but not by all eleven; and never before it happened
        by_event = {}
        for t in trades:
            by_event.setdefault(t["subject"]["event"], set()).add(t["outlet"])
        self.assertTrue(all(len(v) < 11 for v in by_event.values()))
        for t in trades:
            ev = next(r for r in JOURNAL.rows if r["kind"] == "transaction" and r["data"].get("event") == t["subject"]["event"])
            self.assertEqual(t["step"], ev["step"])

    def test_trade_stories_make_no_valuations(self):
        for t in (i for i in BASE if i["kind"] == "trade"):
            self.assertEqual({c["tag"] for c in t["claims"]}, {"fact"})
            self.assertNotRegex(t["text"], r"(?i)\b(steal|fleece|win the trade|lopsided|better player|worth)\b")

    def test_honors_appear_at_the_step_they_became_public(self):
        hon = [i for i in BASE if i["kind"] == "honors"]
        self.assertGreater(len(hon), 8)
        self.assertEqual({i["step"] for i in hon}, {J.step_id(s, w, "7post") for s in (1, 2) for w in (97, 98)})
        self.assertTrue(any(i["outlet"] == "league" for i in hon))
        self.assertTrue(any(i["outlet"].startswith("div-") for i in hon))

    def test_a_later_trade_changes_nothing_published_before_it(self):
        ev = next(r for r in JOURNAL.rows if r["kind"] == "transaction" and r["data"]["type"] == "trade" and r["data"]["week"] == 3)
        changed = J.Journal()
        for r in JOURNAL.rows:
            d = json.loads(json.dumps(r["data"]))
            if r["kind"] == "transaction" and d.get("event") == ev["data"]["event"]:
                d["gives"] = {"club": [], "to_club": d["gives"]["club"] + d["gives"]["to_club"]}
            changed.append(r["step"], r["kind"], r["season"], d)
        other = generate(changed)
        before_a = [i for i in BASE if i["step"] < ev["step"]]
        before_b = [i for i in other if i["step"] < ev["step"]]
        self.assertGreater(len(before_a), 100)
        self.assertEqual(strip(before_a), strip(before_b))
        self.assertNotEqual(strip([i for i in BASE if i["step"] >= ev["step"]]), strip([i for i in other if i["step"] >= ev["step"]]))


class RealBoxScores(unittest.TestCase):
    """The pipeline on journal rows built from real engine game records (the eleven-game fixture of the statistics tests, play engine and spatial engine)."""

    @classmethod
    def setUpClass(cls):
        import gzip
        from dflsite import journal_games as JG
        with gzip.open(os.path.join(ROOT, "tests", "fixtures", "stats_v1", "games.json.gz")) as f:
            games = json.loads(f.read())
        by_city = {c["city"]: {"abbr": a, "name": c["name"], "colors": ["#111111"]} for a, c in CLUBS.items()}
        ident = {int(p): {"name": f"Player {p}", "pos": "QB"} for g in games for p in g["players"]}
        cls.journal = JG.from_archive_games(games, by_city, ident, JG.week_maps(os.path.join(ROOT, "data", "season1")))
        cls.items = generate(cls.journal, closes=())

    def test_real_games_produce_stories_with_names_from_the_box_score(self):
        recaps = [i for i in self.items if i["kind"] == "recap"]
        self.assertGreater(len(recaps), 10)
        named = [i for i in recaps if any(c["src"][0]["path"].startswith("scoring_plays") for c in i["claims"] if c["tag"] == "fact" and c["src"][0]["t"] == "box")]
        self.assertGreater(len(named), 3)
        for i in named:
            self.assertRegex(i["text"], r"Player \d+ scored")

    def test_every_real_game_is_covered_by_the_desks_of_its_clubs(self):
        covered = {i["subject"]["gid"] for i in self.items if i["kind"] == "recap" and i["outlet"].startswith(("div-", "conf-"))}
        self.assertEqual(covered, {r["data"]["gid"] for r in self.journal.rows})

    def test_future_games_do_not_change_earlier_real_stories(self):
        last = self.journal.rows[-1]
        changed = L.altered(self.journal, last["data"]["gid"], 0, 77)
        other = generate(changed, closes=())
        step = last["step"]
        self.assertEqual(strip([i for i in self.items if i["step"] < step]), strip([i for i in other if i["step"] < step]))


class Memory(unittest.TestCase):
    def test_a_call_is_revisited_and_remembered_across_the_season_boundary(self):
        preds = [i for i in BASE if i["kind"] == "prediction"]
        res = [i for i in BASE if i["kind"] == "resolution"]
        self.assertGreater(len(preds), 20)
        self.assertEqual(len(preds), len(res))
        ids = {p["id"] for p in preds}
        self.assertTrue(all(r["subject"]["prediction"] in ids for r in res))
        # some calls were wrong and the desk says so
        self.assertTrue(any(not r["subject"]["right"] for r in res))
        self.assertTrue(any(r["subject"]["right"] for r in res))
        # in season 2 the desk that revisited a call in season 1 mentions it, once, in its first weekly story
        s2 = [i for i in BASE if i["kind"] == "weekly" and i["season"] == 2]
        recalls = [i for i in s2 if any(c["src"][0]["t"] == "item" for c in i["claims"] if c["tag"] == "fact")]
        self.assertGreater(len(recalls), 3)
        for outlet in {i["outlet"] for i in recalls}:
            firsts = [i for i in s2 if i["outlet"] == outlet]
            self.assertEqual(len([i for i in firsts if any(c["src"][0]["t"] == "item" for c in i["claims"] if c["tag"] == "fact")]), 1)
            self.assertTrue(any(c["src"][0]["t"] == "item" for c in firsts[0]["claims"] if c["tag"] == "fact"))

    def test_a_desk_calls_each_of_its_clubs_once_a_season(self):
        seen = {}
        for i in BASE:
            if i["kind"] == "prediction":
                k = (i["outlet"], i["season"], i["subject"]["club"])
                seen[k] = seen.get(k, 0) + 1
        self.assertTrue(all(v == 1 for v in seen.values()))
        self.assertEqual({k[0] for k in seen}, {o["id"] for o in OUTLETS if o["scope"] == "division"})

    def test_resolutions_are_only_written_at_the_close(self):
        for i in BASE:
            if i["kind"] == "resolution":
                self.assertEqual(i["step"], J.step_id(i["season"], 98, "7post"))


class Archive(unittest.TestCase):
    def test_deterministic(self):
        again = generate(JOURNAL)
        self.assertEqual(strip(BASE), strip(again))

    def test_append_only_and_content_addressed(self):
        d = tempfile.mkdtemp(dir=TMP)
        a = A.Archive(os.path.join(d, "n.db"))
        body = {k: v for k, v in BASE[-1].items() if k != "id"}
        try:
            got = a.add(body)
            self.assertEqual(got["id"], BASE[-1]["id"])
            with self.assertRaises(A.ArchiveError):
                a.add(body)
            early = dict(body, step=J.step_id(1, 1, "0pre"), headline="earlier")
            with self.assertRaises(A.ArchiveError):
                a.add(early)
        finally:
            a.close()

    def test_items_are_ordered_in_history(self):
        steps = [i["step"] for i in BASE]
        self.assertEqual(steps, sorted(steps))


class NoLiveAI(unittest.TestCase):
    def test_no_network_or_model_imports_in_the_narrative_package(self):
        banned = re.compile(r"^\s*(import|from)\s+(socket|urllib|http|requests|anthropic|openai|ssl|ftplib|smtplib)\b", re.M)
        for f in os.listdir(os.path.join(ROOT, "src", "dflnews")):
            if f.endswith(".py"):
                with open(os.path.join(ROOT, "src", "dflnews", f)) as fh:
                    src = fh.read()
                self.assertIsNone(banned.search(src), f)

    def test_the_package_does_not_touch_the_simulation(self):
        pat = re.compile(r"^\s*(import|from)\s+(dfl|dfl\.\w+)\b", re.M)
        for f in os.listdir(os.path.join(ROOT, "src", "dflnews")):
            if f.endswith(".py"):
                with open(os.path.join(ROOT, "src", "dflnews", f)) as fh:
                    self.assertIsNone(pat.search(fh.read()), f)


if __name__ == "__main__":
    unittest.main()

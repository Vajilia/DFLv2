"""Public journal, horizon slices and the transactions feed.

The central property: a feed for a horizon depends only on journal rows at or before that horizon. It is tested three ways: from the full journal, from a physical slice
file, and from a journal whose later rows were changed or removed."""
import copy
import gzip
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from dflsite import journal as J  # noqa: E402
from dflsite import transactions as T  # noqa: E402
from dflsite import awards as A  # noqa: E402

with gzip.open(os.path.join(ROOT, "tests", "fixtures", "journal_v1", "ledger_excerpt.json.gz"), "rt") as _f:
    FIX = json.load(_f)


def ident(pid):
    r = FIX["identity"].get(str(pid))
    return (r["name"], r["pos"]) if r else None


def journal(events=None, identity=ident):
    return J.from_ledger_events(FIX["events"] if events is None else events, FIX["abbr"], identity)


class Rows(unittest.TestCase):
    def test_steps_sort_in_broadcast_order(self):
        steps = [J.step_id(1, 3, s) for s in J.SLOTS]
        self.assertEqual(steps, sorted(steps))
        self.assertLess(J.step_id(1, 3, "7post"), J.step_id(1, 4, "0pre"))
        self.assertLess(J.step_id(1, 44, "7post"), J.step_id(2, 0, "0pre"))

    def test_bad_steps_and_unknown_keys_are_refused(self):
        with self.assertRaises(J.JournalError):
            J.check_step("S1-W1-0pre")
        j = J.Journal()
        with self.assertRaises(J.JournalError):
            j.append("S001-W01-0pre", "transaction", 1, {"type": "sign", "overall": 80})
        with self.assertRaises(J.JournalError):
            j.append("S001-W01-0pre", "transaction", 1, {"type": "sign", "dead_cap": 3})

    def test_history_is_appended_never_inserted(self):
        j = J.Journal()
        j.append("S001-W02-0pre", "identity", 1, {"id": 1, "name": "A", "pos": "QB"})
        with self.assertRaises(J.JournalError):
            j.append("S001-W01-0pre", "identity", 1, {"id": 2, "name": "B", "pos": "QB"})

    def test_adapter_carries_only_public_kinds_and_fields(self):
        j = journal()
        kinds = {r["data"]["type"] for r in j.rows if r["kind"] == "transaction"}
        self.assertTrue(kinds <= set(J.PUBLIC_TRANSACTIONS))
        self.assertIn("trade", kinds)
        for r in j.rows:
            J.check_row(r)
        self.assertNotIn("dead", json.dumps(j.rows))

    def test_a_player_with_no_public_identity_has_a_null_name_not_a_guess(self):
        j = journal(identity=lambda pid: None)
        self.assertTrue(all(r["data"]["name"] is None for r in j.rows if r["kind"] == "identity"))

    def test_save_load_round_trip(self):
        j = journal()
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "j.sqlite")
            J.save(j, p)
            self.assertEqual(J.load(p).digest(), j.digest())
            with self.assertRaises(J.JournalError):
                J.save(j, p)


class Horizon(unittest.TestCase):
    H = "S001-W02-0pre"

    def test_feed_at_a_horizon_is_the_same_from_the_slice_and_from_an_altered_future(self):
        full = journal()
        a, _ = T.build(full, self.H)
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "full.sqlite")
            J.save(full, src)
            dest = os.path.join(d, "slice.sqlite")
            J.slice_file(src, dest, self.H)
            self.assertLess(len(J.load(dest).rows), len(full.rows))
            self.assertTrue(all(r["step"] <= self.H for r in J.load(dest).rows))
            b, _ = T.build(J.load(dest), self.H)
        # alter everything after the horizon: change clubs, delete rows, add rows
        later = copy.deepcopy(FIX["events"])
        for e in later:
            if e["week"] > 2:
                if "club" in e:
                    e["club"] = "Alabama"
                e["id"] += 7
        later = [e for e in later if not (e["week"] > 2 and e["kind"] == "release")]
        later.append({"id": 99999, "year": 2000, "week": 5, "kind": "sign", "club": "Alabama", "pid": 1, "slot": "roster", "cap_hit": "99"})
        c, _ = T.build(journal(events=later), self.H)
        self.assertEqual(a, b)
        self.assertEqual(a, c)

    def test_nothing_after_the_horizon_is_in_the_feed(self):
        files, summary = T.build(journal(), self.H)
        for rel, body in files.items():
            if rel.startswith("transactions/S"):
                for it in json.loads(body)["items"]:
                    self.assertLessEqual(it["step"], self.H)
        full, _ = T.build(journal(), "S001-W44-7post")
        self.assertGreater(len(full), len(files))

    def test_earlier_feed_files_are_unchanged_when_the_horizon_advances(self):
        a, _ = T.build(journal(), "S001-W01-0pre")
        b, _ = T.build(journal(), "S001-W03-0pre")
        s1 = json.loads(a["transactions/S001.json"])["items"]
        s2 = json.loads(b["transactions/S001.json"])["items"]
        self.assertEqual(s1, s2[:len(s1)], "published items are never rewritten, only added to")

    def test_deterministic_and_public(self):
        a, sa = T.build(journal(), "S001-W04-0pre")
        b, sb = T.build(journal(), "S001-W04-0pre")
        self.assertEqual(a, b)
        self.assertEqual(sa, sb)
        for rel, body in a.items():
            T.check_public(json.loads(body)) if "items" in json.loads(body) else None

    def test_player_file_lists_her_moves_and_trade_partners(self):
        files, _ = T.build(journal(), "S001-W04-0pre")
        trade = next(it for it in json.loads(files["transactions/S001.json"])["items"] if it["type"] == "trade" and it["gives"]["club"])
        pid = trade["gives"]["club"][0]["id"]
        doc = json.loads(files[f"transactions/players/{pid}.json"])
        self.assertIn(trade["n"], [i["n"] for i in doc["items"]])


with gzip.open(os.path.join(ROOT, "tests", "fixtures", "journal_v1", "honors_excerpt.json.gz"), "rt") as _g:
    HONORS = json.load(_g)


class Awards(unittest.TestCase):
    def test_rows_come_from_recorded_documents_only(self):
        j = J.from_honors_docs(HONORS)
        self.assertEqual({r["data"]["award"] for r in j.rows}, {"tour_ring", "tiara"})
        none = [dict(d, status="not_recorded") for d in HONORS]
        self.assertEqual(J.from_honors_docs(none).rows, [])

    def test_rings_are_public_at_the_bowl_and_tiaras_at_the_year_close(self):
        j = J.from_honors_docs(HONORS)
        before_close, _ = A.build(j, J.step_id(3, 97, "7post"))
        self.assertEqual({it["award"] for it in json.loads(before_close["awards/S003.json"])["items"]}, {"tour_ring"})
        after, _ = A.build(j, J.step_id(3, 98, "7post"))
        self.assertEqual({it["award"] for it in json.loads(after["awards/S003.json"])["items"]}, {"tour_ring", "tiara"})
        early, _ = A.build(j, J.step_id(3, 96, "7post"))
        self.assertNotIn("awards/S003.json", early)

    def test_player_accomplishments_and_staff_without_ids(self):
        j = J.from_honors_docs(HONORS)
        files, summary = A.build(j, J.step_id(3, 98, "7post"))
        tiara = next(d for d in HONORS if d["kind"] == "tiara")
        pid = next(r["id"] for r in tiara["recipients"] if "id" in r)
        doc = json.loads(files[f"awards/players/{pid}.json"])
        self.assertIn("tiara", [i["award"] for i in doc["items"]])
        season = json.loads(files["awards/S003.json"])
        staff = [r for it in season["items"] for r in it["recipients"] if "id" not in r]
        self.assertTrue(staff, "staff recipients appear in the season file without ids")
        self.assertEqual(json.loads(files["awards/index.json"])["not_recorded_by_the_league"], A.NOT_RECORDED)

    def test_future_is_isolated_and_files_are_stable(self):
        j = J.from_honors_docs(HONORS)
        a, _ = A.build(j, J.step_id(3, 97, "7post"))
        altered = [dict(d, recipients=[]) if d["kind"] == "tiara" else d for d in HONORS]
        b, _ = A.build(J.from_honors_docs(altered), J.step_id(3, 97, "7post"))
        self.assertEqual(a, b)

    def test_merged_journal_keeps_order_and_feeds_independent(self):
        both = J.merge(journal(), J.from_honors_docs(HONORS))
        steps = [r["step"] for r in both.rows]
        self.assertEqual(steps, sorted(steps))
        t_only, _ = T.build(journal(), "S003-W98-7post")
        t_merged, _ = T.build(both, "S003-W98-7post")
        self.assertEqual(t_only, t_merged)


if __name__ == "__main__":
    unittest.main()

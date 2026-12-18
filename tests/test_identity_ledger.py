"""The identity ledger (tools/identity_ledger.py): written at each year close of a small real league, it is append-only and idempotent, refuses a mid-year league, and lets the
journal builder name everybody the finished league no longer holds. Runs a disposable play-level league for two years (about 90 s)."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def tool(*args):
    r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", args[0]), *args[1:]], capture_output=True, text=True, cwd=ROOT)
    return r.returncode, r.stdout, r.stderr


class Ledger(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(prefix="idledger_")
        cls.league, cls.led = os.path.join(cls.d, "t.dfl"), os.path.join(cls.d, "led.sqlite")
        assert tool("league_store.py", "init", cls.league, "--seed", "970078", "--play-level")[0] == 0
        cls.snaps = []
        for _ in range(2):
            assert tool("league_store.py", "run", cls.league, "--years", "1")[0] == 0
            code, out, err = tool("identity_ledger.py", "snapshot", "--league", cls.league, "--ledger", cls.led)
            assert code == 0, err
            cls.snaps.append(json.loads(out))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d, ignore_errors=True)

    def test_one_snapshot_per_year_with_every_club_staffed(self):
        self.assertEqual([s["year"] for s in self.snaps], [2000, 2001])
        self.assertTrue(all(s["staff"] == 288 and s["players"] > 3000 for s in self.snaps))

    def test_each_year_records_the_club_of_every_rostered_player(self):
        db = sqlite3.connect(self.led)
        try:
            per_year = dict(db.execute("SELECT year, COUNT(*) FROM roster GROUP BY year").fetchall())
            clubs = db.execute("SELECT COUNT(DISTINCT club) FROM roster WHERE year = 2000").fetchone()[0]
            orphans = db.execute("SELECT COUNT(*) FROM roster r LEFT JOIN person p ON p.id = r.id WHERE p.id IS NULL").fetchone()[0]
        finally:
            db.close()
        self.assertEqual(sorted(per_year), [2000, 2001])
        self.assertTrue(all(n > 1500 for n in per_year.values()), per_year)
        self.assertEqual(clubs, 48)
        self.assertEqual(orphans, 0, "a roster row must belong to a person the ledger names")
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import identity_ledger as IL
        self.assertEqual(len(IL.load(self.led)["roster"]), sum(per_year.values()))

    def copy_ledger(self, name):
        dst = os.path.join(self.d, name)
        shutil.copyfile(self.led, dst)
        return dst

    def test_a_sound_ledger_verifies_and_a_truncated_or_altered_year_does_not(self):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import identity_ledger as IL
        self.assertEqual(IL.verify(self.led), [])
        cases = {
            "staff": "DELETE FROM staff WHERE year = 2001 AND rowid IN (SELECT rowid FROM staff WHERE year = 2001 LIMIT 5)",
            "roster": "DELETE FROM roster WHERE year = 2000 AND rowid IN (SELECT rowid FROM roster WHERE year = 2000 LIMIT 50)",
            "people": "DELETE FROM person WHERE first_year = 2001 AND id IN (SELECT id FROM person WHERE first_year = 2001 LIMIT 3)",
            "future year altered": "UPDATE person SET name = name || 'x' WHERE first_year = 2001 AND id IN (SELECT id FROM person WHERE first_year = 2001 LIMIT 1)",
            "early year altered": "UPDATE person SET pos = 'ZZ' WHERE first_year = 2000 AND id IN (SELECT id FROM person WHERE first_year = 2000 LIMIT 1)",
        }
        for name, sql in cases.items():
            path = self.copy_ledger("bad-" + name.replace(" ", "-") + ".sqlite")
            db = sqlite3.connect(path)
            self.assertGreater(db.execute(sql).rowcount, 0, name)
            db.commit()
            db.close()
            problems = IL.verify(path)
            self.assertTrue(problems, "%s must be detected" % name)

    def test_a_later_rename_keeps_the_earlier_name_and_is_flagged_not_hidden(self):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import identity_ledger as IL
        path = os.path.join(self.d, "rename.sqlite")
        year, players, staff, closed, means, roster = IL.read_league(self.league)                       # the league as it is at its second year close
        victim = players[0]
        fake = lambda _l, _s=None: (2000, players, staff, True, means, roster)
        renamed = [(i, ("Renamed Person" if i == victim[0] else n), p) for i, n, p in players]
        later = lambda _l, _s=None: (2001, renamed, staff, True, means, roster)
        from unittest import mock
        with mock.patch.object(IL, "read_league", fake):
            first = IL.snapshot(self.league, path)
        with mock.patch.object(IL, "read_league", later):
            second = IL.snapshot(self.league, path)
        self.assertEqual(first["conflicts"], 0)
        self.assertEqual(second["conflicts"], 1)
        self.assertEqual(IL.load(path)["people"][victim[0]][0], victim[1], "the earlier public name is the one kept")
        flagged = [x for x in IL.verify(path) if x.startswith("conflict")]
        self.assertEqual(len(flagged), 1)
        self.assertEqual([x for x in IL.verify(path) if not x.startswith("conflict")], [], "a flagged rename does not make the ledger unsound")

    def test_a_snapshot_is_idempotent_and_append_only(self):
        db = sqlite3.connect(self.led)
        before = db.execute("SELECT COUNT(*), SUM(id) FROM person").fetchone(), db.execute("SELECT COUNT(*) FROM staff").fetchone()
        db.close()
        code, _, _ = tool("identity_ledger.py", "snapshot", "--league", self.league, "--ledger", self.led)
        self.assertEqual(code, 0)
        db = sqlite3.connect(self.led)
        after = db.execute("SELECT COUNT(*), SUM(id) FROM person").fetchone(), db.execute("SELECT COUNT(*) FROM staff").fetchone()
        db.close()
        self.assertEqual(before, after)

    def test_the_journal_names_everyone_with_the_ledger(self):
        out = os.path.join(self.d, "j.journal")
        code, _, err = tool("build_narrative_journal.py", "--league", self.league, "--out", out, "--identity-ledger", self.led)
        self.assertEqual(code, 0, err)
        db = sqlite3.connect(f"file:{out}?mode=ro", uri=True)
        unnamed_ident = sum(1 for (b,) in db.execute("SELECT body FROM journal WHERE kind = 'identity'") if not json.loads(b).get("name"))
        unnamed_award = sum(1 for (b,) in db.execute("SELECT body FROM journal WHERE kind = 'award'") for r in json.loads(b)["recipients"] if not r.get("name"))
        db.close()
        self.assertEqual((unnamed_ident, unnamed_award), (0, 0))

    def test_a_league_in_the_middle_of_a_year_is_refused(self):
        mid = os.path.join(self.d, "mid.dfl")
        self.assertEqual(tool("league_store.py", "init", mid, "--seed", "970079", "--play-level")[0], 0)
        self.assertEqual(tool("league_store.py", "run", mid, "--events", "5")[0], 0)
        code, _, err = tool("identity_ledger.py", "snapshot", "--league", mid, "--ledger", os.path.join(self.d, "mid.sqlite"))
        self.assertNotEqual(code, 0)
        self.assertIn("year close", err)


if __name__ == "__main__":
    unittest.main()

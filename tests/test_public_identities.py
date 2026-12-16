"""Names of players who are on no public roster any more come from the public identity record (the narrative journal's identity rows), never from anything later or private."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from dflsite import journal as J  # noqa: E402


class Identities(unittest.TestCase):
    def journal_file(self):
        j = J.Journal()
        j.append("S001-W00-0pre", "identity", 1, {"id": 1, "name": "Ann One", "pos": "QB"})
        j.append("S001-W00-0pre", "identity", 1, {"id": 2, "name": None, "pos": None})          # withheld stays withheld
        j.append("S003-W00-0pre", "identity", 3, {"id": 3, "name": "Cy Three", "pos": "K"})
        j.append("S004-W00-0pre", "identity", 4, {"id": 1, "name": "Later Name", "pos": "P"})   # the first row for an id wins
        d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, d, True)
        path = os.path.join(d, "x.journal")
        J.save(j, path)
        return path

    def test_file_reader_keeps_first_named_row_and_skips_withheld(self):
        got = J.identities_from_file(self.journal_file())
        self.assertEqual(got, {1: (1, "Ann One", "QB"), 3: (3, "Cy Three", "K")})

    def test_merge_never_overrides_a_roster_and_never_uses_a_later_identity(self):
        ids = J.identities_from_file(self.journal_file())
        roster = {1: {"name": "Roster Ann", "pos": "QB"}}
        out = J.merge_public_identities(roster, ids, last_season=2)
        self.assertEqual(out, {1: {"name": "Roster Ann", "pos": "QB"}})                          # 3 was first public in season 3: not before season 2
        out = J.merge_public_identities({}, ids, last_season=3)
        self.assertEqual(out, {1: {"name": "Ann One", "pos": "QB"}, 3: {"name": "Cy Three", "pos": "K"}})
        self.assertNotIn(2, out)


if __name__ == "__main__":
    unittest.main()

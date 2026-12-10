"""Public statistics (src/dflsite/stats.py): box scores, player and team statistics, leaderboards, drives.

Boundaries: every derived number reconciles with the team totals the engine recorded, or is withheld (never guessed); the public documents carry
only allowlisted keys and no hidden-data words; a release is deterministic and immutable; stat groups (regular, postseason, tour, bowl) are never
mixed; players that cannot be placed on a side are listed as unattributed rather than assigned.

The fixture (tests/fixtures/stats_v1/games.json.gz) holds eleven decoded game records, five from the play engine and six from the spatial engine.
The spatial ones were renamed from season 1 to season 2 so both can sit in one league. One spatial game (S002/reg:w01:g16) holds a possession with no snap.
"""
import copy
import gzip
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from dflsite import stats as S  # noqa: E402
import export_stats  # noqa: E402

with gzip.open(os.path.join(ROOT, "tests", "fixtures", "stats_v1", "games.json.gz")) as _f:
    GAMES = json.loads(_f.read())

ZERO_SNAP_GAME = "S002/reg:w01:g16"      # the engine counted a possession that had no snap (half ended on a return penalty)


def teams_for(games):
    names = sorted({g[s] for g in games for s in ("home", "away")})
    return {n: {"abbr": "T%02d" % i, "name": n + " Test", "colors": ["#111111"]} for i, n in enumerate(names)}


TEAMS = teams_for(GAMES)


def ident_for(games, named=True):
    out = {}
    for g in games:
        for pid in g["players"]:
            out[int(pid)] = {"name": f"Player {pid}" if named else None, "pos": "QB"}
    return out


IDENT = ident_for(GAMES)


def feed_ids(games):
    return [(g, "g%03d" % i) for i, g in enumerate(games, 1)]


def release(games=GAMES, events=12):
    return S.build_release(feed_ids(games), TEAMS, IDENT, "league-test", events)


def box(rec):
    return S.box_score(rec, TEAMS, IDENT, "g001")


class Reconciliation(unittest.TestCase):
    def test_every_fixture_game_reconciles_except_the_known_one(self):
        for g in GAMES:
            c = S.check_integrity(g)
            self.assertTrue(c["scoring_matches_final"], g["gid"])
            self.assertTrue(c["yards_match_team"], g["gid"])
            self.assertTrue(c["plays_match_team"], g["gid"])
            self.assertTrue(c["drives_match_team"], g["gid"])

    def test_box_score_totals_equal_the_recorded_team_lines(self):
        for g in GAMES:
            b = box(g)
            self.assertEqual(b["final"]["home"], g["score"][0], g["gid"])
            self.assertEqual(b["final"]["away"], g["score"][1], g["gid"])
            sbp = b["scoring_by_period"]
            self.assertIsNotNone(sbp, g["gid"])
            self.assertEqual(sum(sbp["home"]), b["final"]["home"], g["gid"])
            self.assertEqual(sum(sbp["away"]), b["final"]["away"], g["gid"])
            self.assertEqual(len(sbp["home"]), g["periods"], g["gid"])

    def test_drive_count_and_results_when_present(self):
        for g in GAMES:
            b = box(g)
            self.assertTrue(b["drives"])
            self.assertEqual(len(b["drives"]), g["stats"][0]["drives"] + g["stats"][1]["drives"], g["gid"])
            # touchdowns scored on returns belong to no offensive possession, so drive touchdowns can only be fewer than the team touchdowns
            self.assertLessEqual(sum(1 for d in b["drives"] if d["result"] == "touchdown"), g["stats"][0]["td"] + g["stats"][1]["td"], g["gid"])
            for d in b["drives"]:
                self.assertIn(d["result"], S.DRIVE_RESULTS)

    def test_a_possession_with_no_snap_is_counted_as_the_engine_counts_it(self):
        g = next(x for x in GAMES if x["gid"] == ZERO_SNAP_GAME)
        drives = box(g)["drives"]
        self.assertEqual(len(drives), g["stats"][0]["drives"] + g["stats"][1]["drives"])
        empty = [d for d in drives if d["plays"] == 0]
        self.assertEqual(len(empty), 1)
        self.assertEqual(empty[0]["result"], "end of half")

    def test_timeouts_after_a_score_do_not_invent_a_possession(self):
        g = copy.deepcopy(next(x for x in GAMES if x["gid"] == "S001/reg:w01:g01"))
        rows = g["table"]
        i = next(n for n, r in enumerate(rows) if r["kind"] == "extra point")
        scorer = rows[i]["off"]
        rows.insert(i + 1, {"kind": "timeout", "off": 1 - scorer, "period": rows[i]["period"], "clock": rows[i]["clock"], "down": 1, "dist": 10, "yl": 25, "detail": []})
        base = next(x for x in GAMES if x["gid"] == "S001/reg:w01:g01")
        self.assertEqual(len(S.drive_rows(g)), len(S.drive_rows(base)))

    def test_a_drive_list_that_does_not_reconcile_is_withheld_not_guessed(self):
        g = copy.deepcopy(GAMES[0])
        g["stats"][0]["drives"] += 1
        self.assertFalse(S.check_integrity(g)["drives_match_team"])
        self.assertIsNone(box(g)["drives"])

    def test_a_tampered_team_total_is_reported_not_hidden(self):
        g = copy.deepcopy(GAMES[0])
        g["stats"][0]["rush_yds"] = g["stats"][0].get("rush_yds", 0) + 7
        self.assertFalse(S.check_integrity(g)["yards_match_team"])
        self.assertFalse(box(g)["integrity"]["yards_match_team"])


class Placement(unittest.TestCase):
    def test_every_listed_player_is_on_exactly_one_list(self):
        for g in GAMES:
            b = box(g)
            ids = [p["id"] for side in ("home", "away", "unattributed") for p in b["players"][side]]
            self.assertEqual(len(ids), len(set(ids)), g["gid"])
            self.assertEqual(set(ids), {int(k) for k in g["players"]}, g["gid"])

    def test_a_player_whose_only_stat_is_an_assisted_tackle_is_still_listed(self):
        """Regression: `ast` was missing from the recorded keys, which dropped such players from the box score."""
        g = next(x for x in GAMES if x["gid"] == "S001/reg:w01:g10")
        only_ast = [int(k) for k, v in g["players"].items() if {kk for kk, vv in v.items() if vv} == {"ast"}]
        self.assertTrue(only_ast)
        b = box(g)
        listed = {p["id"]: p for side in ("home", "away", "unattributed") for p in b["players"][side]}
        for pid in only_ast:
            self.assertEqual(listed[pid]["stats"], {"ast": g["players"][str(pid)]["ast"]})

    def test_derived_counts_equal_the_counts_the_engine_recorded(self):
        pairs = {"rec_td": "rec_td", "pass_td": "pass_td", "rush_td": "rush_td", "xp_att": "xp_att", "xp_made": "xp_made", "int": "int_thrown", "def_int": "int_made"}
        checked = 0
        for g in GAMES:
            derived, _, _ = S.derive_events(g)
            for pid, line in g["players"].items():
                for rk, dk in pairs.items():
                    if rk in line:
                        checked += 1
                        self.assertEqual(derived.get(int(pid), {}).get(dk, 0), line[rk], (g["gid"], pid, rk))
        self.assertGreater(checked, 100)


class PublicSchema(unittest.TestCase):
    def test_box_documents_pass_the_allowlist(self):
        for g in GAMES:
            S.check_public(box(g))

    def test_a_key_outside_the_allowlist_is_refused(self):
        b = box(GAMES[0])
        b["rating"] = 87
        with self.assertRaises(S.StatsError):
            S.check_public(b)
        b = box(GAMES[0])
        b["players"]["home"][0]["stats"]["speed"] = 3
        with self.assertRaises(S.StatsError):
            S.check_public(b)

    def test_hidden_data_words_are_refused_anywhere_in_a_document(self):
        for word in ("rating", "overall", "potential", "growth", "trait", "memory", "seed", "ballot"):
            b = box(GAMES[0])
            b["notes"] = [{word: 1}] if isinstance(b.get("notes"), list) else {word: 1}
            with self.assertRaises(S.StatsError, msg=word):
                S.check_public(b)

    def test_penalty_names_are_public_facts(self):
        b = box(GAMES[0])
        b["penalties"]["home"]["illegal formation"] = {"count": 1, "yards": 5}
        S.check_public(b)

    def test_whole_release_is_clean_json_without_hidden_words(self):
        files, _ = release()
        for rel, body in files.items():
            doc = json.loads(body)
            if doc.get("kind") in ("box", "player", "team", "leaders", "career_leaders", "identity", "index"):
                S.check_public(doc)


class Release(unittest.TestCase):
    def test_deterministic(self):
        a, sa = release()
        b, sb = release()
        self.assertEqual(a, b)
        self.assertEqual(sa, sb)
        self.assertEqual(S.release_name(12, a), S.release_name(12, b))

    def test_input_order_within_a_season_does_not_change_totals(self):
        a, _ = release(GAMES)
        b, _ = release(list(reversed(GAMES)))
        for rel in a:
            if rel.startswith(("players/", "teams/", "leaders/")):
                self.assertEqual(json.loads(a[rel]), json.loads(b[rel]), rel)

    def test_summary_counts(self):
        files, summary = release()
        self.assertEqual(summary["games"], len(GAMES))
        self.assertEqual(summary["seasons"], [1, 2])
        self.assertEqual(summary["drives_withheld"], 0)
        idx = json.loads(files["index.json"])
        self.assertEqual(len(idx["games"]), len(GAMES))
        self.assertEqual(sum(1 for e in idx["games"] if not e["drives"]), 0)
        for e in idx["games"]:
            self.assertEqual(S.hashlib.sha256(files[e["file"]]).hexdigest(), e["sha256"])

    def test_names_come_only_from_the_public_identity_map(self):
        files, _ = S.build_release(feed_ids(GAMES), TEAMS, ident_for(GAMES, named=False), "league-test", 12)
        b = json.loads(files[[k for k in files if k.startswith("games/")][0]])
        for side in ("home", "away", "unattributed"):
            for p in b["players"][side]:
                self.assertIsNone(p["name"])


class Groups(unittest.TestCase):
    def test_groups_follow_game_kind_and_never_mix(self):
        files, _ = release()
        idx = json.loads(files["index.json"])
        by = {e["gid"]: e["stat_group"] for e in idx["games"]}
        self.assertEqual(by["S001/reg:w01:g01"], "regular")
        self.assertEqual(by["S001/tour:r1:g01"], "tour")
        for rel, body in files.items():
            if rel.startswith("players/"):
                doc = json.loads(body)
                for groups in doc["seasons"].values():
                    self.assertTrue(set(groups) <= set(S.GROUP_ORDER))
                self.assertTrue(set(doc["career"]) <= set(S.CAREER_VIEWS))
                self.assertEqual(doc["default_career_view"], "regular")

    def test_career_totals_are_per_group_and_equal_the_sum_of_games(self):
        files, _ = release()
        career = json.loads(files["leaders/career.json"])
        self.assertIn("regular", career["groups"])
        # sum rushing yards by hand for the best career rusher in the regular group
        want = {}
        for g in GAMES:
            if S.group_of(g["kind"]) != "regular":
                continue
            for pid, line in g["players"].items():
                want[int(pid)] = want.get(int(pid), 0) + (line.get("rush_yds") or 0)
        top = career["groups"]["regular"]["rushing_yards"]["rows"][0]
        self.assertEqual(top["value"], max(want.values()))
        self.assertEqual(want[top["id"]], top["value"])

    def test_combined_career_view_is_the_sum_of_the_four_groups_and_regular_is_the_default(self):
        files, _ = release()
        career = json.loads(files["leaders/career.json"])
        self.assertEqual(career["default_view"], "regular")
        want = {}
        for g in GAMES:
            for pid, line in g["players"].items():
                want[int(pid)] = want.get(int(pid), 0) + (line.get("rush_yds") or 0)
        top = career["groups"]["combined"]["rushing_yards"]["rows"][0]
        self.assertEqual(top["value"], max(want.values()))
        # a player with games in more than one group has a combined total equal to the sum of her group totals
        checked = 0
        for rel, body in files.items():
            if rel.startswith("players/"):
                doc = json.loads(body)
                if len(doc["career"]) > 2:
                    parts = [v["games"] for k, v in doc["career"].items() if k != "combined"]
                    self.assertEqual(doc["career"]["combined"]["games"], sum(parts))
                    checked += 1
        self.assertGreater(checked, 0)

    def test_season_leaders_ties_stay_inclusive_and_zero_is_never_listed(self):
        files, _ = release()
        doc = json.loads(files["leaders/S001.json"])
        for grp, cats in doc["groups"].items():
            for cat, c in cats.items():
                vals = [r["value"] for r in c["rows"]]
                self.assertEqual(vals, sorted(vals, reverse=True), (grp, cat))
                self.assertTrue(all(v > 0 for v in vals), (grp, cat))


class Publishing(unittest.TestCase):
    def test_release_is_written_whole_and_pointer_switches_last(self):
        files, _ = release()
        with tempfile.TemporaryDirectory() as root:
            rel = S.publish_release(root, files, 12, "league-test")
            with open(os.path.join(root, "latest.json")) as fh:
                ptr = json.load(fh)
            self.assertEqual(ptr["release"], rel)
            with open(os.path.join(root, "releases", rel, "manifest.json")) as fh:
                man = json.load(fh)
            self.assertEqual({m["path"] for m in man["files"]}, set(files))
            for m in man["files"]:
                with open(os.path.join(root, "releases", rel, m["path"]), "rb") as fh:
                    body = fh.read()
                self.assertEqual(S.hashlib.sha256(body).hexdigest(), m["sha256"])
            self.assertFalse([d for d in os.listdir(os.path.join(root, "releases")) if ".tmp-" in d])

    def test_republishing_the_same_state_changes_nothing(self):
        files, _ = release()
        with tempfile.TemporaryDirectory() as root:
            a = S.publish_release(root, files, 12, "league-test")
            before = {p: os.stat(os.path.join(root, "releases", a, p)).st_mtime_ns for p in files}
            b = S.publish_release(root, files, 12, "league-test")
            self.assertEqual(a, b)
            after = {p: os.stat(os.path.join(root, "releases", a, p)).st_mtime_ns for p in files}
            self.assertEqual(before, after)

    def test_old_releases_are_pruned_to_keep_but_the_live_one_survives(self):
        with tempfile.TemporaryDirectory() as root:
            made = []
            for n in range(1, 7):
                files, _ = release(GAMES[:n])
                made.append(S.publish_release(root, files, n, "league-test", keep=3))
            left = sorted(os.listdir(os.path.join(root, "releases")))
            self.assertEqual(len(left), 3)
            self.assertIn(made[-1], left)
            with open(os.path.join(root, "latest.json")) as fh:
                self.assertEqual(json.load(fh)["release"], made[-1])


class Exporter(unittest.TestCase):
    FIX = os.path.join(ROOT, "tests", "fixtures", "replay_tools_v1")

    def digest(self, path):
        h = hashlib.sha256()
        if os.path.isdir(path):
            for base, _, names in sorted(os.walk(path)):
                for n in sorted(names):
                    with open(os.path.join(base, n), "rb") as fh:
                        h.update(n.encode() + fh.read())
        else:
            with open(path, "rb") as fh:
                h.update(fh.read())
        return h.hexdigest()

    def run_export(self, archive, out):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            export_stats.main(["--archive", archive, "--feed", os.path.join(self.FIX, "feed"), "--out", out])
        return json.loads(buf.getvalue())

    def test_exports_read_only_and_is_idempotent(self):
        arch = os.path.join(self.FIX, "archive_excerpt.sqlite")
        before = (self.digest(arch), self.digest(os.path.join(self.FIX, "feed")))
        with tempfile.TemporaryDirectory() as out:
            a = self.run_export(arch, out)
            b = self.run_export(arch, out)
            self.assertEqual(a["release"], b["release"])
            self.assertEqual(os.listdir(os.path.join(out, "releases")), [a["release"]])
        self.assertEqual(before, (self.digest(arch), self.digest(os.path.join(self.FIX, "feed"))))

    def test_games_beyond_the_published_feed_are_not_exported(self):
        with tempfile.TemporaryDirectory() as tmp:
            arch = os.path.join(tmp, "a.sqlite")
            shutil.copy(os.path.join(self.FIX, "archive_excerpt.sqlite"), arch)
            db = sqlite3.connect(arch)
            row = db.execute("SELECT game_id, season, seq, kind, home, away, engine, rule_version, n_traces, sha256, size, payload FROM games").fetchone()
            rec = json.loads(zlib.decompress(row[11]))
            rec["gid"] = row[0] + "x"
            z = zlib.compress(json.dumps(rec).encode())
            db.execute("INSERT INTO games VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (row[0] + "x", row[1], 999999, row[3], row[4], row[5], row[6], row[7], row[8], row[9], len(z), z))
            db.commit()
            db.close()
            out = os.path.join(tmp, "out")
            summary = self.run_export(arch, out)
            self.assertEqual(summary["games"], 1, "a game committed after the published feed must not appear")


if __name__ == "__main__":
    unittest.main()

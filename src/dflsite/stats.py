"""The public statistics format (`dfl-public-stats`, version 1): box scores, drive summaries, player and career statistics, team statistics and
leaderboards, derived from the permanent game archive (docs/ARCHIVE.md). Contract and limits: docs/PUBLIC_STATS_FORMAT.md.

Standard library only; it imports nothing from the engine and never opens a league, so it can be deployed and tested apart from the simulation.

The rule for this module is that **nothing is invented**. Every number it publishes is one of
  recorded  copied from the archived game record (the box-score line of a player, the two team lines), or
  derived   counted from the record's play table by a rule written down in docs/PUBLIC_STATS_FORMAT.md, and only where that rule reconciles
            with the team totals the engine recorded (a rule that fails to reconcile on the test corpus is not used).
Anything the archive does not hold (a player's club in a particular game where the table does not say, rosters at kickoff, who was drafted in which
round, a transaction's reason) is published as absent (`null`, or a section marked unavailable), never estimated.

What is never published: ratings and attributes, play calls and formations, injury detail, the engine's trace data, any game whose archive batch is
later than the events the public feed has already published. `check_public` walks a finished document and refuses keys outside its allowlist.
"""
import hashlib
import json
import os
import re

FORMAT = "dfl-public-stats"
VERSION = 1

SCRIM = ("run", "complete", "incomplete", "sack", "scramble", "interception", "fumble lost", "kneel")     # snap rows: count as team plays
OPEN_ROWS = SCRIM + ("punt", "field goal")                                                                  # rows that belong to a possession
ATTACH_ROWS = ("touchdown", "extra point", "two-point try", "safety")                                       # scoring rows that attach to the scoring team's possession
SCORING_KINDS = ("touchdown", "field goal", "extra point", "two-point try", "safety")

# The recorded per-player counting stats (the archive's box-score line). All are public counts.
RECORDED = ("att", "comp", "pass_yds", "sacked", "sack_yds", "car", "rush_yds", "tgt", "rec", "rec_yds", "tkl", "ast", "sack", "tfl", "pd", "ff", "fr",
            "fg_att", "fg_made", "fg_long", "ko", "ko_tb", "punts", "punt_yds", "punt_in20", "punt_tb", "kr", "kr_yds", "pr", "pr_yds", "pen", "pen_yds")
# Counted from the play table by documented rules (see derive_events).
DERIVED = ("pass_td", "int_thrown", "rush_td", "rec_td", "fum_lost", "xp_att", "xp_made", "int_made", "ret_td", "def_td")
DRIVE_RESULTS = ("touchdown", "field goal", "missed field goal", "safety", "punt", "interception", "fumble lost", "kneel", "turnover on downs",
                 "end of game", "end of half", "end of regulation", "other")
MAX_KEYS = ("fg_long",)                                      # combined by maximum, everything else by sum
STAT_KEYS = RECORDED + DERIVED

TEAM_KEYS = ("points", "td", "plays", "drives", "first_downs", "third_att", "third_conv", "fourth_att", "fourth_conv", "pass_att", "comp", "pass_yds",
             "rush_att", "rush_yds", "sacks", "sack_yds", "ints", "fumbles_lost", "penalties", "pen_yds", "punts", "fg_att", "fg_made", "pat_att", "pat_made",
             "two_att", "two_made", "kickoffs", "safeties", "top")

GROUPS = {"regular": "regular", "playoff": "postseason", "coronation": "postseason", "tour": "tour", "bowl": "bowl"}
GROUP_ORDER = ("regular", "postseason", "tour", "bowl")
CAREER_VIEWS = GROUP_ORDER + ("combined",)     # "combined" is an optional view (all four added together); it is never a stored group, and "regular" is the default
DEFAULT_VIEW = "regular"


def _in_view(view, grp):
    return view == "combined" or view == grp


class StatsError(Exception):
    pass


# ---------------------------------------------------------------------------------------------------------------- small helpers
def canonical(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def slug(gid):
    return re.sub(r"[^A-Za-z0-9]+", "-", gid).strip("-")


def num(v):
    """Counting stats as plain numbers: 9.0 -> 9, 0.5 stays 0.5."""
    if isinstance(v, float) and v == int(v):
        return int(v)
    return round(v, 3) if isinstance(v, float) else v


def group_of(kind):
    return GROUPS.get(kind)


# ---------------------------------------------------------------------------------------------------------------- reading one archived game
def derive_events(rec):
    """Counted from the play table, each by a rule that reconciles with the recorded team totals on the test corpus.

    returns (per_player {pid: {derived key: n}}, scoring [rows], notes [str])

    pass_td / rush_td / rec_td  a `touchdown` row (detail ['offense']) is credited to the play that scored it: the nearest earlier run, scramble or
                                complete row. A complete pass credits the passer (pass_td) and the scorer (rec_td); a run or scramble credits the
                                scorer (rush_td). If the scorer named on the touchdown row is not the carrier or target of that play, the touchdown is
                                counted in the scorer's total but in no class, and a note says so.
    ret_td / def_td             a `touchdown` row with detail ['defense']: ret_td after a kickoff or punt return, def_td after an interception or
                                fumble (nothing else is guessed; any other case is noted).
    int_thrown / int_made       the `qb` and the `int_by` of an `interception` row.
    fum_lost                    a `fumble lost` row is charged to its ball carrier: `car`, else the receiver `tgt`, else the passer `qb`.
    xp_att / xp_made            the `kicker` of an `extra point` row (made when `good`).
    """
    pp = {}
    notes = []

    def add(pid, key, n=1):
        if pid is None:
            return
        pp.setdefault(int(pid), {}).setdefault(key, 0)
        pp[int(pid)][key] += n
    table = rec["table"]
    last_play = None            # the nearest earlier run / scramble / complete row
    last_row = None
    scoring = []
    for t in table:
        k = t["kind"]
        if k in ("run", "scramble", "complete"):
            last_play = t
        if k == "interception":
            add(t.get("qb"), "int_thrown")
            add(t.get("int_by"), "int_made")
        elif k == "fumble lost":
            add(t.get("car", t.get("tgt", t.get("qb"))), "fum_lost")
        elif k == "extra point":
            add(t.get("kicker"), "xp_att")
            if t.get("good"):
                add(t.get("kicker"), "xp_made")
        elif k == "touchdown":
            scorer = t.get("scorer")
            if t.get("detail") == ["defense"]:
                prev = last_row["kind"] if last_row else None
                if prev == "kickoff" or prev == "punt":
                    add(scorer, "ret_td")
                elif prev in ("interception", "fumble lost"):
                    add(scorer, "def_td")
                else:
                    notes.append(f"touchdown row {t['i']}: a defensive touchdown after {prev!r} is not classified")
            else:
                lp = last_play
                if lp is not None and lp["kind"] == "complete" and lp.get("tgt") == scorer:
                    add(lp.get("qb"), "pass_td")
                    add(scorer, "rec_td")
                elif lp is not None and lp["kind"] in ("run", "scramble") and lp.get("car") == scorer:
                    add(scorer, "rush_td")
                else:
                    notes.append(f"touchdown row {t['i']}: the scorer is not the carrier or target of the preceding play; counted as a touchdown only in the total")
        if k in SCORING_KINDS:
            scoring.append(t)
        if k not in ("timeout", "two-minute warning", "injury", "penalty"):
            last_row = t
    return pp, scoring, notes


def place_players(rec):
    """Which side (0 home, 1 away) a player was on, from the play table's roles, and only where the role settles it.

    Offence side: the `qb`, `car` and `tgt` of a snap row, the `punter` of a punt, the `kicker` of a field goal or extra point (its `team`), the `player`
    of a penalty (its `team`). Defence side (the other): the `int_by`, `pd` and `sack` players of a snap row, and the `tkl`/`ast` of a run, completion,
    scramble or sack (not of a turnover row, where the tackler can be either side). A player whose roles disagree, or who has none that settle it
    (a returner, a fumble recoverer), is **not placed**: nothing guesses it. -> (side_of {pid: 0|1}, unplaced [pid])"""
    seen = {}
    conflict = set()

    def put(pid, side):
        if pid is None or side is None:
            return
        pid = int(pid)
        if pid in seen and seen[pid] != side:
            conflict.add(pid)
        seen.setdefault(pid, side)
    for t in rec["table"]:
        k, off = t["kind"], t.get("off")
        if k in SCRIM and off in (0, 1):
            for key in ("qb", "car", "tgt"):
                put(t.get(key), off)
            put(t.get("int_by"), 1 - off)
            put(t.get("pd"), 1 - off)
            for p in t.get("sack", ()) or ():
                put(p, 1 - off)
            if k in ("run", "complete", "scramble", "sack"):
                put(t.get("tkl"), 1 - off)
                put(t.get("ast"), 1 - off)
        elif k == "penalty":
            put(t.get("player"), t.get("team"))
        elif k in ("field goal", "extra point"):
            put(t.get("kicker"), t.get("team"))
        elif k == "punt" and off in (0, 1):
            put(t.get("punter"), off)
    side_of = {p: s for p, s in seen.items() if p not in conflict}
    unplaced = sorted(int(p) for p in rec["players"] if int(p) not in side_of)
    for p in conflict:
        if str(p) in rec["players"] and p not in unplaced:
            unplaced.append(p)
    return side_of, sorted(unplaced)


def player_lines(rec):
    """-> {pid: {key: n}}: the recorded line plus the derived counts, as plain numbers, zero entries left out."""
    out = {}
    for pid, line in rec["players"].items():
        d = {k: num(v) for k, v in line.items() if k in RECORDED and v}
        if d:
            out[int(pid)] = d
    derived, _, _ = derive_events(rec)
    for pid, line in derived.items():
        out.setdefault(pid, {}).update({k: v for k, v in line.items() if v})
    return out


def _gain_class(t):
    k = t["kind"]
    if k in ("run", "scramble", "kneel"):
        return "rush"
    if k == "complete":
        return "pass"
    if k == "sack":
        return "sack"
    if k == "fumble lost":
        if "sack" in t:
            return "sack"
        if "car" in t:
            return "rush"
        if "tgt" in t:
            return "pass"
    return None


def drive_rows(rec):
    """The possessions of a game as lists of play-table rows: a possession opens on a snap, punt or field-goal row of a team that does not hold the
    ball, and a kickoff closes it. Scoring rows attach to the scoring team's open possession; a return touchdown opens none.

    The engine counts a possession from the moment a team receives the ball, so a team that receives it and has no snap before the half or the game
    ends still has a possession. Its rows are only penalties, timeouts or injuries (no snap), and they come after the other team's last possession
    and before the next kickoff or the end of the table; such a tail is one possession with no plays (found by investigating the one test game
    whose drives did not reconcile: the engine had counted ten, the snaps showed nine)."""
    out, cur, last, tail = [], None, None, []

    def scored(d):
        r = d["rows"][-1]
        return r["kind"] in ATTACH_ROWS or (r["kind"] == "field goal" and r.get("detail", [""])[0] == "good")

    def flush():
        nonlocal tail
        if last is not None and not scored(last) and tail and tail[0].get("off") in (0, 1) and tail[0]["off"] != last["off"] and all(r.get("off") == tail[0]["off"] for r in tail):
            out.append({"off": tail[0]["off"], "rows": list(tail)})
        tail = []

    for t in rec["table"]:
        k = t["kind"]
        if k in OPEN_ROWS:
            tail = []
            if cur is None or cur["off"] != t["off"]:
                cur = {"off": t["off"], "rows": []}
                out.append(cur)
            cur["rows"].append(t)
            last = cur
        elif k in ATTACH_ROWS:
            team = t.get("team", t.get("off"))
            if cur is not None and cur["off"] == team and t.get("detail") != ["defense"]:
                cur["rows"].append(t)
        elif k == "kickoff":
            flush()
            cur = None
        else:
            tail.append(t)
    flush()
    return out


def check_integrity(rec):
    """The checks that decide what may be published for this game. Each is True only if the derivation reconciles with the recorded team lines.
    scoring_matches_final   the points on the scoring rows, by team, equal the final score
    yards_match_team        rushing, passing and sack yards counted from the table equal each team's recorded yards
    plays_match_team        snap rows equal each team's recorded `plays`
    drives_match_team       the possessions counted from the table equal each team's recorded `drives`"""
    table, stats = rec["table"], rec["stats"]
    pts = [0, 0]
    for t in table:
        if t.get("pts") and t.get("team") in (0, 1):
            pts[t["team"]] += t["pts"]
    res = {"scoring_matches_final": pts == list(rec["score"])}
    y_ok = p_ok = True
    for s in (0, 1):
        rows = [t for t in table if t.get("off") == s and t["kind"] in SCRIM]
        tot = {"rush": 0, "pass": 0, "sack": 0}
        for t in rows:
            c = _gain_class(t)
            if c:
                tot[c] += t["detail"][0]
        st = stats[s]
        if not (tot["rush"] == st["rush_yds"] and tot["pass"] == st["pass_yds"] and -tot["sack"] == st["sack_yds"]):
            y_ok = False
        if len(rows) != st["plays"]:
            p_ok = False
    res["yards_match_team"] = y_ok
    res["plays_match_team"] = p_ok
    ds = drive_rows(rec)
    res["drives_match_team"] = all(len([d for d in ds if d["off"] == s]) == stats[s]["drives"] for s in (0, 1))
    return res


def _drive_result(rec, drives, j):
    """How possession j ended, by the first rule that applies; "other" when none does (never guessed).
    touchdown, field goal / missed field goal, safety, punt, interception, fumble lost, kneel   the recorded row that ended it
    turnover on downs   the last row is a snap on 4th down that did not earn a first down
    end of game         the last possession of the table
    end of half         the next possession starts in the third period (the last one of the second ended the half)
    end of regulation   the next possession starts in overtime"""
    rows = drives[j]["rows"]
    last = rows[-1]
    kinds = [t["kind"] for t in rows]
    if "touchdown" in kinds:
        return "touchdown"
    if "field goal" in kinds:
        fg = next(t for t in rows if t["kind"] == "field goal")
        return "field goal" if fg["detail"] and fg["detail"][0] == "good" else "missed field goal"
    if "safety" in kinds:
        return "safety"
    if last["kind"] in ("punt", "interception", "fumble lost", "kneel"):
        return last["kind"]
    if last["kind"] in ("run", "complete", "incomplete", "sack", "scramble") and last.get("down") == 4 and not last.get("first"):
        return "turnover on downs"
    nxt = drives[j + 1]["rows"][0]["period"] if j + 1 < len(drives) else None
    if nxt is None:
        return "end of game"
    if nxt != last["period"]:
        if last["period"] == 2 and nxt == 3:
            return "end of half"
        if last["period"] == 4 and nxt == 5:
            return "end of regulation"
    return "other"


def drive_summaries(rec, checks=None):
    """The possession list, or None when its count does not reconcile with the recorded team drive counts (then nothing is published)."""
    checks = checks or check_integrity(rec)
    if not checks["drives_match_team"]:
        return None
    ds = drive_rows(rec)
    out = []
    for j, d in enumerate(ds):
        rows = d["rows"]
        first, last = rows[0], rows[-1]
        snaps = [t for t in rows if t["kind"] in SCRIM]
        out.append({"n": j + 1, "team": "home" if d["off"] == 0 else "away", "start": {"period": first["period"], "clock": first["clock"], "yard_line": first["yl"]},
                    "end": {"period": last["period"], "clock": last["clock"]}, "plays": len(snaps),
                    "yards": sum(t["detail"][0] for t in rows if _gain_class(t)), "points": sum(t.get("pts", 0) for t in rows),
                    "result": _drive_result(rec, ds, j)})
    return out


def scoring_by_period(rec, checks):
    """Points by period and team from the scoring rows, or None when they do not add up to the final score."""
    if not checks["scoring_matches_final"]:
        return None
    n = max(rec["periods"], max((t["period"] for t in rec["table"]), default=rec["periods"]))
    by = [[0] * n, [0] * n]
    for t in rec["table"]:
        if t.get("pts") and t.get("team") in (0, 1):
            by[t["team"]][t["period"] - 1] += t["pts"]
    return by


# ---------------------------------------------------------------------------------------------------------------- the public box-score document
def _team_stats(line):
    return {k: num(line[k]) if k != "top" else int(round(line[k])) for k in TEAM_KEYS if k in line}


def _name(ident, pid):
    p = ident.get(pid)
    return {"id": pid, "name": p["name"] if p else None, "pos": p["pos"] if p and p.get("pos") else None}


def box_score(rec, teams, ident, feed_id):
    """One game's public document. `teams` maps the archive's team names to {abbr, name, colors}; `ident` maps player ids to {name, pos}."""
    checks = check_integrity(rec)
    side_of, unplaced = place_players(rec)
    lines = player_lines(rec)
    derived, scoring, notes = derive_events(rec)
    sides = ("home", "away")
    tm = {}
    for i, s in enumerate(sides):
        c = teams.get(rec[s], {})
        tm[s] = {"abbr": c.get("abbr"), "city": rec[s], "name": c.get("name")}

    def entry(pid):
        d = _name(ident, pid)
        d["stats"] = {k: lines[pid][k] for k in STAT_KEYS if k in lines[pid]}
        return d
    players = {"home": [], "away": [], "unattributed": []}
    for pid in sorted(lines):
        s = side_of.get(pid)
        players["home" if s == 0 else "away" if s == 1 else "unattributed"].append(entry(pid))
    plays = []
    for t in scoring:
        who = t.get("scorer", t.get("kicker"))
        row = {"period": t["period"], "clock": t["clock"], "team": sides[t["team"]] if t.get("team") in (0, 1) else None, "kind": t["kind"],
               "points": t.get("pts", 0), "player": _name(ident, int(who)) if who is not None else None}
        if t["kind"] == "field goal":
            row["yards"] = t["detail"][1] if len(t["detail"]) > 1 else None
            row["good"] = t["detail"][0] == "good" if t["detail"] else None
        if t["kind"] in ("extra point", "two-point try"):
            row["good"] = bool(t.get("good"))
        plays.append(row)
    sbp = scoring_by_period(rec, checks)
    doc = {"format": FORMAT, "format_version": VERSION, "kind": "box", "gid": rec["gid"], "id": feed_id, "season": rec["season"], "game_kind": rec["kind"],
           "stat_group": group_of(rec["kind"]), "date": rec.get("date"), "kickoff": rec.get("kickoff"), "neutral": bool(rec.get("neutral")),
           "teams": tm, "final": {"home": rec["score"][0], "away": rec["score"][1]}, "periods": rec["periods"], "tie": bool(rec["tie"]),
           "winner": next((s for s in sides if rec.get("winner") == rec[s]), None),
           "scoring_by_period": None if sbp is None else {"home": sbp[0], "away": sbp[1]},
           "scoring_plays": plays,
           "team_stats": {"home": _team_stats(rec["stats"][0]), "away": _team_stats(rec["stats"][1])},
           "penalties": {"home": rec["pen_types"][0], "away": rec["pen_types"][1]} if rec.get("pen_types") else None,
           "players": players,
           "drives": drive_summaries(rec, checks),
           "integrity": checks,
           "notes": sorted(set(notes))}
    if doc["drives"] is None:
        doc["notes"].append("drive summaries withheld: the possessions counted from the play table do not equal the recorded drive counts")
    if sbp is None:
        doc["notes"].append("scoring by period withheld: the scoring rows do not add up to the final score")
    if players["unattributed"]:
        doc["notes"].append("players listed as unattributed have a recorded line but nothing in the play table settles which team they played for")
    return doc


# ---------------------------------------------------------------------------------------------------------------- aggregation
class Accum:
    """Season and career totals built game by game. A player's totals are kept apart by stat group (regular, postseason, tour, bowl); the groups are
    never added together (docs/PUBLIC_STATS_FORMAT.md, "Which games count")."""

    def __init__(self):
        self.players = {}            # pid -> {season -> {group -> {"g": games, "stats": {...}, "clubs": {abbr: games}}}}
        self.teams = {}              # abbr -> {season -> {group -> {"g": games, "for": {...}, "against": {...}, "w","l","t"}}}
        self.games = []              # one entry per game: the index row

    def add_game(self, rec, box, abbrs):
        grp = group_of(rec["kind"])
        if grp is None:
            return
        season = rec["season"]
        lines = player_lines(rec)
        side_of, _ = place_players(rec)
        for pid, line in lines.items():
            slot = self.players.setdefault(pid, {}).setdefault(season, {}).setdefault(grp, {"g": 0, "stats": {}, "clubs": {}})
            slot["g"] += 1
            for k, v in line.items():
                if k in MAX_KEYS:
                    slot["stats"][k] = max(slot["stats"].get(k, 0), v)
                else:
                    slot["stats"][k] = num(slot["stats"].get(k, 0) + v)
            s = side_of.get(pid)
            if s is not None and abbrs[s]:
                slot["clubs"][abbrs[s]] = slot["clubs"].get(abbrs[s], 0) + 1
        for s in (0, 1):
            ab = abbrs[s]
            if not ab:
                continue
            slot = self.teams.setdefault(ab, {}).setdefault(season, {}).setdefault(grp, {"g": 0, "w": 0, "l": 0, "t": 0, "for": {}, "against": {}})
            slot["g"] += 1
            mine, theirs = rec["stats"][s], rec["stats"][1 - s]
            for k in TEAM_KEYS:
                if k in mine:
                    slot["for"][k] = num(slot["for"].get(k, 0) + (int(round(mine[k])) if k == "top" else mine[k]))
                    slot["against"][k] = num(slot["against"].get(k, 0) + (int(round(theirs[k])) if k == "top" else theirs[k]))
            a, b = rec["score"][s], rec["score"][1 - s]
            slot["w" if a > b else "l" if a < b else "t"] += 1


LEADER_CATEGORIES = (
    ("passing_yards", "Passing yards", "pass_yds"), ("passing_touchdowns", "Passing touchdowns", "pass_td"), ("completions", "Completions", "comp"),
    ("interceptions_thrown", "Interceptions thrown", "int_thrown"),
    ("rushing_yards", "Rushing yards", "rush_yds"), ("rushing_touchdowns", "Rushing touchdowns", "rush_td"), ("carries", "Carries", "car"),
    ("receiving_yards", "Receiving yards", "rec_yds"), ("receptions", "Receptions", "rec"), ("receiving_touchdowns", "Receiving touchdowns", "rec_td"),
    ("tackles", "Tackles", "tkl"), ("sacks", "Sacks", "sack"), ("interceptions", "Interceptions", "int_made"), ("passes_defended", "Passes defended", "pd"),
    ("forced_fumbles", "Forced fumbles", "ff"), ("field_goals_made", "Field goals made", "fg_made"), ("punts", "Punts", "punts"),
    ("kick_return_yards", "Kick return yards", "kr_yds"), ("punt_return_yards", "Punt return yards", "pr_yds"),
)
LEADERS_SIZE = 10


def leaders(accum, season, group, ident):
    """Top players per category for one season and stat group. Ties keep every tied player at the cut (so the list can be longer than the size), ordered
    by value then by name; nobody with a value of zero is listed."""
    out = {}
    for cat, label, key in LEADER_CATEGORIES:
        rows = []
        for pid, seasons in accum.players.items():
            slot = seasons.get(season, {}).get(group)
            if slot and slot["stats"].get(key, 0) > 0:
                rows.append((slot["stats"][key], pid, slot))
        rows.sort(key=lambda r: (-r[0], (ident.get(r[1]) or {}).get("name") or "~", r[1]))
        if len(rows) > LEADERS_SIZE:
            cut = rows[LEADERS_SIZE - 1][0]
            rows = [r for r in rows if r[0] >= cut]
        out[cat] = {"label": label, "stat": key, "rows": [dict(_name(ident, pid), value=v, games=slot["g"], clubs=sorted(slot["clubs"])) for v, pid, slot in rows]}
    return out


def player_document(pid, accum, ident, league_id=None):
    seasons = accum.players[pid]
    doc = {"format": FORMAT, "format_version": VERSION, "kind": "player", **_name(ident, pid), "seasons": {}, "career": {}}
    for season in sorted(seasons):
        doc["seasons"][str(season)] = {g: {"games": s["g"], "clubs": s["clubs"], "stats": {k: s["stats"][k] for k in STAT_KEYS if k in s["stats"]}}
                                       for g, s in sorted(seasons[season].items(), key=lambda kv: GROUP_ORDER.index(kv[0]))}
    for view in CAREER_VIEWS:
        tot, games = {}, 0
        for season in seasons:
            for grp, s in seasons[season].items():
                if not _in_view(view, grp):
                    continue
                games += s["g"]
                for k, v in s["stats"].items():
                    tot[k] = max(tot.get(k, 0), v) if k in MAX_KEYS else num(tot.get(k, 0) + v)
        if games:
            doc["career"][view] = {"games": games, "seasons": sum(1 for s in seasons.values() if any(_in_view(view, g) for g in s)),
                                   "stats": {k: tot[k] for k in STAT_KEYS if k in tot}}
    doc["default_career_view"] = DEFAULT_VIEW
    return doc


def team_document(abbr, accum, teams_by_abbr):
    t = teams_by_abbr.get(abbr, {})
    doc = {"format": FORMAT, "format_version": VERSION, "kind": "team", "abbr": abbr, "name": t.get("name"), "seasons": {}}
    for season in sorted(accum.teams.get(abbr, {})):
        doc["seasons"][str(season)] = {g: s for g, s in sorted(accum.teams[abbr][season].items(), key=lambda kv: GROUP_ORDER.index(kv[0]))}
    return doc


# ---------------------------------------------------------------------------------------------------------------- the public-key net
BOX_KEYS = {"format", "format_version", "kind", "gid", "id", "season", "game_kind", "stat_group", "date", "kickoff", "neutral", "teams", "final", "periods",
            "tie", "winner", "scoring_by_period", "scoring_plays", "team_stats", "penalties", "players", "drives", "integrity", "notes"}
FORBIDDEN_WORDS = re.compile(r"\b(rating|ovr|overall|attribute|potential|growth|trait|memory|valuation|seed|ballot|call|formation|coverage|trace)\b", re.I)


def check_public(doc):
    """Refuse a document that carries a key outside the allowlist or a hidden-data word. Raises StatsError."""
    if doc.get("kind") == "box":
        bad = set(doc) - BOX_KEYS
        if bad:
            raise StatsError(f"box score carries keys outside the public schema: {sorted(bad)}")
        for side in ("home", "away", "unattributed"):
            for p in doc["players"][side]:
                bad = set(p) - {"id", "name", "pos", "stats"}
                bad |= set(p["stats"]) - set(STAT_KEYS)
                if bad:
                    raise StatsError(f"player entry carries keys outside the public schema: {sorted(bad)}")
        for side in ("home", "away"):
            bad = set(doc["team_stats"][side]) - set(TEAM_KEYS)
            if bad:
                raise StatsError(f"team line carries keys outside the public schema: {sorted(bad)}")

    def walk(o, path):
        if isinstance(o, dict):
            for k, v in o.items():
                # the keys of `penalties` are the names of penalties ("illegal formation"), which are public play-by-play facts, not structure
                if path not in ("/penalties/home", "/penalties/away") and FORBIDDEN_WORDS.search(str(k)):
                    raise StatsError(f"key {path}/{k} names hidden data")
                walk(v, f"{path}/{k}")
        elif isinstance(o, list):
            for i, v in enumerate(o):
                walk(v, f"{path}[{i}]")
    walk(doc, "")


# ---------------------------------------------------------------------------------------------------------------- building and publishing a release
def build_release(games, teams, ident, league_id, events):
    """`games`: iterable of (archive game record, feed id), in archive order, already limited to the published events.
    -> (files {relative path: bytes}, summary dict). Pure: no I/O."""
    accum = Accum()
    files = {}
    index_rows = []
    unreconciled = {"drives": 0, "scoring": 0}
    for rec, fid in games:
        box = box_score(rec, teams, ident, fid)
        check_public(box)
        abbrs = (box["teams"]["home"]["abbr"], box["teams"]["away"]["abbr"])
        accum.add_game(rec, box, abbrs)
        body = canonical(box)
        h = hashlib.sha256(body).hexdigest()
        rel = f"games/{slug(rec['gid'])}.{h[:10]}.json"
        files[rel] = body
        if box["drives"] is None:
            unreconciled["drives"] += 1
        if box["scoring_by_period"] is None:
            unreconciled["scoring"] += 1
        index_rows.append({"gid": rec["gid"], "id": fid, "season": rec["season"], "game_kind": rec["kind"], "stat_group": box["stat_group"], "file": rel,
                           "sha256": h, "bytes": len(body), "home": abbrs[0], "away": abbrs[1], "home_score": box["final"]["home"],
                           "away_score": box["final"]["away"], "drives": box["drives"] is not None})
    by_abbr = {t["abbr"]: t for t in teams.values() if t.get("abbr")}
    seen_ids = set(accum.players)
    ident_out = {str(pid): {"name": ident[pid]["name"], "pos": ident[pid].get("pos")} for pid in sorted(seen_ids) if pid in ident}
    files["identity.json"] = canonical({"format": FORMAT, "format_version": VERSION, "kind": "identity", "players": ident_out})
    for pid in sorted(seen_ids):
        files[f"players/{pid}.json"] = canonical(player_document(pid, accum, ident))
    for ab in sorted(accum.teams):
        files[f"teams/{ab}.json"] = canonical(team_document(ab, accum, by_abbr))
    season_list = sorted({s for v in accum.players.values() for s in v})
    for season in season_list:
        doc = {"format": FORMAT, "format_version": VERSION, "kind": "leaders", "season": season, "groups": {}}
        for grp in GROUP_ORDER:
            if any(grp in v.get(season, {}) for v in accum.players.values()):
                doc["groups"][grp] = leaders(accum, season, grp, ident)
        files[f"leaders/S{season:03d}.json"] = canonical(doc)
    career = {"format": FORMAT, "format_version": VERSION, "kind": "career_leaders", "default_view": DEFAULT_VIEW, "groups": {}}
    for grp in CAREER_VIEWS:
        rows = {}
        for cat, label, key in LEADER_CATEGORIES:
            vals = []
            for pid, seasons in accum.players.items():
                tot = sum(g["stats"].get(key, 0) for s in seasons.values() for gname, g in s.items() if _in_view(grp, gname))
                if tot > 0:
                    vals.append((tot, pid))
            vals.sort(key=lambda r: (-r[0], (ident.get(r[1]) or {}).get("name") or "~", r[1]))
            if len(vals) > LEADERS_SIZE:
                cut = vals[LEADERS_SIZE - 1][0]
                vals = [r for r in vals if r[0] >= cut]
            if vals:
                rows[cat] = {"label": label, "stat": key, "rows": [dict(_name(ident, pid), value=num(v)) for v, pid in vals]}
        if rows:
            career["groups"][grp] = rows
    files["leaders/career.json"] = canonical(career)
    index = {"format": FORMAT, "format_version": VERSION, "kind": "index", "league_id": league_id, "feed_events": events, "games": index_rows,
             "players": len(seen_ids), "seasons": season_list, "stat_groups": list(GROUP_ORDER)}
    files["index.json"] = canonical(index)
    summary = {"games": len(index_rows), "players": len(seen_ids), "teams": len(accum.teams), "seasons": season_list, "drives_withheld": unreconciled["drives"],
               "scoring_by_period_withheld": unreconciled["scoring"], "files": len(files)}
    return files, summary


def release_name(events, files):
    h = hashlib.sha256()
    for rel in sorted(files):
        h.update(rel.encode() + b"\0" + hashlib.sha256(files[rel]).digest())
    return f"e{events:05d}-{h.hexdigest()[:10]}"


def publish_release(root, files, events, league_id, keep=4):
    """Write `root/releases/<release>/...` completely, then replace `root/latest.json` in one rename. The release is named by its content, so a
    repeated export of the same league state is a no-op and a published release is never changed. Older releases beyond `keep` are removed."""
    rel = release_name(events, files)
    rdir = os.path.join(root, "releases", rel)
    if not os.path.isdir(rdir):
        tmp = rdir + f".tmp-{os.getpid()}"
        for path, body in files.items():
            full = os.path.join(tmp, path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "wb") as f:
                f.write(body)
                f.flush()
                os.fsync(f.fileno())
        manifest = {"format": FORMAT, "format_version": VERSION, "kind": "manifest", "release": rel, "league_id": league_id, "feed_events": events,
                    "files": [{"path": p, "sha256": hashlib.sha256(files[p]).hexdigest(), "bytes": len(files[p])} for p in sorted(files)]}
        with open(os.path.join(tmp, "manifest.json"), "wb") as f:
            f.write(canonical(manifest))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, rdir)
    ptr = os.path.join(root, "latest.json")
    tmp = ptr + f".tmp-{os.getpid()}"
    with open(tmp, "wb") as f:
        f.write(canonical({"format": FORMAT, "format_version": VERSION, "kind": "pointer", "release": rel, "feed_events": events}))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, ptr)
    rels = sorted((d for d in os.listdir(os.path.join(root, "releases")) if re.match(r"e\d+-[0-9a-f]{10}$", d)), reverse=True)
    for old in rels[keep:]:
        if old != rel:
            _rmtree(os.path.join(root, "releases", old))
    return rel


def _rmtree(path):
    for base, dirs, names in os.walk(path, topdown=False):
        for n in names:
            os.unlink(os.path.join(base, n))
        for d in dirs:
            os.rmdir(os.path.join(base, d))
    os.rmdir(path)

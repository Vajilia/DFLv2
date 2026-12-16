"""The public journal: an ordered, append-only record of what became public and at which publication step (docs/LONG_TERM_ARCHITECTURE.md).

Why it exists. The public feed is built from the live league, so once a league is many seasons ahead, what was public at an earlier moment cannot be rebuilt from
the final state, and retired players disappear from the ledger together with their names. The journal keeps, in order, only public facts, each stamped with the
publication step at which it may be shown. Nothing hidden is ever written to it (`check_row` refuses unknown keys and hidden-data words).

A STEP is `S<season>-W<week>-<slot>` and sorts as written. Slots, in broadcast order: 0pre (the weekly league activities and transactions before Saturday), 1satA
(Saturday afternoon Ambassador), 2satN, 3sunM, 4sunA, 5sunE, 6mon, 7post (after the week's last game). The hard gates sit before 1satA of the next week, before 3sunM
and before 6mon, so a segment ends at the last slot before a hard gate.

HORIZON. `slice_file(src, dest, horizon)` writes a NEW file holding only rows whose step is at or before the horizon, nothing else. Consumers that must not see the
future (the narrative generator) are given the slice, never the full journal.

This module is stdlib only. Stage 1 adapter: `from_ledger_events` turns a league's existing event log into rows so the feeds and the narrative can be built and tested
before the runner writes the journal itself (a recording change that waits for baseline validation).
"""
import json
import os
import re
import sqlite3

FORMAT = "dfl-public-journal"
VERSION = 1
SLOTS = ("0pre", "1satA", "2satN", "3sunM", "4sunA", "5sunE", "6mon", "7post")
STEP_RE = re.compile(r"^S(\d{3})-W(\d{2})-([0-7][a-zA-Z]+)$")

# Transaction kinds that are public facts (rosters already show where a player is, her cap hit and her injury status). Excluded on purpose: dead-cap amounts, splits,
# restructures and option decisions, whose public status is not settled.
PUBLIC_TRANSACTIONS = ("sign", "release", "claim", "trade", "ir", "ir_return", "promote", "cut_down", "retire_contract")
HIDDEN_WORDS = re.compile(r"overall|rating|potential|trait|growth|seed|scout|valuation|ballot|memory|morale|dead|split", re.I)
ROW_KEYS = {"n", "step", "kind", "season", "data"}
DATA_KEYS = {
    "transaction": {"year", "week", "type", "club", "from_club", "to_club", "slot", "cap_hit", "players", "gives", "event"},
    "identity": {"id", "name", "pos"},
    "game": {"gid", "game_kind", "stat_group", "home", "away", "final", "periods", "box", "round"},
    "award": {"year", "award", "club", "side", "scope", "pos", "recipients", "hall_kind"},
}
RING_STEP_WEEK, YEAR_CLOSE_WEEK = 97, 98      # the Ambassador Bowl's close and the league year's close, as steps after the last game week


class JournalError(Exception):
    pass


def step_id(season, week, slot):
    if slot not in SLOTS:
        raise JournalError(f"unknown slot {slot!r}")
    return f"S{season:03d}-W{week:02d}-{slot}"


def check_step(step):
    if not STEP_RE.match(step) or step.split("-")[2] not in SLOTS:
        raise JournalError(f"bad step id {step!r}")
    return step


def check_row(row):
    extra = set(row) - ROW_KEYS
    if extra:
        raise JournalError(f"journal row has keys outside the allowlist: {sorted(extra)}")
    check_step(row["step"])
    allowed = DATA_KEYS.get(row["kind"])
    if allowed is None:
        raise JournalError(f"unknown journal kind {row['kind']!r}")
    bad = set(row["data"]) - allowed
    if bad:
        raise JournalError(f"journal {row['kind']} row has keys outside the allowlist: {sorted(bad)}")
    for k in row["data"]:
        if HIDDEN_WORDS.search(k):
            raise JournalError(f"journal key {k!r} names hidden data")
    return row


class Journal:
    """Rows in order. Appending a row whose step is earlier than the last one is refused: history is appended, never inserted."""

    def __init__(self, rows=None):
        self.rows = []
        for r in rows or ():
            self.append(r["step"], r["kind"], r["season"], r["data"])

    def append(self, step, kind, season, data):
        row = {"n": len(self.rows) + 1, "step": step, "kind": kind, "season": season, "data": data}
        check_row(row)
        if self.rows and step < self.rows[-1]["step"]:
            raise JournalError(f"step {step} is earlier than the journal's last step {self.rows[-1]['step']}")
        self.rows.append(row)
        return row

    def upto(self, horizon):
        check_step(horizon)
        return [r for r in self.rows if r["step"] <= horizon]

    def identities(self, horizon):
        """id -> {name, pos}, from identity rows at or before the horizon (the first row for an id wins)."""
        out = {}
        for r in self.upto(horizon):
            if r["kind"] == "identity":
                out.setdefault(r["data"]["id"], {"name": r["data"]["name"], "pos": r["data"]["pos"]})
        return out

    def digest(self):
        import hashlib
        return hashlib.sha256(json.dumps(self.rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


SCHEMA = "CREATE TABLE journal (n INTEGER PRIMARY KEY, step TEXT NOT NULL, kind TEXT NOT NULL, season INTEGER NOT NULL, body TEXT NOT NULL)"


def save(journal, path):
    """Write a journal to a new SQLite file (never overwrites)."""
    if os.path.exists(path):
        raise JournalError(f"{path} already exists")
    db = sqlite3.connect(path)
    try:
        db.execute(SCHEMA)
        db.executemany("INSERT INTO journal VALUES (?,?,?,?,?)", [(r["n"], r["step"], r["kind"], r["season"], json.dumps(r["data"], sort_keys=True, separators=(",", ":"))) for r in journal.rows])
        db.commit()
    finally:
        db.close()


def load(path):
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        rows = [{"n": n, "step": s, "kind": k, "season": se, "data": json.loads(b)} for n, s, k, se, b in db.execute("SELECT n, step, kind, season, body FROM journal ORDER BY n")]
    finally:
        db.close()
    return Journal(rows)


def slice_file(src, dest, horizon):
    """A new journal file with only the rows at or before `horizon`. The result physically contains nothing later."""
    check_step(horizon)
    if os.path.exists(dest):
        raise JournalError(f"{dest} already exists")
    j = load(src)
    keep = Journal()
    keep.rows = j.upto(horizon)             # same order numbers as the source: a slice is a prefix
    save(keep, dest)
    return len(keep.rows)


def from_ledger_events(events, abbr, identity, base_year=2000):
    """Stage-1 adapter: a league's event log -> journal rows. `abbr` maps club ids to public abbreviations; `identity(pid)` returns (name, pos) or None, in which
    case the name is withheld (null), never guessed. Identity rows are written when a player first appears. Only public transaction kinds are carried, and only
    their public fields."""
    j, seen = Journal(), set()

    def ident_rows(pids, step, season):
        for pid in pids:
            if pid in seen:
                continue
            seen.add(pid)
            got = identity(pid)
            j.append(step, "identity", season, {"id": pid, "name": got[0] if got else None, "pos": got[1] if got else None})

    for e in events:
        k = e["kind"]
        if k not in PUBLIC_TRANSACTIONS:
            continue
        season = e["year"] - base_year + 1
        step = step_id(season, e["week"], "0pre")
        if k == "trade":
            pids = list(e.get("a_gives", [])) + list(e.get("b_gives", []))
            ident_rows(pids, step, season)
            data = {"year": e["year"], "week": e["week"], "type": k, "club": abbr[e["a"]], "to_club": abbr[e["b"]], "gives": {"club": sorted(e.get("a_gives", [])), "to_club": sorted(e.get("b_gives", []))},
                    "event": e["id"]}
        else:
            pid = e.get("pid")
            players = [pid] if pid is not None else []
            ident_rows(players, step, season)
            data = {"year": e["year"], "week": e["week"], "type": k, "club": abbr[e["club"]], "event": e["id"]}
            if players:
                data["players"] = players
            if k == "claim":
                data["from_club"] = abbr[e["from_club"]]
            if k == "sign":
                data["slot"] = e.get("slot")
                data["cap_hit"] = e.get("cap_hit")
        j.append(step, "transaction", season, data)
    return j


AWARD_NAMES = {"rings": "tour_ring", "tiara": "tiara"}


def from_honors_docs(docs):
    """Honors show documents (src/dflsite/honors.py, already public) -> award rows. Rings are public at the Ambassador Bowl's close, Tiaras and hall entries at the year's
    close. A document whose status is not `recorded` produces no row (nothing is made up)."""
    j = Journal()
    for d in sorted(docs, key=lambda d: (d["season"], d["kind"] != "rings")):
        if d.get("status") != "recorded":
            continue
        season, kind = d["season"], d["kind"]
        if kind in AWARD_NAMES:
            step = step_id(season, RING_STEP_WEEK if kind == "rings" else YEAR_CLOSE_WEEK, "7post")
            data = {"year": d["year"], "award": AWARD_NAMES[kind], "recipients": d["recipients"]}
            if d.get("club"):
                data["club"] = d["club"]
            if d.get("side"):
                data["side"] = d["side"]
            j.append(step, "award", season, data)
        elif kind == "halls":
            for e in d.get("entered_this_year", []):
                j.append(step_id(season, YEAR_CLOSE_WEEK, "7post"), "award", season,
                         {"year": d["year"], "award": "hall_entry", "scope": e["scope"], "pos": e["pos"], "hall_kind": e["kind"], "recipients": [{"id": e["id"], "name": e["name"]}]})
        elif kind == "fan_entrant" and d.get("entrant"):
            j.append(step_id(season, YEAR_CLOSE_WEEK, "7post"), "award", season, {"year": d["year"], "award": "fan_entrant", "recipients": [d["entrant"]]})
    return j


def merge(*journals):
    """One journal from several, ordered by step (stable: earlier arguments first within a step), renumbered."""
    rows = [r for j in journals for r in j.rows]
    order = {id(r): i for i, r in enumerate(rows)}
    rows.sort(key=lambda r: (r["step"], order[id(r)]))
    out = Journal()
    for r in rows:
        out.append(r["step"], r["kind"], r["season"], r["data"])
    return out


def identities_from_file(path):
    """player id -> (season of the first identity row, name, pos) from a narrative journal file (sqlite, read-only). Only rows that carry a public name; a withheld name stays absent."""
    import sqlite3
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        out = {}
        for season, body in db.execute("SELECT season, body FROM journal WHERE kind = 'identity' ORDER BY n"):
            d = json.loads(body)
            if d.get("name") and int(d["id"]) not in out:                     # the first row for an id wins, as in Journal.identities
                out[int(d["id"])] = (int(season), d["name"], d.get("pos"))
        return out
    finally:
        db.close()


def merge_public_identities(ident, journal_ids, last_season):
    """The roster identities, plus the public identity record for anyone the rosters no longer carry, if it was first made public no later than `last_season`. The roster wins."""
    out = dict(ident)
    for pid, (season, name, pos) in journal_ids.items():
        if pid not in out and season <= last_season:
            out[pid] = {"name": name, "pos": pos}
    return out

"""Which part of the journal is CLOSED after an event: no event still to come can add to it or change it (pure; no I/O).

The journal is ordered by STEP (chronology), but the league commits EVENTS in broadcast order, and the two differ: the first Tour round is broadcast after week 1 yet is dated before
week 1's Sunday games (docs/INTEGRATION_REHEARSAL_DESIGN_2026-12-18.md). After an event, rows can still appear in front of rows that are already there. B is the earliest step any
OUTSTANDING event could still add to; only steps strictly BELOW B are closed, and only a closed slice may be published, numbered (`n`) or turned into stories.

How B is found, from what is public and never from results:
  * an outstanding event whose calendar week is known (the season's calendar: regular weeks, break weeks, Tour rounds, the postseason rounds, the offseason as week 0, the year close) can add at
    that week's first step, `W-0pre`, at the earliest;
  * an event with no calendar week of its own (for example the trade deadline) acts on the league's clock, which never runs backwards and which the events before it in the plan have already
    moved: it can add at the latest known week among the events BEFORE it in the plan (they commit first), never earlier;
  * when every event of the season is committed the season is closed through its end, empty steps included (B is the next season's first step).
B never moves backwards (`advance` refuses a regression: the previous closure was published). The bound is coarse on purpose (a whole week stays open while any event of that week is outstanding):
it can only delay publication, never publish early.
"""
from dflsite import journal as J

OFFSEASON = ("offseason_open", "hiring_open", "hiring_close", "trading_open", "free_agency_open", "draft_round_1", "draft_rounds_2_3", "draft_rounds_4_7", "camp_open", "final_cuts",
             "waivers_clear")
POST_KEYS = {"wild_card": "wild_card", "divisional": "divisional", "conference_championships": "conference", "ambassador_bowl": "bowl", "coronation": "coronation"}


def event_week(key, maps):
    """The calendar week an event's rows begin at, or None when the event has no week of its own. maps = journal_games.week_maps(...)."""
    num, tour, post = maps
    if key in OFFSEASON:
        return 0
    head, _, tail = key.partition("_")
    if key == "year_close":
        return J.YEAR_CLOSE_WEEK
    if key in POST_KEYS:
        return post.get(POST_KEYS[key])
    try:
        if head == "week":
            return num[int(tail)]
        if head == "break":
            return int(tail)                                        # a break week is named by its calendar week
        if key.startswith("tour_round_"):
            return tour[int(key[len("tour_round_"):])]
    except (ValueError, KeyError):
        return None
    return None


def closed_below(season, events, committed, maps):
    """events: the season's event keys in broadcast order; committed: how many are committed. -> B, the step strictly below which the journal is closed."""
    if committed >= len(events):
        return J.step_id(season + 1, 0, "0pre")                     # the whole season is closed, empty steps included
    clock, weeks = 0, []
    for key in events:
        w = event_week(key, maps)
        w = clock if w is None else w
        clock = max(clock, w)
        weeks.append(w)
    return J.step_id(season, min(weeks[committed:]), "0pre")


def advance(previous, proposed):
    """The closure may only grow. -> proposed, or raises when it would shrink."""
    if previous is not None and proposed < previous:
        raise J.JournalError(f"the closed horizon would move back from {previous} to {proposed}: what was published as final is not final")
    return proposed


def closed_slice_digest(rows, below):
    """sha256 of the rows with step < `below`, in journal order, serialized as the journal digest is. rows: dicts with n, step, kind, season, data (ordered by n)."""
    import hashlib
    import json
    h = hashlib.sha256()
    h.update(b"[")
    n = 0
    for r in rows:
        if r["step"] >= below:
            break
        if n:
            h.update(b",")
        h.update(json.dumps(r, sort_keys=True, separators=(",", ":")).encode())
        n += 1
    h.update(b"]")
    return n, h.hexdigest()

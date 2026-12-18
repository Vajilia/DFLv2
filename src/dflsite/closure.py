"""Which part of the journal is CLOSED after an event: no event still to come can add to it or change it (pure; no I/O).

The journal is ordered by STEP (chronology), but the league commits EVENTS in broadcast order, and the two differ: the first Tour round is broadcast after week 1 yet is dated before
week 1's Sunday games (docs/INTEGRATION_REHEARSAL_DESIGN_2026-12-18.md). After an event, rows can still appear in front of rows that are already there. B is the earliest step any
OUTSTANDING event could still add to; only steps strictly BELOW B are closed, and only a closed slice may be published, numbered (`n`) or turned into stories.

How B is found, from what is public and never from results:
  * an outstanding event whose calendar week is known (the season's calendar: regular weeks, break weeks, Tour rounds, the postseason rounds, the offseason as week 0, the year close) can add at
    that week's first step, `W-0pre`, at the earliest;
  * an event with no calendar week of its own that is listed in CLOCK_EVENTS (the trade deadline) acts on the league's clock, which never runs backwards and which the events before it in the
    plan have already moved: it can add at the latest week among the events BEFORE it in the plan (they commit first), never earlier. Any other unplaceable event is an ERROR (ClosureError);
  * when every event of the season is committed the season is closed through its end, empty steps included (B is the next season's first step).
B never moves backwards (`advance` refuses a regression: the previous closure was published). The bound is coarse on purpose (a whole week stays open while any event of that week is outstanding):
it can only delay publication, never publish early.
"""
from dflsite import journal as J

OFFSEASON = ("offseason_open", "hiring_open", "hiring_close", "trading_open", "free_agency_open", "draft_round_1", "draft_rounds_2_3", "draft_rounds_4_7", "camp_open", "final_cuts",
             "waivers_clear")
POST_KEYS = {"wild_card": "wild_card", "divisional": "divisional", "conference_championships": "conference", "ambassador_bowl": "bowl", "coronation": "coronation"}


# Events that have no calendar week of their own and act on the league's clock (never runs backwards): the ONLY events allowed to borrow the position of the events before them.
# Every other event must be mapped by the calendar; a name or a calendar entry that is missing is an error, never a guess.
CLOCK_EVENTS = ("trade_close",)


class ClosureError(J.JournalError):
    pass


def event_week(key, maps, breaks=None):
    """The calendar week an event's rows begin at; None only for an event in CLOCK_EVENTS. Raises ClosureError for an unknown event name or a missing calendar entry.
    maps = journal_games.week_maps(...); breaks = the calendar's break weeks (when given, a `break_N` event must name one of them)."""
    num, tour, post = maps
    if key in OFFSEASON:
        return 0
    if key in CLOCK_EVENTS:
        return None
    if key == "year_close":
        return J.YEAR_CLOSE_WEEK
    if key in POST_KEYS:
        if POST_KEYS[key] not in post:
            raise ClosureError(f"event {key!r}: the calendar has no week for the postseason round {POST_KEYS[key]!r}")
        return post[POST_KEYS[key]]
    head, _, tail = key.partition("_")
    try:
        if head == "week":
            return num[int(tail)]
        if head == "break":
            w = int(tail)
            if breaks is not None and w not in breaks:
                raise ClosureError(f"event {key!r}: calendar week {w} is not a break week")
            return w                                                # a break week is named by its calendar week
        if key.startswith("tour_round_"):
            return tour[int(key[len("tour_round_"):])]
    except (ValueError, KeyError):
        raise ClosureError(f"event {key!r}: the calendar has no entry for it")
    raise ClosureError(f"event {key!r} is not a known event: add it to the calendar mapping (or, if it acts on the league's clock alone, to CLOCK_EVENTS) before the journal may be published")


def closed_below(season, events, committed, maps, breaks=None):
    """events: the season's event keys in broadcast order; committed: how many are committed. -> B, the step strictly below which the journal is closed.
    Raises ClosureError when an event cannot be placed on the calendar or `committed` is not within 0..len(events)."""
    if not isinstance(committed, int) or committed < 0 or committed > len(events):
        raise ClosureError(f"{committed!r} events committed of {len(events)}: out of range")
    weeks, clock = [], 0
    for key in events:                                                # every event is validated, committed or not: a bad mapping is found before it can matter
        w = event_week(key, maps, breaks)
        w = clock if w is None else w
        clock = max(clock, w)
        weeks.append(w)
    if committed == len(events):
        return J.step_id(season + 1, 0, "0pre")                     # the whole season is closed, empty steps included
    return J.step_id(season, min(weeks[committed:]), "0pre")


def inclusive_horizon(below):
    """The last step strictly before B (a `W-0pre` step), as an inclusive horizon for a surface built with `journal.upto`: nothing is closed before the first step (None). Never pass B itself."""
    J.check_step(below)
    season, week, slot = int(below[1:4]), int(below[6:8]), below[9:]
    if slot != "0pre":
        raise ClosureError(f"{below!r} is not a week's first step")
    if week > 0:
        return J.step_id(season, week - 1, "7post")
    return J.step_id(season - 1, J.YEAR_CLOSE_WEEK, "7post") if season > 1 else None


def calendar_breaks(data_dir):
    """The calendar weeks that are break weeks (CALENDAR.csv, phase `break`)."""
    import csv
    import os
    with open(os.path.join(data_dir, "CALENDAR.csv"), newline="") as f:
        return {int(r["calendar_week"]) for r in csv.DictReader(f) if r["phase"] == "break"}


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

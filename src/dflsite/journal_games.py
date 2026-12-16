"""Game rows for the public journal: the public box score of every finished game, at the publication step of its kickoff group.

Adapter over the permanent archive (decoded game records). The box score is the public `dfl-public-stats` document (`dflsite.stats.box_score`), which carries only
public facts and passes its own allowlist before it is written.

Kickoff groups (`journal.SLOTS`): Saturday before 17:30 -> 1satA (Ambassador afternoon), Saturday from 17:30 -> 2satN, Sunday 10:00 -> 3sunM, Sunday 13:00 -> 4sunA, Sunday
17:30 and later -> 5sunE, Monday -> 6mon. The week is the calendar week of the game (data/season1/CALENDAR.csv, SCHEDULE.csv, TOUR.csv). Regular-season, Tour and postseason games are mapped
here (the postseason rounds take their calendar weeks from the calendar's notes; they record no kickoff, so they share slot 4sunA of their week, an ordering convention, not a published time).
A game of any other kind raises `UnmappedGame` (nothing is guessed).
"""
import csv
import datetime
import os

from . import journal as J
from . import stats as S


class UnmappedGame(Exception):
    pass


def slot_of(date, kickoff):
    wd = datetime.date.fromisoformat(date).weekday()          # Monday 0 ... Sunday 6
    hh, mm = (int(x) for x in kickoff.split(":"))
    minutes = hh * 60 + mm
    if wd == 5:
        return "1satA" if minutes < 17 * 60 + 30 else "2satN"
    if wd == 6:
        return "3sunM" if minutes < 12 * 60 else "4sunA" if minutes < 17 * 60 + 30 else "5sunE"
    if wd == 0:
        return "6mon"
    raise UnmappedGame(f"a game on weekday {wd} has no kickoff group")


POST_NOTES = {"wild_card": "wild card round", "divisional": "divisional round", "conference": "conference championships", "bowl": "Ambassador Bowl", "coronation": "Diamond Coronation"}
POST_DEFAULT_SLOT = "4sunA"   # postseason games record no kickoff time; the round's games share this slot of their calendar week (an ordering convention for the journal, not a published schedule)


def week_maps(data_dir):
    """({numbered regular week: calendar week}, {tour round: calendar week}, {postseason round: calendar week}). The postseason weeks are read from the calendar's notes."""
    num, tour, post = {}, {}, {}
    with open(os.path.join(data_dir, "CALENDAR.csv"), newline="") as f:
        for r in csv.DictReader(f):
            if r["phase"] == "regular" and r["numbered_week"]:
                num[int(r["numbered_week"])] = int(r["calendar_week"])
            elif r["phase"] in ("postseason", "ambassadors"):
                for key, note in POST_NOTES.items():
                    if r["note"] == note:
                        post[key] = int(r["calendar_week"])
    with open(os.path.join(data_dir, "TOUR.csv"), newline="") as f:
        for r in csv.DictReader(f):
            tour[int(r["tour_round"])] = int(r["calendar_week"])
    return num, tour, post


def step_of(rec, maps):
    num, tour = maps[0], maps[1]
    post = maps[2] if len(maps) > 2 else {}
    kind = rec["gid"].split("/", 1)[1].split(":")
    if rec["kind"] == "regular":
        week = num[int(kind[1][1:])]
    elif rec["kind"] == "tour":
        week = tour[int(kind[1][1:])]
    elif rec["kind"] in ("playoff", "bowl", "coronation"):
        rnd = kind[2] if rec["kind"] == "playoff" else rec["kind"]
        if rnd not in post:
            raise UnmappedGame(f"postseason round {rnd!r} has no calendar week")
        week = post[rnd]
        slot = slot_of(rec["date"], rec["kickoff"]) if rec["kickoff"] else POST_DEFAULT_SLOT
        return J.step_id(rec["season"], week, slot)
    else:
        raise UnmappedGame(f"{rec['kind']} games have no publication step defined yet")
    return J.step_id(rec["season"], week, slot_of(rec["date"], rec["kickoff"]))


def _side(box, s):
    """A side's club abbreviation; the Ambassador Bowl's two All-Star sides are not member clubs and have none, so the side is known by its name in the public box score."""
    t = box["teams"][s]
    return t["abbr"] or t["city"]


def round_of(rec):
    """The postseason round of a game ('wild_card', 'divisional', 'conference', 'bowl', 'coronation'), read from its id, or None for any other game."""
    if rec["kind"] == "playoff":
        return rec["gid"].split("/", 1)[1].split(":")[2]
    return rec["kind"] if rec["kind"] in ("bowl", "coronation") else None


def game_row(rec, teams, ident, maps, feed_id=None):
    """-> (step, gid, data, season) for one decoded archive game."""
    step = step_of(rec, maps)
    box = S.box_score(rec, teams, ident, feed_id(rec) if feed_id else S.slug(rec["gid"]))
    S.check_public(box)
    data = {"gid": rec["gid"], "game_kind": rec["kind"], "stat_group": box["stat_group"], "home": _side(box, "home"),
            "away": _side(box, "away"), "final": box["final"], "periods": box["periods"], "box": box}
    rnd = round_of(rec)
    if rnd:
        data["round"] = rnd
    return step, rec["gid"], data, rec["season"]


def from_archive_games(records, teams, ident, maps, feed_id=None):
    """-> Journal of game rows in step order. `teams`: {city: {"abbr","name","colors"}}; `ident`: {pid: {"name","pos"}}."""
    staged = [game_row(rec, teams, ident, maps, feed_id) for rec in records]
    staged.sort(key=lambda t: (t[0], t[1]))
    j = J.Journal()
    for step, _, data, season in staged:
        j.append(step, "game", season, data)
    return j

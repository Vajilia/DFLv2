"""Game rows for the public journal: the public box score of every finished game, at the publication step of its kickoff group.

Stage 1 adapter over the permanent archive (decoded game records). The box score is the public `dfl-public-stats` document (`dflsite.stats.box_score`), which carries only
public facts and passes its own allowlist before it is written.

Kickoff groups (`journal.SLOTS`): Saturday before 17:30 -> 1satA (Ambassador afternoon), Saturday from 17:30 -> 2satN, Sunday 10:00 -> 3sunM, Sunday 13:00 -> 4sunA, Sunday
17:30 and later -> 5sunE, Monday -> 6mon. The week is the calendar week of the game (data/season1/CALENDAR.csv, SCHEDULE.csv, TOUR.csv). Regular-season and Tour games are mapped
here; postseason and Bowl games raise `UnmappedGame` until their steps are defined with the scheduler (nothing is guessed).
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


def week_maps(data_dir):
    """{numbered regular week: calendar week}, {tour round: calendar week}."""
    num, tour = {}, {}
    with open(os.path.join(data_dir, "CALENDAR.csv"), newline="") as f:
        for r in csv.DictReader(f):
            if r["phase"] == "regular" and r["numbered_week"]:
                num[int(r["numbered_week"])] = int(r["calendar_week"])
    with open(os.path.join(data_dir, "TOUR.csv"), newline="") as f:
        for r in csv.DictReader(f):
            tour[int(r["tour_round"])] = int(r["calendar_week"])
    return num, tour


def step_of(rec, maps):
    num, tour = maps
    kind = rec["gid"].split("/", 1)[1].split(":")
    if rec["kind"] == "regular":
        week = num[int(kind[1][1:])]
    elif rec["kind"] == "tour":
        week = tour[int(kind[1][1:])]
    else:
        raise UnmappedGame(f"{rec['kind']} games have no publication step defined yet")
    return J.step_id(rec["season"], week, slot_of(rec["date"], rec["kickoff"]))


def from_archive_games(records, teams, ident, maps, feed_id=None):
    """-> Journal of game rows in step order. `teams`: {city: {"abbr","name","colors"}}; `ident`: {pid: {"name","pos"}}."""
    staged = []
    for rec in records:
        step = step_of(rec, maps)
        box = S.box_score(rec, teams, ident, feed_id(rec) if feed_id else S.slug(rec["gid"]))
        S.check_public(box)
        staged.append((step, rec["gid"], {"gid": rec["gid"], "game_kind": rec["kind"], "stat_group": box["stat_group"], "home": box["teams"]["home"]["abbr"],
                                         "away": box["teams"]["away"]["abbr"], "final": box["final"], "periods": box["periods"], "box": box}, rec["season"]))
    staged.sort(key=lambda t: (t[0], t[1]))
    j = J.Journal()
    for step, _, data, season in staged:
        j.append(step, "game", season, data)
    return j

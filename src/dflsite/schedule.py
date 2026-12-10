"""The weekly presentation schedule (owner decisions of 2026-12-10, section 6). A pure function of game presentation lengths: no clock, no randomness, no league access.

GROUPS, in order: 1satA (Saturday afternoon, the Ambassador games), 2satN, 3sunM, 4sunA, 5sunE, 6mon. All games of a group start together.
SOFT gates (1satA to 2satN, 3sunM to 4sunA, 4sunA to 5sunE): the next group may begin once the preceding group has been on for its 20-minute minimum plus a one-minute transition,
even though games of the earlier group are still in progress.
HARD gates (2satN to 3sunM, 5sunE to 6mon, and Monday night to the next week's first group): every game started so far must have finished, and the required league activities that
sit between the two (passed in, never invented here) must be complete, plus the one-minute transition.

A game's presentation length is at least 20 minutes and has no maximum. Recorded movement inside a play is never altered; only the pacing between plays is stretched
(`presentation_minutes`). Times are minutes from the week's first start.

Nothing about a game that has not started may be published: `public_view` shows a group's start only once it has started and a game's end only once it has ended.
"""
GROUPS = ("1satA", "2satN", "3sunM", "4sunA", "5sunE", "6mon")
HARD_AFTER = ("2satN", "5sunE")          # a hard gate sits after each of these groups (and after the week's last group)
MIN_PRESENTATION = 20.0
TRANSITION = 1.0
DEFAULT_GAP_S = 6.34                      # seconds of pacing between plays that gives a 25-minute average on the measured spatial games (see tools/measure_viewer_length.py)


def presentation_minutes(motion_s, plays, gap_s=DEFAULT_GAP_S, minimum=MIN_PRESENTATION):
    """Minutes to present a game: the recorded movement of its plays (never changed) plus pacing between plays (`gap_s` per play), stretched if needed to reach the minimum."""
    total = (motion_s + plays * gap_s) / 60.0
    if total < minimum:
        total = minimum                  # the extra time is pacing between plays, not movement
    return total


def gate_between(prev, this):
    """'hard' when a hard gate lies between two groups in the canonical order, else 'soft'."""
    i, j = GROUPS.index(prev), GROUPS.index(this)
    return "hard" if any(i <= GROUPS.index(g) < j for g in HARD_AFTER) else "soft"


def plan_week(minutes_by_group, activities=None, start=0.0):
    """minutes_by_group: {group: [presentation minutes of each game]} (absent or empty groups are skipped). activities: {'2satN': minutes of required league activity after
    Saturday night's games, '5sunE': same after Sunday evening's, 'week': after Monday night, before the next week's first group}. Returns the plan: for each group its start, its
    games' ends and its end, and `week_end` and `next_start` (when the following week's first group may begin)."""
    activities = activities or {}
    plan, prev, started_end = {"groups": {}}, None, start
    for g in GROUPS:
        games = minutes_by_group.get(g) or []
        if not games:
            continue
        for d in games:
            if d < MIN_PRESENTATION:
                raise ValueError(f"a presentation of {d} minutes is below the {MIN_PRESENTATION}-minute minimum")
        if prev is None:
            s, gate = start, "first"
        elif gate_between(prev, g) == "soft":
            s, gate = plan["groups"][prev]["start"] + MIN_PRESENTATION + TRANSITION, "soft"
        else:
            between = max([activities.get(x, 0.0) for x in HARD_AFTER if GROUPS.index(prev) <= GROUPS.index(x) < GROUPS.index(g)] or [0.0])
            s, gate = started_end + between + TRANSITION, "hard"
        s = max(s, plan["groups"][prev]["start"] + TRANSITION) if prev else s
        plan["groups"][g] = {"start": s, "gate": gate, "ends": [s + d for d in games], "end": s + max(games)}
        started_end = max(started_end, plan["groups"][g]["end"])
        prev = g
    plan["week_end"] = started_end
    plan["next_start"] = started_end + activities.get("week", 0.0) + TRANSITION
    return plan


def plan_season(weeks, activities=None):
    """weeks: list of {group: [minutes]}; activities as in plan_week. Returns the weekly plans (times from the season's start) and the total length in minutes."""
    t, plans = 0.0, []
    for w in weeks:
        p = plan_week(w, activities, start=t)
        plans.append(p)
        t = p["next_start"]
    return {"weeks": plans, "length": plans[-1]["week_end"] if plans else 0.0}


def public_view(plan, now):
    """What may be shown at minute `now`: a group that has not started is only 'pending' (no time, no length); a started group shows its start, and each of its games shows an end
    only once it has ended. Published start times can therefore never reveal how long an unreleased game will run."""
    out = []
    for g in GROUPS:
        p = plan["groups"].get(g)
        if p is None:
            continue
        if p["start"] > now:
            out.append({"group": g, "status": "pending"})
        else:
            out.append({"group": g, "status": "on", "start": p["start"], "games": [{"ended": e <= now, **({"end": e} if e <= now else {})} for e in p["ends"]]})
    return out

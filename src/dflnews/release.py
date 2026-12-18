"""When a story may become public (a pure function of the journal's game steps and the broadcast's game release times; no I/O).

A story is written at a journal step: it may use what happened at that step and earlier, nothing later (docs/LONG_TERM_ARCHITECTURE.md, "Horizon rule"). It must therefore not be
PUBLIC before everything it may use is public. `step_release_times` turns "when each game is released" into "when each step is": the release time of a step is the latest release
time of any game at that step or an earlier one. Steps without games (league activities before Saturday, the Bowl's and the year's close) inherit the time of the last game before them;
the caller may then raise them to the release time of the thing they report (an event or an honors part) with `raise_to`. Nothing here ever lowers a time, and times never decrease with the step.

Games are not the only thing a story may use: a trade, a signing or an award must be public too. Each such surface has its own schedule of horizons (`cover_time`); an item is released no earlier than
every required surface covers its step, and is HELD (never published) while one does not. `check_surfaces` is the matching property.

`check` is the property the rehearsal must hold: every item's release time is at least the release time of every game at or before its step.
"""
from dflsite import journal as J


def step_release_times(game_steps, game_release_s, extra_steps=()):
    """game_steps: {gid: step}; game_release_s: {gid: seconds at which the game (its final) is public}; extra_steps: steps that carry no game but have items.
    -> {step: seconds}, non-decreasing in step order."""
    missing = [g for g in game_steps if g not in game_release_s]
    if missing:
        raise KeyError(f"no release time for game {missing[0]}")
    by_step = {}
    for g, st in game_steps.items():
        J.check_step(st)
        by_step[st] = max(by_step.get(st, 0), game_release_s[g])
    steps = sorted(set(by_step) | {J.check_step(s) for s in extra_steps})
    out, cur = {}, 0
    for st in steps:
        cur = max(cur, by_step.get(st, 0))
        out[st] = cur
    return out


def raise_to(times, step, seconds):
    """A step whose own subject becomes public later than the games before it (an honors part, an event): the step, and every later step, is at least `seconds`."""
    J.check_step(step)
    out, floor = {}, None
    for st in sorted(set(times) | {step}):
        base = times.get(st, 0)
        if st >= step:
            base = max(base, seconds)
        out[st] = base
    cur = 0
    for st in sorted(out):
        cur = max(cur, out[st])
        out[st] = cur
    return out


def item_release_s(item_step, times):
    """The release time of an item written at `item_step`: that of the latest known step at or before it (0 before any game)."""
    J.check_step(item_step)
    cur = 0
    for st in sorted(times):
        if st > item_step:
            break
        cur = times[st]
    return cur


def check(items, game_steps, game_release_s, release_of):
    """items: [(id, step)]; release_of(id) -> seconds the item is scheduled to be public. -> list of violations (id, step, scheduled, earliest_allowed, game)."""
    bad = []
    games = sorted(((st, g) for g, st in game_steps.items()))
    for iid, step in items:
        scheduled = release_of(iid)
        worst = None
        for st, g in games:
            if st > step:
                break
            if game_release_s[g] > scheduled and (worst is None or game_release_s[g] > game_release_s[worst]):
                worst = g
        if worst is not None:
            bad.append((iid, step, scheduled, game_release_s[worst], worst))
    return bad


def cover_time(schedule, step):
    """schedule: {horizon_step: seconds}: at `seconds` a public surface (for example the transactions surface) starts to show everything through `horizon_step`.
    -> the earliest second at which `step` is covered, or None when no published horizon reaches it (the dependent item must then be HELD, never guessed)."""
    J.check_step(step)
    best = None
    for h, t in schedule.items():
        if J.check_step(h) >= step and (best is None or t < best):
            best = t
    return best


def item_release_with_surfaces(item_step, times, surfaces, required=()):
    """The release time of an item at `item_step`: no earlier than the games, and no earlier than the cover time of each required surface.
    surfaces: {name: schedule}; `required`: names that must be present in `surfaces`: a required name that is missing counts as "not covered" (the item is held), never as "nothing to check".
    -> (seconds or None, [names of the surfaces that do not cover the step yet]). An uncovered surface holds the item (None)."""
    base = item_release_s(item_step, times)
    held = [n for n in sorted(required) if n not in surfaces]
    for name, sched in sorted(surfaces.items()):
        c = cover_time(sched, item_step)
        if c is None:
            held.append(name)
        else:
            base = max(base, c)
    return (None if held else base), sorted(set(held))


def check_surfaces(items, surfaces, release_of, required=()):
    """items: [(id, step)]. -> violations (id, step, scheduled, surface, cover_time): an item scheduled before a required surface covers its step. A held item (scheduled None)
    is not a violation (it is not published); an item scheduled while a surface does not cover its step at all is."""
    bad = []
    for iid, step in items:
        scheduled = release_of(iid)
        if scheduled is None:
            continue
        for name in sorted(required):
            if name not in surfaces:
                bad.append((iid, step, scheduled, name, None))
        for name, sched in sorted(surfaces.items()):
            c = cover_time(sched, step)
            if c is None or c > scheduled:
                bad.append((iid, step, scheduled, name, c))
    return bad

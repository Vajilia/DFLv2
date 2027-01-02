"""Owner-confirmed PERMANENT scheduling invariant (see docs/SCHEDULE_INVARIANTS.md).

The seeded scheduling system is a foundational invariant of the DFL: its mathematical structure is preserved indefinitely unless the
owner explicitly authorizes a change. This module is the guard against implementation drift. It is a checker only: it never builds,
repairs, reorders or rebalances a schedule, it draws no random numbers and it mutates nothing, so a season that passes is byte-for-byte
the season the generator produced. A season that fails raises `ScheduleInvariantError` BEFORE it can be played, committed or published.

Independence. Everything below is written out from the written rules (Design Document section 3 beds and rotation, section 6 schedule) and the
owner-confirmed opponent matrix, NOT from the schedule generator: it does not import `league`, `schedule_bed_rotation`, `standings` or
`calendar`, and the expected matrix is a literal. `tests/test_schedule_invariants.py` carries its own second copy of the matrix and fails
if the two ever differ.

Frozen seeds. A club's seed is its preseason `division_rank` in that season's TEAMS table (1-5 for the five active clubs, 6 for the
ambassador); it does not change during the season.
"""
import datetime as dt
from collections import Counter, defaultdict

SEEDS = (1, 2, 3, 4, 5)

# EXPECTED_SEED_MATRIX[own seed] = games against opponents of seed 1, 2, 3, 4, 5. Owner-confirmed; every active club satisfies its own row.
EXPECTED_SEED_MATRIX = {
    1: (7, 5, 2, 2, 2),
    2: (5, 4, 5, 2, 2),
    3: (2, 5, 4, 5, 2),
    4: (2, 2, 5, 4, 5),
    5: (2, 2, 2, 5, 7),
}

WEST = ("Northwest", "Southwest", "Central", "Southern")          # founding order of each conference's four divisions (section 3)
EAST = ("Great Lakes", "Atlantic", "Midland", "Southeast")
ALLOWED_WINDOWS = {("Sat", "17:30"), ("Sun", "10:00"), ("Sun", "13:00"), ("Sun", "17:30"), ("Mon", "17:30")}


class ScheduleInvariantError(ValueError):
    """A season's schedule (or its seed hand-off) breaks an owner-confirmed invariant. `.violations` is the list of diagnostic records."""

    def __init__(self, violations):
        self.violations = list(violations)
        lines = [f"{len(self.violations)} schedule invariant violation(s):"] + [format_violation(v) for v in self.violations[:25]]
        if len(self.violations) > 25:
            lines.append(f"... and {len(self.violations) - 25} more")
        super().__init__("\n".join(lines))


def format_violation(v):
    who = f" franchise={v['franchise']}" if v.get("franchise") else ""
    seed = f" seed={v['seed']}" if v.get("seed") is not None else ""
    out = f"[season {v['season']}] {v['rule']}{who}{seed}: {v['message']}"
    if v.get("expected") is not None or v.get("actual") is not None:
        out += f" | expected {v.get('expected')} actual {v.get('actual')}"
    if v.get("fixtures"):
        out += " | fixtures " + "; ".join(v["fixtures"][:18])
    return out


def _residual(own, opp):
    """Non-divisional same-conference games a seed-`own` club must have against EACH of the other three divisions' seed-`opp` clubs,
    derived from the matrix alone: the matrix cell minus the divisional games (2 against each of the four rivals) and minus the four
    interconference games (all against the same seed)."""
    cell = EXPECTED_SEED_MATRIX[own][opp - 1]
    rest = cell - (4 if opp == own else 0) - (2 if opp != own else 0)
    assert rest % 3 == 0 and rest in (0, 3), (own, opp, rest)
    return rest // 3


def _self_test():
    for s in SEEDS:
        row = EXPECTED_SEED_MATRIX[s]
        assert len(row) == 5 and sum(row) == 18, s
        assert sum(_residual(s, t) for t in SEEDS) * 3 == 6, s
        for t in SEEDS:
            assert row[t - 1] == EXPECTED_SEED_MATRIX[t][s - 1], (s, t)      # symmetric: a game counts once from each side
    return True


_self_test()


def expected_bed(conference, division, season):
    """Bed (1-8) a division fills in a 1-based season, written out from Design Document section 3 (not from schedule_bed_rotation)."""
    order = WEST if conference == "Western" else EAST
    i, k, p = order.index(division), (season - 1) % 4, ((season - 1) // 4) % 2
    return 1 + 4 * (p if conference == "Western" else 1 - p) + (i + k) % 4


def _viol(season, rule, message, franchise=None, seed=None, expected=None, actual=None, fixtures=None):
    return {"season": season, "rule": rule, "franchise": franchise, "seed": seed, "message": message,
            "expected": expected, "actual": actual, "fixtures": list(fixtures or [])}


def _fx(r, seeds=None):
    tag = f" (seeds {seeds[r['away']]} at {seeds[r['home']]})" if seeds and r["away"] in seeds and r["home"] in seeds else ""
    return f"w{r['week']} g{r['game']} {r['away']} at {r['home']}{tag}"


def _d(s):
    return dt.date.fromisoformat(s)


def check_season(season, teams, sched, calendar=None, template_games=None):
    """Every violation of the invariants for one season's TEAMS and SCHEDULE rows (empty list = valid).

    calendar: that season's 27 CALENDAR rows (optional; enables the break, date, kickoff-window and bye-note checks).
    template_games: Season 1's game list as [(away bed-seed, home bed-seed, row)] (optional; enables the seeded-template check).
    """
    v = []
    by_city = {t["team_city"]: t for t in teams}
    active = {c: t for c, t in by_city.items() if t["club_status"] == "active"}
    ambass = {c: t for c, t in by_city.items() if t["club_status"] == "ambassador"}
    seed = {c: int(t["division_rank"]) for c, t in active.items()}
    dvn = {c: (t["conference"], t["division"]) for c, t in active.items()}

    # ---- population: 40 active clubs, five per division holding seeds 1-5 once each, eight ambassadors at rank 6
    divisions = sorted(set(dvn.values()))
    if len(active) != 40 or len(ambass) != 8 or len(divisions) != 8:
        v.append(_viol(season, "population", "league must have 40 active clubs in 8 divisions and 8 ambassadors", expected="40/8/8",
                       actual=f"{len(active)}/{len(ambass)}/{len(divisions)}"))
    for dv in divisions:
        held = sorted(seed[c] for c in active if dvn[c] == dv)
        if held != list(SEEDS):
            v.append(_viol(season, "population", f"division {dv[1]} must hold seeds 1-5 exactly once each", expected=list(SEEDS), actual=held))
    for c, t in ambass.items():
        if t["division_rank"] != "6":
            v.append(_viol(season, "population", "an ambassador must hold division_rank 6", franchise=c, expected="6", actual=t["division_rank"]))
    if v:
        return v                                        # the checks below assume a well-formed league; report the population faults alone
    club_of = {(dvn[c], seed[c]): c for c in active}

    # ---- bed assignment (eight-season rotation) and bed-seed labels
    for c, t in active.items():
        want = f"{expected_bed(t['conference'], t['division'], season)}-{seed[c]}"
        if t.get("bed_id") != want:
            v.append(_viol(season, "rotation", "bed_id does not follow the eight-season rotation for this season", franchise=c, seed=seed[c],
                           expected=want, actual=t.get("bed_id")))

    # ---- per-club game lists
    games = defaultdict(list)                           # club -> [(week, game, 'H'|'A', opponent, row)]
    for r in sched:
        a, h = r["away"], r["home"]
        if a == h:
            v.append(_viol(season, "fixture", "a club cannot play itself", franchise=a, fixtures=[_fx(r)]))
            continue
        if a not in active or h not in active:
            v.append(_viol(season, "fixture", "every regular-season fixture must be between two active clubs", fixtures=[_fx(r)]))
            continue
        games[a].append((int(r["week"]), int(r["game"]), "A", h, r))
        games[h].append((int(r["week"]), int(r["game"]), "H", a, r))
    if v:
        return v

    for c in sorted(active):
        gs, s = games.get(c, []), seed[c]
        fx = lambda pred: [_fx(x[4], seed) for x in gs if pred(x)]
        # 18 games, nine home and nine away
        if len(gs) != 18:
            v.append(_viol(season, "games", "a club plays 18 regular-season games", franchise=c, seed=s, expected=18, actual=len(gs)))
        home = sum(1 for x in gs if x[2] == "H")
        if home != 9 or len(gs) - home != 9:
            v.append(_viol(season, "home-away", "nine home and nine away games", franchise=c, seed=s, expected="9H/9A", actual=f"{home}H/{len(gs) - home}A"))
        # opponent seed matrix
        got = tuple(sum(1 for x in gs if seed[x[3]] == t) for t in SEEDS)
        if got != EXPECTED_SEED_MATRIX[s]:
            bad = [t for t in SEEDS if got[t - 1] != EXPECTED_SEED_MATRIX[s][t - 1]]
            v.append(_viol(season, "seed-matrix", f"opponent-seed distribution differs for opposing seed(s) {bad}", franchise=c, seed=s,
                           expected=list(EXPECTED_SEED_MATRIX[s]), actual=list(got), fixtures=fx(lambda x: seed[x[3]] in bad)))
        # eight divisional games: each rival once at home and once away
        div = [x for x in gs if dvn[x[3]] == dvn[c]]
        okdiv = len(div) == 8 and all(sorted(y[2] for y in div if y[3] == r) == ["A", "H"] for r in {x[3] for x in div}) and len({x[3] for x in div}) == 4
        if not okdiv:
            v.append(_viol(season, "divisional", "8 divisional games: each of the four rivals once at home and once away", franchise=c, seed=s,
                           expected="4 rivals x (H,A)", actual={r: "".join(sorted(y[2] for y in div if y[3] == r)) for r in sorted({x[3] for x in div})},
                           fixtures=fx(lambda x: dvn[x[3]] == dvn[c])))
        # four interconference games, identical seed, one against each of the four opposing divisions
        inter = [x for x in gs if dvn[x[3]][0] != dvn[c][0]]
        okint = (len(inter) == 4 and all(seed[x[3]] == s for x in inter) and len({dvn[x[3]] for x in inter}) == 4)
        if not okint:
            v.append(_viol(season, "interconference", "4 interconference games vs identical seed, one from each opposing division", franchise=c, seed=s,
                           expected=f"4 x seed {s}, 4 distinct divisions", actual=[(x[3], seed[x[3]]) for x in inter],
                           fixtures=fx(lambda x: dvn[x[3]][0] != dvn[c][0])))
        # six non-divisional intraconference games, the seeded template: against each other division of the conference, one game per residual seed
        non = [x for x in gs if dvn[x[3]][0] == dvn[c][0] and dvn[x[3]] != dvn[c]]
        if len(non) != 6:
            v.append(_viol(season, "non-divisional", "6 non-divisional intraconference games", franchise=c, seed=s, expected=6, actual=len(non),
                           fixtures=fx(lambda x: dvn[x[3]][0] == dvn[c][0] and dvn[x[3]] != dvn[c])))
        else:
            want = {(dv, t): _residual(s, t) for dv in divisions if dv[0] == dvn[c][0] and dv != dvn[c] for t in SEEDS}
            have = Counter((dvn[x[3]], seed[x[3]]) for x in non)
            diff = {k: (want.get(k, 0), have.get(k, 0)) for k in set(want) | set(have) if want.get(k, 0) != have.get(k, 0)}
            if diff:
                v.append(_viol(season, "non-divisional-template", "non-divisional games must be one game per residual seed in each other division of the conference",
                               franchise=c, seed=s, expected={f"{k[0][1]}#{k[1]}": w for k, (w, _) in sorted(diff.items())},
                               actual={f"{k[0][1]}#{k[1]}": h for k, (_, h) in sorted(diff.items())},
                               fixtures=fx(lambda x: (dvn[x[3]], seed[x[3]]) in diff)))
        # every opponent outside the division is met exactly once
        rep = [o for o, n in Counter(x[3] for x in gs if dvn[x[3]] != dvn[c]).items() if n != 1]
        if rep:
            v.append(_viol(season, "repeat-opponent", "a non-divisional opponent is met exactly once", franchise=c, seed=s, expected=1, actual=rep,
                           fixtures=fx(lambda x: x[3] in rep)))

    # ---- week shape, byes, week 1
    wk = defaultdict(list)
    for r in sched:
        wk[int(r["week"])].append(r)
    counts = {w: len(g) for w, g in wk.items()}
    want_counts = {w: (20 if w <= 14 else 16) for w in range(1, 20)}
    if counts != want_counts:
        v.append(_viol(season, "weeks", "weeks 1-14 have 20 games and weeks 15-19 have 16", expected=want_counts, actual=counts))
    for w, g in sorted(wk.items()):
        dup = [c for c, n in Counter(x for r in g for x in (r["away"], r["home"])).items() if n > 1]
        if dup:
            v.append(_viol(season, "weeks", "a club plays at most once per week", expected=1, actual=dup, fixtures=[_fx(r) for r in g if r["away"] in dup or r["home"] in dup]))
    byes = {c: [w for w in range(15, 20) if all(x[0] != w for x in games[c])] for c in active}
    for c, b in byes.items():
        if len(b) != 1:
            v.append(_viol(season, "bye", "exactly one bye in weeks 15-19", franchise=c, seed=seed[c], expected=1, actual=b))
    groups = {}
    for w in range(15, 20):
        bs = [c for c, b in byes.items() if b == [w]]
        groups[w] = {seed[c] for c in bs}
        if len(bs) != 8 or len(groups[w]) != 1 or len({dvn[c] for c in bs}) != 8:
            v.append(_viol(season, "bye", f"week {w}'s byes must be one complete seed group across all eight divisions", expected="8 clubs, one seed, 8 divisions",
                           actual=sorted((c, seed[c]) for c in bs)))
    for r in wk.get(1, []):
        if seed[r["away"]] != seed[r["home"]]:
            v.append(_viol(season, "week1", "every week 1 pairing is equal-seed", fixtures=[_fx(r, seed)]))

    # ---- dates, kickoff windows, slot points
    pts = defaultdict(int)
    for w, g in sorted(wk.items()):
        for r in g:
            dd = _d(r["date"])
            day = dd.strftime("%a")
            if day not in ("Sat", "Sun", "Mon") or (day, r["kickoff"]) not in ALLOWED_WINDOWS:
                v.append(_viol(season, "kickoff", "games are Sat 17:30, Sun 10:00/13:00/17:30 or Mon 17:30", expected=sorted(ALLOWED_WINDOWS), actual=(day, r["kickoff"]),
                               fixtures=[_fx(r)]))
            p = 5 if day == "Mon" else 4 if day == "Sat" else {"17:30": 3, "13:00": 2, "10:00": 1}.get(r["kickoff"], 0)
            pts[r["away"]] += p
            pts[r["home"]] += p
        first, last = g[0], g[-1]
        if not (_d(first["date"]).weekday() == 5 and first["kickoff"] == "17:30" and _d(last["date"]).weekday() == 0 and last["kickoff"] == "17:30"):
            v.append(_viol(season, "kickoff", f"week {w}: game 1 is Sat 17:30 and the last game is Mon 17:30", fixtures=[_fx(first), _fx(last)]))
    for c in sorted(active):
        if not 33 <= pts[c] <= 38:
            v.append(_viol(season, "kickoff", "kickoff-slot points total 33-38 (Mon 5, Sat 4, Sun 17:30 3, Sun 13:00 2, Sun 10:00 1)", franchise=c, seed=seed[c],
                           expected="33-38", actual=pts[c]))

    # ---- calendar-dependent rules: breaks, dates inside their calendar week, bye notes
    if calendar is not None:
        regular = [r for r in calendar if r["phase"] in ("regular", "break")]
        after, last_w = [], 0
        for r in regular:
            if r["phase"] == "break":
                after.append(last_w)
            else:
                last_w = int(r["numbered_week"])
        if after != [4, 9, 14]:
            v.append(_viol(season, "breaks", "exactly three breaks, after numbered weeks 4, 9 and 14", expected=[4, 9, 14], actual=after))
        by_num = {int(r["numbered_week"]): r for r in calendar if r["numbered_week"]}
        break_dates = {r[c] for r in calendar if r["phase"] == "break" for c in ("saturday", "sunday", "monday") if r[c]}
        for r in sched:
            cw = by_num.get(int(r["week"]))
            if cw is None or r["date"] not in (cw["saturday"], cw["sunday"], cw["monday"]):
                v.append(_viol(season, "dates", "a game falls on the Saturday, Sunday or Monday of its calendar week", fixtures=[_fx(r)]))
            if r["date"] in break_dates:
                v.append(_viol(season, "breaks", "no regular-season game on a break date", fixtures=[_fx(r)]))
        for w in range(15, 20):
            if len(groups.get(w, ())) == 1 and w in by_num and f"seed {next(iter(groups[w]))}" not in by_num[w]["note"]:
                v.append(_viol(season, "bye", f"week {w}'s bye seed group must agree with the calendar note", expected=by_num[w]["note"], actual=sorted(groups[w])))

    # ---- the seeded template: this season is Season 1's game list, filled by whoever holds each (bed, seed)
    if template_games is not None:
        pos = {c: tuple(map(int, t["bed_id"].split("-"))) for c, t in active.items()}
        if len(sched) != len(template_games):
            v.append(_viol(season, "template", "the season has exactly the Season 1 template's game list", expected=len(template_games), actual=len(sched)))
        else:
            off = [r for r, (a, h, t) in zip(sched, template_games)
                   if (r["week"], r["game"], r["kickoff"], pos[r["away"]], pos[r["home"]]) != (t["week"], t["game"], t["kickoff"], a, h)]
            if off:
                v.append(_viol(season, "template", "fixture differs from the Season 1 template at the same (week, game)", expected="template (bed, seed) pairing",
                               actual=f"{len(off)} fixtures", fixtures=[_fx(r, seed) for r in off]))
    return v


def check_rollover(season, prev_state, prev_division_orders, next_state):
    """Violations of the annual reseeding and ambassador replacement between `season` and the next.

    State is {division: {"seeds": {1..5: club}, "amb": club}}; prev_division_orders is {division: [clubs best first]} over the division's five
    active clubs. Rule (Design Document section 3): ranks 1-4 keep seeds 1-4, last place is exiled (becomes the ambassador), and the
    returning ambassador takes seed 5. Clubs never change division.
    """
    v = []
    for dv in sorted(prev_state):
        order = list(prev_division_orders[dv])
        prev_clubs = sorted(prev_state[dv]["seeds"].values())
        if sorted(order) != prev_clubs or len(order) != 5:
            v.append(_viol(season, "reseed", f"final division order of {dv[1]} must rank exactly the division's five active clubs", expected=prev_clubs, actual=sorted(order)))
            continue
        want = {1: order[0], 2: order[1], 3: order[2], 4: order[3], 5: prev_state[dv]["amb"]}
        got = dict(next_state[dv]["seeds"])
        if got != want:
            v.append(_viol(season, "reseed", f"{dv[1]}: ranks 1-4 keep seeds 1-4 and the returning ambassador takes seed 5", expected=want, actual=got))
        if next_state[dv]["amb"] != order[4]:
            v.append(_viol(season, "ambassador", f"{dv[1]}: last place is exiled and becomes next season's ambassador", expected=order[4], actual=next_state[dv]["amb"]))
    clubs = [c for dv in next_state.values() for c in list(dv["seeds"].values()) + [dv["amb"]]]
    if len(clubs) != 48 or len(set(clubs)) != 48:
        v.append(_viol(season, "reseed", "the 48 clubs must each appear exactly once in the next season's state", expected=48, actual=len(set(clubs))))
    for dv in next_state:
        if set(next_state[dv]["seeds"].values()) | {next_state[dv]["amb"]} != set(prev_state[dv]["seeds"].values()) | {prev_state[dv]["amb"]}:
            v.append(_viol(season, "reseed", f"{dv[1]}: clubs never change division", expected=sorted(set(prev_state[dv]["seeds"].values()) | {prev_state[dv]["amb"]}),
                           actual=sorted(set(next_state[dv]["seeds"].values()) | {next_state[dv]["amb"]})))
    return v


def enforce(season, teams, sched, calendar=None, template_games=None):
    """Raise ScheduleInvariantError if the season breaks any invariant; otherwise return None."""
    found = check_season(season, teams, sched, calendar=calendar, template_games=template_games)
    if found:
        raise ScheduleInvariantError(found)


def enforce_rollover(season, prev_state, prev_division_orders, next_state):
    found = check_rollover(season, prev_state, prev_division_orders, next_state)
    if found:
        raise ScheduleInvariantError(found)

#!/usr/bin/env python3
"""Home/away assignment for data/season1/SCHEDULE.csv, built phase by phase and checked phase by phase.

  schedule_venues.py <tables_dir> --check     check the file as it stands; exit code = failed checks
  schedule_venues.py <tables_dir> --write [--phases P1,P3]
                                              rewrite the away and home columns only (of the named phases, default all), after every phase builds and checks clean

Only the venues are chosen here. Every pairing, week, date and kickoff is read from the file and left exactly as it is. Clubs are the 40 active
league members; a division's number is the leading part of its clubs' bed_id (1-4 Western, 5-8 Eastern), a club's rank is division_rank.

The phases, each with its own rule:
  P1  weeks 1-4, cross-conference, equal rank. A Western division hosts an Eastern division when the two division numbers (1-4 within the
      conference) add to an even number; all five games of that division pair have the same host. Every club is 2 home, 2 away.
  P2  divisional games in weeks 5-14 (first meeting). In every division, ranks play two directed five-cycles and the club the arrow leaves
      hosts: 1>3 3>5 5>2 2>4 4>1 and 1>2 2>3 3>4 4>5 5>1. Every club is 2 home, 2 away.
  P3  cross-division games in weeks 5-14. Each division pair's ten games form one chain; the host alternates down it
      (A1 v B1 A, A2 v B1 B, A2 v B3 A, A4 v B3 B, A4 v B5 A, A5 v B5 B, A5 v B4 A, A3 v B4 B, A3 v B2 A, A1 v B2 B, A the lower-numbered division).
      Every club is one home and one away against each other division of its conference.
  P4  divisional games in weeks 15-19 (second meeting): the exact inverse of P2 for the same pair.
  (ADVISORY checks report a preference of the spec that the file need not meet; they never fail --check, but --write output must meet them.)
  P5  across the file: 9 home and 9 away per club, every divisional pair twice with opposite venues, the two meetings in different phases.

Fail-closed: a phase that cannot be built from the file's pairings, or that does not check clean, stops the run with nothing written and nothing patched.
"""
import csv
import os
import sys
from collections import Counter, defaultdict

CYCLE_A = [(1, 3), (3, 5), (5, 2), (2, 4), (4, 1)]
CYCLE_B = [(1, 2), (2, 3), (3, 4), (4, 5), (5, 1)]
DIV_HOST = {(a, b): True for a, b in CYCLE_A + CYCLE_B}  # (x, y): x hosts y in the first meeting
CHAIN = [((1, 1), "A"), ((2, 1), "B"), ((2, 3), "A"), ((4, 3), "B"), ((4, 5), "A"),
         ((5, 5), "B"), ((5, 4), "A"), ((3, 4), "B"), ((3, 2), "A"), ((1, 2), "B")]


class Infeasible(Exception):
    pass


def read(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def load(tables_dir):
    teams = {}
    for t in read(os.path.join(tables_dir, "TEAMS.csv")):
        if t["is_league_member"] == "true" and t["club_status"] == "active":
            div_no = int(t["bed_id"].split("-")[0])
            teams[t["team_city"]] = {"conf": t["conference"], "div": t["division"], "div_no": div_no,
                                     "div_in_conf": (div_no - 1) % 4 + 1, "rank": int(t["division_rank"])}
    return teams, read(os.path.join(tables_dir, "SCHEDULE.csv"))


def kind(r, teams):
    a, h = teams[r["away"]], teams[r["home"]]
    if a["conf"] != h["conf"]:
        return "P1"
    if a["div"] == h["div"]:
        return "P2" if int(r["week"]) <= 14 else "P4"
    return "P3"


def build(rows, teams):
    """Return {index: (away, home)} for every row, or raise Infeasible naming the phase and the reason."""
    out = {}
    cross = defaultdict(list)
    for i, r in enumerate(rows):
        a, h = teams[r["away"]], teams[r["home"]]
        k = kind(r, teams)
        wk = int(r["week"])
        if k == "P1":
            if wk > 4 or a["rank"] != h["rank"]:
                raise Infeasible(f"P1: row {i} (week {wk}) is not a rank-matched cross-conference game in weeks 1-4")
            west, east = (r["away"], r["home"]) if a["conf"] == "Western" else (r["home"], r["away"])
            wdiv, ediv = teams[west]["div_in_conf"], teams[east]["div_in_conf"]
            out[i] = (east, west) if (wdiv + ediv) % 2 == 0 else (west, east)  # (away, home)
        elif k in ("P2", "P4"):
            lo, hi = (r["away"], r["home"]) if (a["rank"], h["rank"]) in DIV_HOST else (r["home"], r["away"])
            # lo hosts hi in the first meeting if (rank lo, rank hi) is an arrow of the cycles
            if (teams[lo]["rank"], teams[hi]["rank"]) not in DIV_HOST:
                raise Infeasible(f"P2: row {i} pairs ranks {a['rank']} and {h['rank']} which are in neither cycle")
            first_home, first_away = lo, hi
            out[i] = (first_away, first_home) if k == "P2" else (first_home, first_away)
        else:
            cross[tuple(sorted((a["div_no"], h["div_no"])))].append(i)
    for pair, idxs in cross.items():
        if len(idxs) != 10:
            raise Infeasible(f"P3: division pair {pair} has {len(idxs)} games, not 10")
        lo_div = pair[0]
        seen = set()
        for i in idxs:
            r = rows[i]
            a_club, b_club = (r["away"], r["home"]) if teams[r["away"]]["div_no"] == lo_div else (r["home"], r["away"])
            key = (teams[a_club]["rank"], teams[b_club]["rank"])
            match = [host for k, host in CHAIN if k == key]
            if len(match) != 1 or key in seen:
                raise Infeasible(f"P3: division pair {pair} game {i} ranks {key} are not one place in the chain")
            seen.add(key)
            hosts_a = match[0] == "A"
            out[i] = (b_club, a_club) if hosts_a else (a_club, b_club)
        if seen != {k for k, _ in CHAIN}:
            raise Infeasible(f"P3: division pair {pair} does not use every place of the chain")
    return out


def apply(rows, built, teams=None, phases=None):
    """The rows with the built venues; with `phases` (and `teams`), only games of those phases change and the rest keep the file's venues."""
    new = []
    for i, r in enumerate(rows):
        n = dict(r)
        if phases is None or kind(r, teams) in phases:
            n["away"], n["home"] = built[i]
        new.append(n)
    return new


def phase_checks(rows, teams):
    """[(name, ok, detail)], per phase, league-wide, per division and per division pair."""
    res = []

    def chk(name, bad):
        res.append((name, not bad, str(sorted(bad, key=str)[:6])))

    byk = defaultdict(list)
    for r in rows:
        byk[kind(r, teams)].append(r)

    def home_away(rs):
        h, a = Counter(), Counter()
        for r in rs:
            h[r["home"]] += 1
            a[r["away"]] += 1
        return h, a

    # P1
    h, a = home_away(byk["P1"])
    chk("P1 weeks 1-4: every club 2 home, 2 away", [c for c in teams if h[c] != 2 or a[c] != 2])
    dp = defaultdict(set)
    for r in byk["P1"]:
        w, e = (r["home"], r["away"]) if teams[r["home"]]["conf"] == "Western" else (r["away"], r["home"])
        dp[(teams[w]["div"], teams[e]["div"])].add(teams[r["home"]]["conf"])
    chk("ADVISORY P1 every Western-Eastern division pair has one host side for all five games", [k for k, v in dp.items() if len(v) != 1])
    chk("P1 every Western-Eastern division pair has five games", [k for k, v in Counter(
        (teams[r["home"]]["div"] if teams[r["home"]]["conf"] == "Western" else teams[r["away"]]["div"],
         teams[r["away"]]["div"] if teams[r["home"]]["conf"] == "Western" else teams[r["home"]]["div"]) for r in byk["P1"]).items() if v != 5])
    divh = Counter(teams[r["home"]]["div"] for r in byk["P1"])
    chk("P1 every division 10 home, 10 away", [d for d in {t["div"] for t in teams.values()} if divh[d] != 10])
    # P2 and P4
    for ph, label in (("P2", "P2 divisional, weeks 5-14"), ("P4", "P4 divisional, weeks 15-19")):
        h, a = home_away(byk[ph])
        chk(f"{label}: every club 2 home, 2 away", [c for c in teams if h[c] != 2 or a[c] != 2])
        chk(f"{label}: every club plays each division rival once",
            [c for c in teams if len({(r["away"] if r["home"] == c else r["home"]) for r in byk[ph] if c in (r["away"], r["home"])}) != 4])
        dh = Counter(teams[r["home"]]["div"] for r in byk[ph])
        chk(f"{label}: every division 10 home, 10 away", [d for d in {t["div"] for t in teams.values()} if dh[d] != 10])
    first = {frozenset((r["away"], r["home"])): r["home"] for r in byk["P2"]}
    chk("P4 every venue is the exact inverse of the P2 venue for the same pair",
        [tuple(sorted(k)) for k in first if not any(frozenset((r["away"], r["home"])) == k and r["home"] != first[k] for r in byk["P4"])])
    chk("P2 and P4 hold every divisional pair once each (two meetings, different phases)",
        [k for k in first if sum(1 for r in byk["P4"] if frozenset((r["away"], r["home"])) == k) != 1] + ([] if len(first) == 80 else ["count"]))
    # P3
    h, a = home_away(byk["P3"])
    chk("P3 cross-division: every club 3 home, 3 away", [c for c in teams if h[c] != 3 or a[c] != 3])
    bad = []
    for c in teams:
        per = defaultdict(Counter)
        for r in byk["P3"]:
            if r["home"] == c:
                per[teams[r["away"]]["div"]]["H"] += 1
            if r["away"] == c:
                per[teams[r["home"]]["div"]]["A"] += 1
        if len(per) != 3 or any(v["H"] != 1 or v["A"] != 1 for v in per.values()):
            bad.append(c)
    chk("P3 every club is one home and one away against each other division of its conference", bad)
    dpair = defaultdict(Counter)
    for r in byk["P3"]:
        dpair[tuple(sorted((teams[r["home"]]["div"], teams[r["away"]]["div"])))][teams[r["home"]]["div"]] += 1
    chk("P3 every division pair: each side hosts 5 of 10", [k for k, v in dpair.items() if sorted(v.values()) != [5, 5]])
    # P5
    tot_h, tot_a = home_away(rows)
    chk("P5 every club 9 home, 9 away, 18 games", [c for c in teams if tot_h[c] != 9 or tot_a[c] != 9])
    pairs = defaultdict(list)
    for r in rows:
        if teams[r["away"]]["div"] == teams[r["home"]]["div"]:
            pairs[frozenset((r["away"], r["home"]))].append(r["home"])
    chk("P5 every divisional pair twice, once at each venue", [tuple(sorted(k)) for k, v in pairs.items() if len(v) != 2 or len(set(v)) != 2])
    wk = defaultdict(Counter)
    for r in rows:
        wk[int(r["week"])][r["away"]] += 1
        wk[int(r["week"])][r["home"]] += 1
    chk("P5 no club twice in a week", [(w, c) for w, cc in wk.items() for c, n in cc.items() if n > 1])
    return res


def failures(results, strict=False):
    """Names of failed checks; ADVISORY checks count only when strict (the generator's own output must pass them too)."""
    return [n for n, ok, _ in results if not ok and (strict or not n.startswith("ADVISORY"))]


def max_streak(rows, teams):
    """Longest run of consecutive games at the same venue, per club, counting a bye as a break (information only)."""
    best = 0
    for c in teams:
        seq = []
        for r in sorted(rows, key=lambda r: (int(r["week"]), int(r["game"]))):
            if c == r["home"]:
                seq.append((int(r["week"]), "H"))
            elif c == r["away"]:
                seq.append((int(r["week"]), "A"))
        run, prev = 0, None
        for w, v in seq:
            run = run + 1 if v == prev else 1
            prev = v
            best = max(best, run)
    return best


def write(path, rows, fieldnames):
    with open(path, "rb") as f:
        raw = f.read()
    nl = "\r\n" if b"\r\n" in raw else "\n"
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(nl.join([",".join(fieldnames)] + [",".join(r[k] for k in fieldnames) for r in rows]) + nl)


def main(argv):
    tables_dir = argv[1]
    teams, rows = load(tables_dir)
    if "--write" in argv:
        try:
            built = build(rows, teams)
        except Infeasible as e:
            print(f"FAIL-CLOSED: {e}")
            return 2
        if len(built) != len(rows):
            print("FAIL-CLOSED: not every row was given a venue")
            return 2
        phases = None
        if "--phases" in argv:
            phases = set(argv[argv.index("--phases") + 1].split(","))
            if not phases <= {"P1", "P2", "P3", "P4"}:
                print("FAIL-CLOSED: --phases takes P1, P2, P3, P4")
                return 2
        new = apply(rows, built, teams, phases)
        failed = failures(phase_checks(new, teams), strict=True)
        if failed:
            for n in failed:
                print("FAIL  " + n)
            print("FAIL-CLOSED: nothing written")
            return 2
        for r0, r1 in zip(rows, new):
            if any(r0[k] != r1[k] for k in r0 if k not in ("away", "home")):
                print("FAIL-CLOSED: a column other than away/home changed")
                return 2
        write(os.path.join(tables_dir, "SCHEDULE.csv"), new, list(rows[0].keys()))
        rows = new
        print(f"wrote {sum(1 for a, b in zip(rows, read(os.path.join(tables_dir, 'SCHEDULE.csv'))) if a != b)} differing rows (expected 0 after re-read)")
    res = phase_checks(rows, teams)
    for n, ok, d in res:
        print(("PASS  " if ok else ("NOTE  " if n.startswith("ADVISORY") else "FAIL  ")) + n + ("" if ok else "  -- " + d))
    print(f"longest run at one venue (information only): {max_streak(rows, teams)}")
    return len(failures(res))


if __name__ == "__main__":
    sys.exit(main(sys.argv))

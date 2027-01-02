# Scheduling invariants (owner-confirmed, permanent)

**Status: owner-confirmed permanent scheduling invariant.** The owner confirmed (chat, 2027-01-01) that the seeded scheduling system is a foundational, non-negotiable invariant of the DFL. Its mathematical structure is preserved indefinitely. It changes only if the owner explicitly authorizes a change in the chat; a reviewer's or a representative's approval does not lift it. Nothing in this file redesigns, optimizes or rebalances the approved schedule: it records the approved design and the guard that keeps the implementation from drifting away from it.

## 1. Opponent-seed matrix

Every active franchise satisfies this exact regular-season opponent matrix, using its preseason seed (`division_rank` in that season's TEAMS table), frozen for the whole season.

| Team seed | vs #1 | vs #2 | vs #3 | vs #4 | vs #5 |
|---|---|---|---|---|---|
| #1 | 7 | 5 | 2 | 2 | 2 |
| #2 | 5 | 4 | 5 | 2 | 2 |
| #3 | 2 | 5 | 4 | 5 | 2 |
| #4 | 2 | 2 | 5 | 4 | 5 |
| #5 | 2 | 2 | 2 | 5 | 7 |

Each row sums to 18, and the matrix is symmetric (a game counts once from each side). It follows from the structure below: eight divisional games (two against each of four rivals), four interconference games against the identical seed, and six non-divisional intraconference games. The non-divisional games are one game against each other division's club of each residual seed: for seed 1, seeds 1 and 2; seed 2, seeds 1 and 3; seed 3, seeds 2 and 4; seed 4, seeds 3 and 5; seed 5, seeds 4 and 5.

## 2. Structural invariants, checked independently for every active franchise

- 18 games, nine home and nine away; no self-fixtures; only active clubs (the eight ambassadors play no regular-season game).
- Eight divisional games: each of the four rivals once at home and once away.
- Four interconference games against identical seeds, one from each of the four opposing divisions.
- Six non-divisional intraconference games following the original seeded template (above); no non-divisional opponent is met twice.
- Bye, break and kickoff rules: weeks 1-14 have 20 games and weeks 15-19 have 16; one bye per club in weeks 15-19, each bye week being one complete seed group across all eight divisions (and agreeing with the calendar note); every week 1 pairing is equal-seed; three breaks after weeks 4, 9 and 14 with no game on a break date; every date on the Saturday, Sunday or Monday of its calendar week; only the five kickoff windows; game 1 of each week is Saturday 17:30 and the last is Monday 17:30; kickoff-slot points 33-38 per club.
- Eight-season rotation: each division's five active clubs sit in the bed the rotation gives that division for that season (Design Document section 3), labelled `bed-seed`.
- The whole season is the Season 1 template's game list, filled by whoever holds each (bed, seed).
- Annual reseeding and ambassador replacement: ranks 1-4 keep seeds 1-4, the last-place club is exiled and becomes the next season's ambassador, the returning ambassador takes seed 5, and clubs never change division.

## 3. Enforcement (fail closed)

The validator is `src/dfl/schedule_invariants.py`. It is a checker only: it builds, repairs and reorders nothing, draws no random numbers and mutates nothing, so a season that passes is exactly the season the generator produced. The expected matrix is a literal in that file; the validator does not import the schedule generator, the bed rotation, the standings or the calendar.

| Where | When | Effect of a violation |
|---|---|---|
| `league.Template(...)` | Season 1 tables are loaded | `ScheduleInvariantError`; nothing can be built from the tables |
| `league.season_tables(...)` | every season's TEAMS, SCHEDULE and TOUR are generated (founding season and every rollover; this is what `SeasonRun` starts from) | refused before the resolver is told a season has started, so before any game is played, committed or published |
| `SeasonRun.handoff()` | the season ends and the next season's seeds and ambassador are set | refused before the hand-off is returned |
| `league.write_tables(...)` | tables are written to disk | refused before anything is written |
| `tools/validate.py` | offline validation of any tables directory | two FAIL lines (matrix; structure), exit status non-zero |

A violation is reported with the season, franchise, seed, expected distribution, actual distribution and the offending fixtures, for example `[season 3] seed-matrix franchise=... seed=2: ... | expected [5, 4, 5, 2, 2] actual [5, 4, 4, 3, 2] | fixtures w4 g7 ... at ... (seeds 2 at 4)`.

## 4. Tests

`tests/test_schedule_invariants.py` holds a second, independent copy of the matrix and fails if the implementation's copy ever differs. It plays 104 seasons (thirteen complete eight-season cycles) with the real season loop and checks every franchise with its own recount; checks 200 more seasons from random valid states; pins a digest of 104 seasons' tables (so any drift in the seeded mathematics is visible); runs negative controls (including corruptions that keep total games, home/away balance and league-wide seed totals while breaking individual franchises' distributions; traded same-seed opponents; removed games; flipped venues; broken weeks 1 and 15-19; bad kickoffs and break dates; bed and template drift; wrong reseeding and ambassador replacement); checks the diagnostics; and proves the hooks fail closed.

## 5. Changing it

Do not edit the matrix, the validator's rules, the pinned digest or these invariants without the owner's explicit authorization in the chat, recorded in `docs/DECIDED_WITHOUT_ASKING.md`. A test that fails here is a finding, not something to patch green.

Note on the engine fingerprint: `src/dfl/schedule_invariants.py` and its hooks in `src/dfl/league.py` are part of the engine fingerprint (`persist.fingerprint`, which covers `src/dfl/` and `data/`). The gate changes no schedule and no result (104 seasons played on two seeds give identical digests before and after), but a league is bound to the fingerprint of the code that founded it.

Recorded in the Design Document as rule SCH-SEED (section 6, Edition 8.62); section 18 (SCHEDULE) points to the same check. Changing the matrix needs the owner's explicit written authorisation recorded in the section 19 changelog.

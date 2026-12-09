# Game viewer and broadcast: architecture plan (Issue #1)

Status: **plan only; nothing implemented.** Issue #1 says to confirm exact timings and presentation with you before implementation, and the validated baseline must finish validation first. Work happens on its own branches, in an isolated preview, with the existing site preview preserved.

## What already exists (verified in the repository)

* `dfl-public-playback` v1 and `tools/export_playback.py`: per-game files with recorded positions and events, gated by the published feed, and a per-play `dir` field that is a display convention.
* `src/dflsite/broadcast.py` and `tools/broadcast_*`: a shared broadcast clock and a fixed timetable (`docs/BROADCAST_PLAN.md`): about 48 hours per league year, every segment a fixed length, so the schedule never reveals anything about a game.
* The new statistics release (`dfl-public-stats`) supplies box scores, drives, player and career figures for the graphics and tickers.

## Architecture

1. **One renderer, many franchises.** A single canvas renderer reads a *franchise asset manifest* per team (`teams/<abbr>/theme.json` plus images): end-zone text and colors, midfield logo, accent marks, uniform colors and number style, helmetless sprite palette. No franchise has its own code. A missing asset falls back to the team's feed colors and a plain end zone, so the viewer works before ChatGPT's art exists. The art itself (logos, uniforms, field designs, aesthetic) is made separately by you and ChatGPT.
2. **Field.** One shared field template with regulation markings. A home franchise supplies only decoration; neutral-site branding is a separate decision for you.
3. **Fixed attack direction.** Home offense always attacks screen-right, away offense screen-left (your proposed convention), for the whole game including overtime. The renderer applies one transform to player and ball coordinates, line of scrimmage, first-down marker and every directional overlay. Lettering and field art are never mirrored. Recorded data and simulation are untouched.
4. **Sprites.** Helmetless chibi female athletes: a body template with swappable uniform, number, hair and skin parameters, so players are generated from palette data, not 48 × 53 hand-drawn sets. Animation states: idle, huddle, line up, run, throw, catch, tackle, celebrate.
5. **Truthful motion.** Positions during a recorded snap come from the trace. Huddles, milling and formation transitions between plays are cosmetic and are drawn only in the gaps between recorded events. Nothing is shown that implies an action the record does not hold.
6. **Pacing.** A presentation layer stretches the gaps between plays to reach the target game length; it never changes an outcome, and play timing inside a snap stays as recorded. Contextual graphics (drive summary, comparison, milestone) fill natural pauses, from the stats release.
7. **Scoreboard and fullscreen.** Persistent top-center scoreboard; fullscreen on desktop and mobile (with a fallback where the browser blocks it).
8. **Tickers.** Bottom ticker 1: other live games as clickable scores; choosing one joins that game's shared timeline. Ticker 2: rotating facts from public data (milestones, comparisons, history), only for things already committed.
9. **Scheduling.** A pure function, `plan_week(games, groups, rules) -> {game: start}`, driven by game durations, so it can be tested without a browser. Soft gates start the next group at floor plus transition even while earlier games run (overlap). Hard gates wait for the previous group to finish.

## Decisions I need from you (these change what spectators see)

| # | Question | My recommendation |
|---|---|---|
| 1 | Target and floor game length (25 and 20 minutes are working figures) | Keep 25 and 20; I will measure week length under them before you commit |
| 2 | Hard-gate meaning: all unfinished games of the prior group must end (the issue's recommended reading) | Yes |
| 3 | Which groups exist (Saturday afternoon Ambassador, Saturday night, Sunday morning, afternoon, evening, Monday night) and what "required weekly activities" before Saturday are | Confirm the list |
| 4 | Variable game length versus the existing fixed-slot design. Today every slot has a fixed length so that the schedule leaks nothing. Letting overtime games run long means a game still on after its group ends tells viewers it went to overtime | Accept: that is how live television behaves, and the ticker shows it anyway. It is a change from the current rule, so it is yours to make |
| 5 | Neutral-site branding | Plain neutral field until you decide |
| 6 | Home right, away left | Fine as proposed |

## Acceptance tests (planned)

Overlap and hard-gate behavior over many seeds (no game starts before its gate, none runs into the next league week); game switching from the ticker joins the right shared timeline; fullscreen on desktop and mobile; fixed direction correct across all quarters, possession changes and overtime in replay and live; no future-result leaks (scrambling unreleased results leaves the viewer's inputs unchanged); week and season length distribution; simulation digests unchanged (the viewer reads released files only).

## Not started

All of it. I will not begin until validation is done and you have answered 1 to 4.

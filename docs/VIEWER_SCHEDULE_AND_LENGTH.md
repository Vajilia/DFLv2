# Viewer schedule and presentation length (2026-12-10)

Implements section 6 of `docs/OWNER_DECISIONS_2026-12-10.md`. Code: `src/dflsite/schedule.py` (pure functions), tests `tests/test_site_schedule.py` (11), measurement tool `tools/measure_viewer_length.py` (read-only).

## Rules as built

* Groups in order: Saturday afternoon (Ambassador), Saturday night, Sunday morning, Sunday afternoon, Sunday evening, Monday night. All games of a group start together.
* **Soft gates** (Saturday afternoon to Saturday night, Sunday morning to Sunday afternoon, Sunday afternoon to Sunday evening): the next group may begin 21 minutes after the previous group started (its 20-minute minimum plus a one-minute transition), even if games are still in progress. The plan starts a group at the earliest moment allowed; whether to space groups further is a spectator-experience choice that is the owner's.
* **Hard gates** (Saturday night to Sunday morning, Sunday evening to Monday night, Monday night to the next week's first group): every game started so far has ended, the required league activities between the two are complete (their lengths are passed in; **none are invented**), and a one-minute transition has passed.
* **Length:** a game's presentation is at least 20 minutes and has no maximum. Recorded movement inside a play is never changed; only the pacing between plays is stretched, uniformly, to reach the minimum.
* **No leakage:** `public_view(plan, now)` shows a group's start only once it has started and a game's end only once it has ended. A pending group carries no time. A test changes the durations of games that have not started and shows the public view is identical. A published "starts at 10:47" would reveal that earlier games last until 10:46, so no such time is ever published ahead of the group starting.

## Measurement (24 spatial games from a generated test league; one seed; aggregates only)

| Quantity | Value |
|---|---|
| Recorded movement per game (steps x 0.05 s, all stored traces) | 398 s on average (350 to 445) |
| Plays per game | about 174, of which about 119 have a stored trace; the other 55 have no recorded movement |
| Pacing between plays that gives a 25-minute average | **6.3 s** per play (all 174 plays); about 4.1 s gives the 20-minute minimum |
| Presentation per game at 6.34 s | mean 25.0 min (22.7 to 27.0) |
| One week (24 games, six groups, no extra activities) | 2.39 h from first start to last game end |
| 19 regular weeks, transitions only | 45.7 h |
| Same with 20, 20 and 60 minutes of required activities after Saturday night, Sunday evening and each week | 76.4 h (illustrative, those lengths are not from the league) |

Limits: the pool is 24 games and is dealt out repeatedly, so every simulated week is the same length, which is an artifact of the small pool; these are not variation estimates. The measurement is of the spatial engine at its current speed of play, one league, one seed. Weeks with Tour games on Saturday afternoon only have the two groups modeled; the Ambassador Bowl, postseason games and the league's existing required weekly activities (the broadcast plan's slots) are not included. The roughly 48-hour reference in the owner's message is consistent with 45.7 h of play plus a small amount of activity time.

## What this does not settle

* How the 55 untraced plays per game (no recorded movement) are shown on screen. The viewer must not invent timing for them; they get only the between-play pacing. That is a viewer design item.
* Whether to start each group at the earliest allowed moment or spaced further apart (spectator experience).
* The lengths of the required league activities between the gates, which belong to the existing broadcast plan and the runner.
* Postseason and Ambassador Bowl group layouts and their steps in the journal.

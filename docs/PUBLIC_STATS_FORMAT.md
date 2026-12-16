# Public statistics format (`dfl-public-stats`, version 1)

Status: **implemented and tested on fixtures and two generated leagues; not deployed; not validated on a real machine** (Milestone 2, branch `feature/milestone-2-feeds-2026-12-09`).

Code: `src/dflsite/stats.py` (pure library), `tools/export_stats.py` (command line), `tests/test_site_stats.py`.

## Rule: nothing is invented

Every published number is one of:

* **recorded** – copied from the archived game record: a player's box-score line, the two team lines, the final score;
* **derived** – counted from the record's play table by a rule below, and only where that rule reconciles with what the engine recorded.

Where the archive does not hold a fact, the document says so (`null`, an unattributed list, or a note). Nothing is estimated.
Never published: ratings, attributes, growth, traits, memories, valuations, ballots, play calls, formations, coverage, trace data, injury detail,
the league seed. `check_public` refuses a document with a key outside the allowlist or a key that names hidden data.

## Gating, identity and layout

`tools/export_stats.py --archive A --feed F --out O` opens the archive read-only, reads the live public feed (teams, rosters, Bowl All-Star rosters),
and keeps only games with `seq <=` the feed's published event count. Names come only from those public files; a player on no public roster is listed
by id with `name: null`.

```
O/latest.json                      pointer {release, feed_events}, replaced atomically after the release is complete
O/releases/e<events>-<hash10>/     immutable; named by content, so re-exporting the same league state is a no-op
    manifest.json                  every file with sha256 and size
    index.json                     all games (gid, feed id, season, stat_group, file, sha256, scores, drives available?), seasons, groups
    identity.json                  player id → name, pos (public roster data only)
    games/<season>-<game>.<hash10>.json      box score
    players/<id>.json              per season and group, plus career per group
    teams/<abbr>.json              per season and group: record, totals for and against
    leaders/S<season>.json         season leaders per group
    leaders/career.json            career leaders per group
```

The last 4 releases are kept (`--keep`).

## Stat groups

`regular`, `postseason` (playoff and coronation), `tour` (Ambassador Tour), `bowl` (Ambassador Bowl). Every stored figure is per group; groups are never summed in storage.
Owner decision (2026-12-10): career leaderboards default to `regular` (`default_view` / `default_career_view`); each other group is available on its own; an optional
`combined` career view adds all four groups together (`combined` is computed, never a stored group; maxima such as longest field goal take the maximum).

## Box score (`kind: box`)

`teams`, `final`, `periods`, `winner`, `scoring_by_period`, `scoring_plays`, `team_stats` (31 recorded team keys), `penalties` (by type), `players`
(`home`, `away`, `unattributed`), `drives`, `integrity`, `notes`. A drive's `yard_line` is yards from the offense's own goal line (0–100).

**Integrity.** `integrity` reports four checks: scoring rows equal the final score; rush/pass/sack yards equal the team lines; play counts equal the
team lines; counted possessions equal the recorded drive counts. `drives` is `null` and `scoring_by_period` is `null` (with a note) when their check fails.
Across the 68 games of two generated test leagues, scoring, yards, plays and drives reconcile in every game. (One game first failed the drive check; the cause is under "Drive results".)

**Players.** A player is placed on a side only when the play table settles it by role (strict role rules); a recorded line with no settled side is listed under
`unattributed` with a note. Every player with a recorded line is listed exactly once.

**Recorded player keys:** att, comp, pass_yds, sacked, sack_yds, car, rush_yds, tgt, rec, rec_yds, tkl, ast, sack, tfl, pd, ff, fr, fg_att, fg_made,
fg_long, ko, ko_tb, punts, punt_yds, punt_in20, punt_tb, kr, kr_yds, pr, pr_yds, pen, pen_yds.

**Derived player keys** (`pass_td, int_thrown, rush_td, rec_td, fum_lost, xp_att, xp_made, int_made, ret_td, def_td`): a touchdown is credited to the
nearest earlier run, scramble or completion; a touchdown on a defensive or return play is classified by the preceding row. Where the engine also recorded
the same count (touchdowns, extra points, interceptions), the derived value equals the recorded value for every player in the 68 test games.

**Drive results:** touchdown, field goal, missed field goal, safety, punt, interception, fumble lost, kneel, turnover on downs, end of half, end of
regulation, end of game, other. Possessions open only on snaps, punts and field-goal attempts; return touchdowns belong to no offensive possession. The engine counts a possession from the moment a
team receives the ball, so a team that receives it and has no snap before the half or game ends still has a possession of zero plays (rows: penalties, timeouts, injuries
only). That was the one early mismatch (a return penalty as the half expired); the tail rule fixes it, only after a non-scoring possession of the other team, and is covered by tests.
If a game's possessions still fail to match the recorded counts, the list is withheld.

## Leaders

Per season and group, and career per group: the categories in `LEADER_CATEGORIES`, top 10 with ties kept at the cut, ordered by value then name. Only
positive values are listed.

## Known limits (facts, not defects to hide)

* Retired or never-rostered players have `name: null` (no public identity source for them in the feed).
* Per-game club is derived from the play table; a player with no settled side is not credited to a club.
* Comparisons (team vs team, player vs player) are computed by the client from the `teams/` and `players/` files; there is no separate comparison file.
* Draft history, transactions and awards: see `docs/RECORDS_VERIFICATION_M2.md`.


## Retired players and the public identity record (2026-12-16)

On a real 38-season league the roster-only rule left **18,393 of 20,500 player pages and every career leaderboard row for players who had left the rosters without a name**. `tools/export_stats.py --identities <journal>` (and `tools/export_playback.py --identities <journal>` for replays) now name such a player from the public identity record (the narrative journal's identity rows: name and position, first made public no later than the last exported season; the roster always wins; a withheld name stays `null`). With a journal through season 35, 829 players remained unnamed, all first public after the journal's last season. Nothing private is added: only players in published games appear, and appearing in a published game made the name public. `src/dflsite/journal.py: identities_from_file, merge_public_identities`; tests in `tests/test_public_identities.py`. Open: the same limit applies to the public feed's own profile and search pages; and a production export must be given a journal that covers every closed season.

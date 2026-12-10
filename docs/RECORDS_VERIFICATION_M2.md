# Milestone 2: which records exist (verified 2026-12-09)

Method: read the engine, ledger and archive code and the generated archives of two leagues (44 play-engine games, 24 spatial games). Status words:
**exported** = implemented, tested, in `dfl-public-stats`; **available, not exported** = the data exists in the league but no feed carries it yet;
**not recorded** = the league never stores it, so it cannot be published without a change to the engine or ledger (a baseline change that needs your
approval and revalidation).

| Item | Status | Facts |
|---|---|---|
| Box scores | exported | Recorded team lines and player lines plus rule-derived counts; four integrity checks per game (scoring, yards, plays, drives). |
| Individual player stats | exported | Per season and stat group; 31 recorded keys (including assisted tackles) and 10 derived keys. |
| Career stats | exported | Per stat group, summed over seasons. Default view is regular season; the other groups are separate; an optional combined view adds all four (owner decision 2026-12-10). |
| Statistical leaderboards | exported | Season and career, per group, 19 categories, top 10 with ties. |
| Drive summaries | exported | All 68 test games reconcile with the recorded drive counts (the one early mismatch was a possession with no snap, now counted as the engine counts it). A game that fails the check still has its drive list withheld. |
| Team and player comparisons | exported (as data) | The `teams/` and `players/` files contain everything a comparison needs; the comparison itself is computed by the viewer. |
| Player profiles and search | **not integrated; cannot be ported as written** | The preview is `site/template.html` in the separate repository `Vajilia/DFL` (single page, data embedded at build time). Its player profile and search use `ovr` (overall rating), trait and salary, and offer an "Overall at least" filter and an "Overall, highest first" sort. The DFLv2 public feed forbids the true overall and any estimate of it. Porting the preview's profile/search code unchanged would publish hidden ratings. It has to be rebuilt against the DFLv2 public feed (rosters plus the new stats files), without the overall filter and sort. Not done. |
| Transactions | available, not exported | The ledger's event log records sign, release, claim, trade, restructure, IR, IR return, promote, cut-down, contract retirement and option decisions, with club, player id, and for money events salary or cap hit. It is part of the league state, not of the game archive. Exporting it means a new feed file and its hidden-data tests; the public feed's roster already shows cap hit and years left, so contract figures are not a new disclosure. Not built. |
| Draft history | **not recorded** | Draft picks are not logged by the ledger and are not in the archive. Only the resulting rosters exist. Publishing draft history needs a recording change in the engine or ledger. The recording change is authorized by the owner (2026-12-10) after baseline validation; future drafts will be recorded accurately and past ones are not fabricated. The feed spec's rule that the draft order and lottery are never exported would be refined to committed past drafts only. |
| Awards and accomplishments | **built** (`src/dflsite/awards.py`, `docs/PUBLIC_AWARDS_FORMAT.md`) | The league has Tiaras, rings and hall-of-fame inductions (honours). The honors documents already show past, committed results; the awards feed publishes them by journal step (rings at the Ambassador Bowl's close, Tiaras and hall entries at the year's close), so a result cannot appear before its event. There are no MVP, all-league or statistical-title awards in the league, and none are invented. *(This row corrected 2026-12-10: it earlier said the feed spec forbids exporting awards.)* |

## What this means

* Everything marked *exported* needs no baseline change, and the exporter only reads the archive and the public feed.
* Transactions and awards feeds are built (2026-12-10) as journal-driven additive files; see `docs/PUBLIC_TRANSACTIONS_FORMAT.md` and `docs/PUBLIC_AWARDS_FORMAT.md`.
* Draft history is the only item that cannot be done without changing the engine or ledger. I will not invent it from rosters.

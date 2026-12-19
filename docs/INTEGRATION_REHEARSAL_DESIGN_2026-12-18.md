# Integration rehearsal design (2026-12-18; proposed, not run)

Purpose: show, on a **fresh disposable league that is never the permanent one**, that the whole chain works together and fails safely: simulation, archive, journal, narrative, feeds, statistics, replays, broadcast scheduler, publisher, private hosting and the viewer. Nothing here deploys to production, spends money, or generates the permanent league. The permanent league is generated only after the owner authorizes it, from a revision that passed this rehearsal.

## 1. Three things kept apart

| Layer | What it is | Rule |
|---|---|---|
| **Pinned candidate** | engine and data at `512dd1e` (validated by ChatGPT; harness `c0ea1df`) | Never modified. `tools/release_identity.py` proves `src/dfl` and `data` are byte-identical to it. |
| **Integration revision** | everything the rehearsal runs besides the engine: journal builder, honors, narrative, feeds, statistics, playback export, broadcast daemon, publisher, viewer assets, identity ledger | Frozen by a recorded identity (section 2) before each rehearsal. A change after the freeze means a new rehearsal; passes are not inherited. |
| **Development tooling** | century benchmark, evaluation and analysis tools, handoff tool | May change freely; never part of the served tree. |

## 2. Release identity (record before every rehearsal)

`python3 -I tools/release_identity.py --candidate 512dd1e... --harness c0ea1df... --out <private>/identity.json` records: integration SHA and whether the tree is clean (a rehearsal requires clean), candidate and harness SHAs, whether engine and data equal the candidate, a content hash of each tree (src, site, data, tools, tests), hashes of the contract documents, and every public format and version the code declares. The file is kept with the rehearsal's evidence and quoted in any pass claim. Still to add to it when the rehearsal exists: the asset manifest and the alert manifest.

## 3. Tiers (what can be done where)

| Tier | Where | What | Needs |
|---|---|---|---|
| T0 | this workspace, virtual time | the suites that already exist (season, controller, broadcast run/build/supervisor/timetable/plan/guard, publish, future-result mutation, replay tools, viewer browser suites) | nothing new; rerun on the frozen revision |
| T1 | this workspace, fresh disposable league (seed 970000 or above, not the benchmark), **real time, shortened season** | the real-league items below that virtual time cannot prove: real feeds, transactions, honors and narrative with a future-result mutation, name survival across trade/exile/restart, fault injection, desktop and mobile viewer measurements | existing resources only. Limit: this workspace restarts, which kills background jobs; a run longer than a few hours needs relaunch support (the daemon already resumes; the rehearsal must prove it) |
| T2 | the capped 48-hour broadcast rehearsal package prepared in November (`docs/BROADCAST_REHEARSAL.md`, `FRESH_REHEARSAL_*`) on a private host | one complete real-time season (106 windows, 400 games) with the guard and drills | **owner authorization and a host** (a financial commitment). Not started and not assumed. |
| T3 | ChatGPT's independent validation | candidate 5 on a real machine under its harness | owner's attended window; ChatGPT owns it |

T1 is where this work can proceed now. T2 is where the remaining uncertainty about real-time behaviour over many hours lives, and the design should not claim it is covered by T1.

## 4. Test matrix (gate, test, pass criterion, status)

| Gate | Test | Pass criterion | Status |
|---|---|---|---|
| Release identity | `release_identity.py`, clean tree | recorded; engine/data identical to candidate | tool done; to run at the freeze |
| Spoiler: daemon | `tests/test_season_future_mutation.py` | whole public tree byte-identical until release time; negative control differs after | passes (synthetic rig) |
| Spoiler: journal | `tools/journal_prefix_check.py` | journal through season A equals the first A seasons of a longer one | passes (20 vs 41 seasons) |
| Spoiler: narrative | `tests/test_news_long.py` on the real journal | changing a later game changes nothing earlier; regeneration identical | passes (10-season slice; 20 running); full length after the benchmark |
| Spoiler: real surfaces | T1 mutation: change one future result in the disposable league's archive copy and compare every release before it, byte for byte, over feeds, transactions, honors, narrative, history, tickers, identities, indexes, replay URLs, status and network responses | identical until the release second; accepted lookahead stated (whole plays inside a five-second bucket) | **open** |
| Award and name correctness | `century_evaluate.py` journal check; `tests/test_honors_year.py`; identity ledger test | every award in its own year; past staff and retired players named from records taken at the time, else blank | done on benchmark; ledger covers seasons recorded after 2026-12-18 only |
| Scheduler and recovery | T1 fault injection, section 5 | each fault: no wrong or missing public file, no early result, daemon resumes at the right second | **open** |
| Atomic publication | kill the publisher at every write boundary (reuse `tests/test_site_publish*.py` points) | readers never see a partial release; replay of publication idempotent | partly (unit level) |
| Storage and recovery | `century_evaluate.py` plus backup/restore budget (runbook section 3) | restored league digest identical; publication cursor correct after restore | 25 seasons measured; 100 open |
| Replay completeness | `tools/replay_coverage.py`, `replay_public_scan.py` on the T1 league | every released game has its replay; scan finds no private field | tools exist; to run |
| Statistics reconciliation | `export_stats` totals against box scores by group and step | zero unreconciled | the export reports withheld unreconciled drives and scoring by period; the reconciliation counts have not been reviewed yet |
| Viewer | desktop and phone-size browser runs on T1 with frame rate and bytes per minute | within the budgets in `BROADCAST_FRONTEND_CONTRACT.md`; no console errors; the earlier failing status request fixed or explained | **open** |
| Private hosting access control | requests without credentials; directory listing; private paths | all refused; no archive or journal served | design only (T2 host) |
| Accessibility and browsers | existing browser suites plus keyboard and contrast checks | none failing | partly |
| Rollback | section 6 drills | each ends in the stated state | **open** |
| Draft history | owner decision 8: only after baseline validation, scope confirmed, validated separately | n/a now | not started, deliberately |

## 4b. A gap the rehearsal cannot test yet: narrative and statistics are not part of the live pipeline

Checked by search on 2026-12-18: the per-event builder (`tools/broadcast_build.py`) and the daemon publish the feed, replays, live recordings and honors. **Neither the public statistics nor the narrative is produced or released by them.** `export_stats.py` and `run_narrative.py` are standalone tools run on a finished league, which is how they were validated. For the viewer experience the owner wants, both have to appear at the time they belong to and not before, so before the rehearsal there is development work, not only testing:

1. **Statistics per event.** `export_stats.py` limits games to the feed's published events, so a release per event is possible, but a full export per event is a whole new directory of tens of thousands of files (35,454 files, 216 MB at 41 seasons) and takes about 90 s at 41 seasons. It needs incremental publication (reuse unchanged files, write only the changed player, team, leader and index files) and the release name must stay a content hash. Measured at 41 seasons: `index.json` is 5.4 MB and `identity.json` 1.0 MB, both rewritten each event and growing with history (about 13 MB and 2.5 MB at 100 seasons). A viewer should not download these per page; the index needs pagination or a per-season split. This is a format question for the owner-facing design, not a bug.
   **Review by ChatGPT (2026-12-18 10:57 UTC) and what it changed:** (1) the statistics snapshot is cumulative, so it is revealed only when every expected final through event N is confirmed public (a straggler in N-1 blocks N); until then the previous snapshot stays, labelled with its true through-event; (2) a story may use more than games: `check` proved only games, so `release.py` now also takes a schedule per surface (`cover_time`, `item_release_with_surfaces`, `check_surfaces`): an item is released no earlier than every required surface covers its step and is HELD while one does not. **The transactions surface (`src/dflsite/transactions.py`, a pure function of the journal and a horizon) is not published by the daemon, so with no schedule all 1,798 T1 stories are held** (`narrative_release_plan.py` exits 2); the earlier "0 violations" held only for games. The journal itself is built after the fact from the event log, so a live journal (built per event, prefix-identical by `journal_prefix_check`) is a prerequisite of transactions, honors-by-journal and stories; (3) week lookups are keyed by (season, week).
   **Live journal and the stable step (built and tested, same day):** the builder now writes the journal after every event (`store/journal/journal.sqlite`, replaced in one rename; the event records its rows and digest). Testing it found that **event order is not step order**: the first Tour round is broadcast after week 1 but is dated Saturday night of week 1, before the week's Sunday games already in the journal. A later event therefore adds rows in front of rows that are already public, so the journal after event N is not a prefix of the later journal, and the journal's row number `n` is not stable. Rules that follow: a surface or story may rely on the journal only up to the **stable step** (the first step a later event can still add; computable live from the public schedule, which lists every unplayed game's step); the transactions surface must not expose `n` until it is stable; the story release rule already delays by the latest game at or before the step, so it stays safe. `tests/test_broadcast_build.py::JournalAcrossEvents` pins the property: rows below the first step a later event adds never change, and one event does add earlier steps.
   **Closed horizon (ChatGPT's review of the stable-step note, built same day):** `src/dflsite/closure.py` (pure) gives B, the earliest step an outstanding event could still add to; only steps strictly below B are closed. Events with a known calendar week (offseason = week 0, regular and break weeks, Tour rounds, postseason rounds, year close) bound at that week's `0pre`; an event with no week of its own (the trade deadline) bounds at the clock of the events before it in the plan; a finished season closes through its end. The builder records `closed_below`, `closed_rows` and `closed_digest` per event, verifies before replacing anything that the previous event's closed slice is byte-identical and that B did not move back, and says in its docstring that `rows`/`digest` describe one snapshot only. Coarse by design (a week stays open while any event of that week is outstanding), so it can only delay. Tests: `tests/test_closure.py` (6: Tour round, monotone closure over a season, unknown event, regression refused, digest sees an early-identity correction, a late same-step row, a duplicate and a missing row) and `tests/test_broadcast_build.py::JournalAcrossEvents` (every event's recorded closed slice equals the same slice of the final journal; closure and closed rows only grow; row numbers are stable inside the closed slice; a corrected early identity changes the digest). **Still open from that review:** stories and surfaces do not use the closed horizon yet (no code publishes from it); a delayed public release and restart are not tested against it; the first event of a later season has no previous record in its own builds file to verify against.
   **Update (same day, built):** the builder now runs `tools/export_stats.py` once per event into the private `store/stats/` and records the release in `builds["events"][seq]["stats"]` (`tests/test_broadcast_build.py`: each event's release exists, covers exactly the games built so far, none from a later event). Revealing it is not built: the rule is that the release of event N may be shown only after the last game of N is released (never earlier; coarse but safe), plus a mutation test on the revealed surface. **I withdraw the "incremental release first" ordering I sent ChatGPT:** a full export costs about 2 s of work per season of history (87 s at 41 seasons), and a new league's history starts empty, so a full rebuild per event is affordable for years of operation; incremental publication is an optimization to schedule when history gets long. The thing that does not scale is retention: `--keep 200` stores a full copy per event (about 216 MB at 41 seasons), so a long run needs hard-linked or pruned releases before the permanent league runs for many seasons.
   **Measured on the T1 league (one season, stats exported at consecutive events):** a week event changes about 800 player pages, 40 team pages, its games, two leaderboards, `identity.json` and `index.json` (866 of 1,634 files); a smaller event 174 of 2,054. So per-event change is bounded by the players who played, about 900 small files (hundreds of bytes to a few KB each) at any history length; only `index.json` and `identity.json` grow with history. Incremental publication (write only the changed files into a new release, hard-link the rest) is therefore cheap; the growth problem is those two files.
2. **Narrative release by step.** Each story carries the journal step it was written at; the daemon needs a mapping from step to broadcast time so a story is public only after the step's games and honors are. Generation is niced offline work (380 s for 41 seasons of history), so it can run ahead of the clock, but the isolation proof must then cover the *release* of the stories, not only their generation. Today nothing releases them.
3. **Names at event time.** The journal and the exports take names from the league when they run. In the live builder the identity ledger (`tools/identity_ledger.py`) must be taken at each year close for any export made after the fact to name retired players and past staff.
4. **Spoiler surface grows.** Statistics pages, leaderboards, career totals and stories are new result-bearing surfaces. The future-result mutation test of section 4 has to include them once they exist.

**Prototype result for (2), 2026-12-18 (T1 league, one season, seed 970200, built by `broadcast_build.py` in about 13 minutes):** `src/dflnews/release.py` computes the earliest release time of every journal step from the broadcast's own game release times (window start with overruns applied, plus game length and viewer delay), and `tools/narrative_release_plan.py` applies it to the season's stories: 1,798 stories from 11 outlets generated in 2 s, scheduled between second 3,556 and second 172,200 of the 172,800-second season, **0 of 1,798 scheduled before a game they may use**. The league activities before Saturday are released conservatively at the first game of their week; the Bowl's and year's close at their honors parts. Not yet done: the daemon does not release them (no reveals, no story index), the stories are generated after the whole season is built (acceptable: the builder runs ahead of the clock, and a later season's stories are generated while the earlier one airs), and a story's own wording has not been checked against what is public at its release second (needs the real-surface mutation test).

Order: (1) and (2) as small prototypes on the T1 league behind the daemon, each with its own mutation test, before the freeze; the freeze comes after they exist, because a rehearsal of a pipeline without them would pass without proving the viewer experience.

## 4c. Season transition: what the first real rollover found (T1b, T1c, T1d; disposable seeds 970301, 970302, 970303)

The closed-slice seal (rows below the closure must be byte-identical on every later rebuild) was run across a real season rollover for the first time. It refused to replace the journal three times, each time for a different true cause:

1. T1b: the league drops a retired player's card at the league-year turn, so a journal rebuilt after it lost 117 identity names/positions and 48 box-score names inside season 1's closed slice. Fix: the year_close step captures identities (`tools/identity_ledger.py`) and refuses to commit until the capture is verified; every journal rebuild passes the ledger.
2. T1c: with the ledger, only two Ring/staff award rows differed: the recipients' clubs (the ledger held names but not clubs). Fix: the ledger now also records each rostered player's club at year close; past-year honors documents use it.
3. T1d: still 2 award rows differed (staff of the champion club at W97 and W98 were gone after the year-close event, so no ledger could place them). Cause: a published document was being recomputed from a later league. Fix: the journal takes every honors document already published (`store/honors`) exactly as published, and recomputes nothing it already has.

Result on T1d after the third fix: season 1's closed slice is the same 9,734 rows with the same digest at events 47, 48, 49 and 50; the previous season's closed record is required and verified at event 48; the transactions horizon crosses the season boundary (`S001-W98-7post`). Honors W97 (rings) and W98 (tiara, halls, fan entrant) are unchanged after the turn. This is one transition on one seed; it does not prove every later transition (retirements, coach turnover, expansions of a longer league). The 100-season benchmark ledger predates the roster table, so its pre-fix years carry no club for past-year honors.

## 4d. Authority, stories and surfaces after the first review (commits a705cc2, 00f65b9, 2f06287, 5ad1abf)

- **Honors authority.** Only documents named by a committed builds record and matching the sha256 recorded with them are read; an orphan file is ignored, an altered, missing or digest-less committed file stops the builder. Documents are computed in memory and the journal and the release come from the same documents. Fault injection (T1e, disposable seed 970304): crash after the honors write at event 45, alter the orphan, retry 45-47: journal and closed digests, stats and transactions releases, story ids and bytes, honors records equal a clean run. Not yet done: compare W97/W98 recipients, clubs and roles with contemporaneous evidence; check the public honors index before dependent stories.
- **Surfaces.** Statistics, transactions and stories are revealed by the daemon from the committed builds only: a release is public no earlier than its event is on air and every game of events up to it is over; a game without a processed window holds every later release. `check_event_games` refuses a built event whose games differ from the plan. Real-daemon tests cover a failed earlier publication (later files unreachable, catch-up pointers monotone, no duplicates) and future-result mutation (public tree identical until due, then different only in that event's files).
- **Stories.** Format `dfl-public-story` (id, outlet, kind, season, week, headline, text; opaque content-hash id; no claims or internal steps). Generated from the closed slice; a season is closed only if its year close is inside the closure; every committed story must reproduce byte-identically. A story is shown after every game up to its step is over, the transactions surface covers its step and its event is on air; week, season and top lists name only shown stories.
- **Identity ledger.** Per-year digests, roster clubs, conflicts table; the builder accepts a ledger only if it verifies and its years equal the committed year closes. A later rename keeps the earliest public name and is flagged.
- **Open risks.** Stories are regenerated from the closed slice at every event (linear in history per event; unproven beyond a few seasons). Per-event statistics releases are retained. The season check's story rule is independent of the daemon only in runs made after 5ad1abf. The legacy benchmark ledger lacks roster clubs and digests.

## 5. Fault injections for T1 (each with the state it must end in)

1. Publisher process killed mid-release, then restarted: the public tree equals the plan's tree for the current second; no temp file left; nothing from the future.
2. Builder slow or hung past its deadline: the soft gate holds the broadcast, the hard gate stops it; no result appears early; resume releases the held items in order.
3. Disk pressure (a capped scratch volume): the guard trips before a partial write; evidence kept; no deletion of existing evidence.
4. Partial write (truncate a staged file): the manifest check refuses the release; the previous release stays live.
5. Network interruption between the daemon and the host (T2 only; locally an unwritable publication root): publication retries idempotently.
6. Host reboot and restore from backup: the daemon starts from the restored league, the publication cursor matches the public tree, no result before its time.
7. Trade, exile and restart during the run: a player's name, number and past games stay named and unchanged (the ledger and journal agree).
8. A long game and the postseason: the Bowl and delayed honors appear at their release times, not before.
9. Late join and refresh: a viewer opening mid-game sees only released material.
10. Concurrent games: the ticker and standings never run ahead of any one game.

Each is a scripted check that prints PASS or FAIL with the evidence path; failures are kept, never retried silently.

## 6. Rollback

Lightest first: (a) pause the daemon with the guard (`broadcast_run.py pause`), keep everything; (b) release the held item after the cause is fixed; (c) restore the last good public release (publication is by whole-release rename, so rolling back is pointing at the previous release); (d) restore the league and archive from the verified backup pair and resume from its cursor; (e) discard the disposable league and start the rehearsal again from the frozen revision. A public file that has been served cannot be recalled: a spoiler-class trip aborts the run (it is not resumable), as in the earlier rehearsal rules. The permanent league has no rollback beyond its backups, which is why nothing here is run on it.

## 7. Dependencies and order

1. Benchmark finishes (about 50 more seasons, roughly 12 hours of runtime plus restarts). Not a dependency for T1; T1 uses its own small league.
2. Freeze the integration revision and record its identity.
3. T1 league: one disposable league, shortened season, real time; run the matrix; collect evidence in a private folder.
4. Century evaluation on the finished benchmark league (memory, performance, consistency, narrative, publication, replay completeness).
5. Report, ask the owner for T2 only if T1 passes and the remaining questions need real hours.

## 8. Risks

- **Real-time over many hours is untested here**; this workspace restarts. Mitigation: the run must prove resumption; T2 remains the only full test.
- **Lookahead inside a release bucket is accepted by design**; a viewer cannot be promised "zero peeking", only no result before its release second.
- **Names for the permanent league** depend on the identity ledger being taken at each year close of that league's generation; the generation procedure must call it (as the benchmark now does). A league generated without it cannot be repaired afterwards.
- **Post-hoc honors for past years** are only as good as the ledger; without it past staff stay blank.
- **Drift in the scoring environment** (see `LEAGUE_DRIFT_ANALYSIS_2026-12-18.md`) is a league-concept question, not a rehearsal question, but it affects what viewers see over decades.
- **Shared misreadings**: the monitor's oracle and the daemon were written by the same side; an independent reading (ChatGPT's review of the rules) is part of the gate.
- **Compute**: two cores, no GPU, 8 GB; the benchmark and any T1 work compete for them.

## 9. What needs the owner

Nothing for T0 and T1. A T2 host and its cost, the attended window for candidate 5 validation, and any answer to the scoring-environment question are owner decisions; none is requested yet.

## 4e. Honors dependency of stories (development revision, after 92d4108)

Defect found by review: `season._reveal_stories` had no dependency on the served honors documents, so a story could become public (file, list entry, count, direct URL) while the honors part or index it relies on was withheld or damaged.

Change (development branch, not frozen; the T1 run uses 92d4108): reveals may carry `expect_sha256` (the source must still match the digest the builder committed), `requires` (public files that must exist) and `requires_listed` (the public index must list the file). `broadcast._reveals` places a reveal only when its conditions hold, retries on the next call, loops to a fixpoint so dependents follow their parents in one pass, and records refusals in `REFUSED`. Honors parts carry the digest; the honors index requires its own-season parts; a story at or after the Ambassador Bowl's close needs the Rings part, after the year close all four; a story whose part is unscheduled is held. List reveals require the stories they name. Tests: `tests/test_story_honors_dependency.py` (7: view, normal order, digest refusal then repair, damaged store file, index withheld/corrupt/not listing then reverse, missing part, group fall-back).

Limit that remains: `tools/honors_evidence_check.py` shows that published recipients equal the roster of the awarding event in the feed. Roster agreement does not prove kickoff eligibility (that a player was eligible at kickoff of the game); that is covered only by the engine's own eligibility rules and the journal's award-isolation check (0 awards in a wrong year or season), not by an independent check. Any claim beyond roster agreement needs a separate evidence step.

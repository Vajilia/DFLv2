# Integration findings and roadmap to a privately hosted viewing experience (2026-12-16)

Sanitized: no hosts, ids or private evidence. Nothing here was deployed, merged or bought. The league used is the disposable spatial benchmark league (seed 970001, never the viewing league).

## 1. What was run together (not in isolation)

One real league (35 closed seasons, 14,000 games, default spatial engine) was taken through the whole private chain, read-only on the league files:

| Step | Result |
|---|---|
| Journal from the real league (`tools/build_narrative_journal.py`) | 36 s for all 35 seasons (180,701 rows, 26,389 identities); 12 s for 10 seasons |
| Eleven-outlet narrative over all 35 seasons | **63,164 stories** (43,198 recaps, 8,438 weeklies, 7,993 trades, 1,400 calls and 1,400 resolutions, 735 honors), 193 MB archive. 874 s before the fixes below, **197 s after**, byte-identical output |
| Isolation, memory, regeneration suite on a 10-season slice of this league (`tests/test_news_long.py`) | **6 of 6 pass** (177 s), the same result as on the earlier play-level league |
| Public feed export (`tools/export_public_feed.py`) at 37 seasons | 59 files, 1.2 MB, 2.2 s, 325 MB peak memory: does not grow with history |
| Playback export of 20 games from season 30 | 593 KB raw and 162 KB gzipped per game, 0.12 s per game: matches the 25-season measurement |
| Browser on that feed and playback (Chromium): home, standings, history, playoffs, schedule, a season-30 game replay | All render, no script errors; the only failed request was the status file, which this export had switched off |

## 2. Defects and findings

| # | Finding | State |
|---|---|---|
| F1 | **Honors desk crashed on real data.** Real leagues record some Tiara and Tour-ring recipients with no club; the synthetic leagues never did. Fixed (the league desk reports them as "no club on record"; club desks never mention them); regression test `tests/test_news_honors_noclub.py` | Fixed, pushed |
| F2 | **Narrative generation was still superlinear.** The main process decoded every open call again at every game (7 million JSON decodes at 20 seasons). `Archive.memory` now decodes each call once. Output is byte-identical on 20 and 35 seasons; 35 seasons 874 s to 197 s. Remaining growth is mild (about n^1.4); a 100-season generation is expected at roughly 15 minutes | Fixed, pushed; to be measured at 100 |
| F3 | **Replays exported long after the game lose player names** (they show "player 23424"). Playback files took names from the current public rosters only, so a player who had left every roster had no name, and files cannot be re-made from the archive. **Fixed in the exporter (2026-12-16):** `tools/export_playback.py --identities <journal>` names such a player from the public identity record (name and position; the jersey number is unknown), and only from an identity first made public no later than the game's season. 46 of 46 players named on a season-30 game exported at season 40; test in `tests/test_replay_tools.py`. Still required by design: export at publication time, immutable replay bytes inside the backup set, and a time-correct identity check on old games after retirement, trade, exile and restart in the integration rehearsal. | Fixed (exporter), rehearsal check open |
| F4 | **Benchmark harness false positive.** `contaminated` compares the one-minute load average at the start of a season with 0.5, but the average still contains the previous season's own run (about 1.0). Seasons flagged this way had CPU time about 99% of wall time, i.e. were clean | Harness left unchanged during the run (provenance); clean seasons are classified by the CPU-to-wall ratio. Fix after the run |
| F5 | **The cloud environment restarts between sessions and sometimes within one**, which ends background jobs. The benchmark has lost no recorded season to it (each season is committed whole; the database passed `quick_check` after the last restart), but it only advances while a session is active | Mitigation: relaunch from the checkpoint each time. Open question for the owner (compute options B and C in `COMPUTE_OPTIONS_2026-12-10.md`) |

## 3. Dependencies and conflicts still open

* **Baseline validation (candidate 5)** is being run by the owner's other assistant. Nothing in this branch changes the candidate. Gated by it: draft-history recording, ledger changes, anything merged.
* **Franchise artwork and outlet names** are the owner's. All viewer and narrative work runs on temporary assets and placeholder outlet identities; shared functionality is not blocked.
* **Owner decisions:** the Tour and Bowl career-total question is **already decided** (owner decision item 8: four separate groups, regular season by default, optional computed combined view; correction made 2026-12-16 after ChatGPT's review). Still open: where and how the private site is hosted (any purchase needs his explicit authorization).
* **Architecture conflicts found:** (a) immutable playback files versus late export (F3); (b) the season daemon does wire delayed announcements, overruns and dependent reveals (built and tested locally in virtual time and in a real-time smoke test; an earlier paragraph of `docs/BROADCAST_PLAN.md` saying otherwise is now marked superseded), but there has been **no real-time end-to-end rehearsal** on a fresh disposable league, so an unattended whole-season broadcast is not qualified; the plan also accepts whole-play lookahead inside a five-second release bucket, so "zero peeking" must not be claimed; (c) the browser preview built on the older repository uses overall ratings that the public feed forbids, so it was rebuilt, not ported.
* **Draft history is not recorded by the league**, so no draft story can exist yet and none is faked.

## 4. Bottlenecks (measured)

* Generation: about 12 minutes a season (725 s measured, wall time) on one core, steady; one league cannot use the second core. 100 seasons is about 20 hours of continuous running (the earlier "11 minutes, 17 hours" was an estimate from the first clean seasons).
* Storage for 100 seasons (estimate, 25-season trend): archive about 14.5 GB, league file 1 to 1.5 GB, playback 7 GB gzipped (24 GB raw), narrative archive about 0.6 GB, feeds under 1 GB. This machine had about 52 GB free at the last reading, which is a point-in-time reading and not a capacity proof: the remaining growth, the playback copies, broadcast staging and recordings, WAL and temporary files, and a backup plus a restore destination must be budgeted together (to be done at the end of the run, keeping the 15 GB disk and 1.5 GB memory stop guards).
* Backup 7.5 minutes and restore 15 minutes at 3.8 GB; expect about four times that at 15 GB (to be measured at 100 seasons).

## 5. Roadmap

1. **Finish the century benchmark** (running; resumable). Then measure every item the owner listed on the finished league: generation, growth, continuity, statistical consistency, narrative generation, playback export, backup and restore, broadcast publication scalability.
2. **Century narrative validation** on the finished league: the full isolation, regeneration, memory, repetition and premature-disclosure suite.
3. **Integration rehearsal in a fresh isolated league** using the broadcast builder end to end: export playback at game time, publish through the supervisor, watch with two games switching, with names intact.
4. **Resolve baseline validation** (owner's other assistant), then request approval for the gated recording changes (draft history) and revalidate.
5. **Private hosting design** for the owner's decision: options and costs presented before anything is bought; the site is static files behind the existing deployment scripts.
6. **Art integration** when the owner's franchise artwork exists (the asset manifest already has an approval gate and functional fallbacks).
7. **Only after the owner's explicit authorization:** generate the permanent viewing league.
8. **Future objective (not started, by the owner's instruction):** interactive GM mode for Sacramento. Sacramento plays under the same rules as every franchise; the earlier advantage research is archived and not part of the engine.

## 6. Acceptance gates added after the independent review (ChatGPT, 2026-12-16; accepted)

1. **Release identity.** Record separately: candidate SHA, harness SHA, integration SHA, alert manifest, feed and playback contract versions, asset manifest and the tested configuration. Freeze an integration revision before the rehearsal; separate working roots, private stores, publication roots and manifests. Candidate qualification is necessary but not sufficient for an integrated release; passes are not inherited for changed behaviour.
2. **Spoiler protection.** Mutate a future result and require that every earlier release is byte-identical, across every result-bearing surface (feeds, transactions, honors, narrative, history, tickers, identities, indexes, replay URLs, assets, status, network responses), including games in the same release block, overrun schedules and delayed revelations. State the accepted whole-play lookahead inside a release bucket explicitly; any change to it is an owner decision. Private material outside the served root; allowlist, deny by default.
3. **Scheduler and recovery rehearsal** on a fresh disposable league in real time: soft and hard gates, long games, postseason and Bowl, delayed honors, concurrent games, pause and resume, late join and refresh, ticker consistency, publisher death, slow builder, network interruption, partial writes, disk pressure, host reboot and restore; atomic and idempotent publication; desktop and mobile sizes with frame rate and bandwidth. Open evidence: the failing status-file request in the browser run is not a passed release.
4. **Century storage and recovery** budget: archive, league, immutable replays, staging and recordings, narrative, logs, WAL and temp, plus backup and restore destinations; effective memory limit; restore integrity and publication cursor after restore. A same-host copy is not off-host recovery; an off-host drill that needs new resources is an owner decision.
5. **Other gates:** statistical reconciliation by group and publication step; public-only retired-player profile and search checks; narrative N1 to N14 including bias, citations, variety, repetition and isolation at the generator input; asset approval; private-hosting access control (authentication, no public cache or index, no source or archive served); accessibility and browser checks; rollback and monitoring. Only disposable rehearsals; no deployment.
6. **Draft history** recording is authorized after baseline validation (item 8); confirm scope before starting and validate that change separately.

### Progress on the gates (2026-12-16)

* Gate 2, daemon level: `tests/test_season_future_mutation.py` changes a result the broadcast has not reached (a later week's game and release marker; a second game in the current window) and compares the **whole public tree, every byte**, between the two worlds second by second in virtual time. It stays identical until the release time, and a negative control requires the worlds to differ afterwards. Both pass. Limits: the feed contents in that rig are synthetic markers, so content-level isolation of the real feeds, transactions, honors and narrative still rests on the event-by-event construction of releases and the narrative isolation suite; the real-league version belongs in the rehearsal.
* F3, stats side: the same roster-only rule left 90% of player pages and every career leaderboard row without a name at 38 seasons; fixed the same way (`export_stats.py --identities`, 829 of 20,500 unnamed with a journal through season 35). Feed profile and search pages still need the same treatment (owner decision item 8: "retired-player identity limits").
* Public statistics export at 38 seasons, 14,864 games: 78 s, 35,454 files, 269 MB, read-only on the live archive.
* Fixed team attack directions verified on every game in the fixtures (`tests/test_playback_directions.py`); viewer, stagecraft, sprites, broadcast, replay-link, static, honors and home browser suites all pass on this revision.

## Progress note, 2026-12-16 (century evaluation dry run at 41 seasons)

Run with `tools/century_evaluate.py` (read-only, niced, one core, a step per child process) on the disposable benchmark league while the benchmark continued. League-wide quantities only.

| Step | 41 seasons | Notes |
|---|---|---|
| integrity | league and archive `quick_check` ok (51 s) | |
| continuity (`century_check.py`) | 16,716 games, no problems, 9 s | plays per game drifts +2.8 standard errors first to last third (about +0.45 plays); watch at 100 |
| journal build | 57 s, 0.5 GB peak | was 71 s and 4.5 GB; linear 108 MB/season before the streaming fix |
| narrative generation | 380 s, largest process 1.25 GB, 73,438 items from 11 outlets, 225 MB archive | worker memory grows with history, about 3 GB projected at 100 |
| public feed | 2.5 s, 0.36 GB, 1.2 MB | does not grow with history |
| public statistics | 87 s, 0.36 GB (was 3.3 GB), 216 MB | |
| playback sample (40 games spread over the history) | 4 s, 100% of players named, 24 MB (about 600 KB a game) | |

Findings (all fixed on this revision, outputs checked identical where the change was memory only): the journal builder's honors error (every season carried the latest year's awards; see `NARRATIVE_ENGINE.md`), and three memory-growth problems that would have made the 100-season journal, narrative and statistics runs impossible on this 8 GB machine. A chronological check of award years is now part of the evaluation. `tests/test_news_long.py` on a 10-season slice of the corrected journal: 6 of 6 pass. Not yet done: the same on the finished 100-season league, backup and restore at 100 seasons (budget rule in the runbook), the rehearsal gates of section 6.

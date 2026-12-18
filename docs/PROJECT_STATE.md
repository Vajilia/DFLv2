# DFL project state (canonical)

This is the one document that says where the project stands. Other documents are history or reference. Sanitized: no hosts, machine ids, credentials or hashes of private evidence. Updated at the end of each milestone.

## Owner decisions and progress (2026-12-10; branch `docs/owner-decisions-2026-12-10`, not merged, baseline and candidate 5 untouched)

The owner's direction of 2026-12-10 is recorded in `docs/OWNER_DECISIONS_2026-12-10.md` (decisions, narrative criteria N1 to N14, conflicts C1 to C11, work order). Long-term design: `docs/LONG_TERM_ARCHITECTURE.md`. Candidate validation is being run by the owner's other assistant; no new validation evidence has appeared on any remote branch, and nothing here changes the candidate, the harness or the criteria.

| Work item | State | Evidence |
|---|---|---|
| Stats, transactions and stories in the live pipeline (2026-12-18) | **Integrated in the private builder and the daemon; disposable T1 rehearsals only, no freeze yet.** Statistics, transactions (from the verified closed journal) and stories are built per event from the closed slice, committed with the event, and revealed by the daemon only after every game up to the event is over. Honors documents are read only from committed, digest-verified records; identities come from a per-year ledger gate. | Whole-season daemon checks (pauses, publish failures, restart, builder behind) passed with 0 violations on two disposable seeds (970304 old check rules; 970305 with independent public-tree story rules, 1,828 of 1,828 stories seen, 40 of 40 predictions before the next game). Second seed through two season turns with no seal failure. Honors recipients match the awarding event's feed rosters (`tools/honors_evidence_check.py`). Story publication across a hand-over checked (`tools/story_rollover_check.py`). Open: daemon restart inside a season transition, public honors index before dependent stories, narrative regenerated from scratch per event (linear in history), per-event stats retention. See `docs/INTEGRATION_REHEARSAL_DESIGN_2026-12-18.md` section 4d. |
| Century benchmark (2026-12-18) | About 90 of 100 seasons closed (2026-12-18, still running); identity ledger snapshots at each year close from season 48; evaluation runner takes the ledger and reports unnamed share by coverage | `docs/CENTURY_EVALUATION_RUNBOOK.md`, `docs/LEAGUE_DRIFT_ANALYSIS_2026-12-18.md` |
| Factual feeds: box scores, player and career stats, leaders, drives | Done, local only | `tests/test_site_stats.py`, 28 tests. Reconciles 68 of 68 test games (a zero-snap possession is now handled by an explicit rule). Four stat groups kept apart; the combined career view is computed, never stored; default career view is regular season |
| Public journal (append-only, publication-step stamped) | Done, local only | `src/dflsite/journal.py`, `journal_games.py`; `docs/PUBLIC_JOURNAL.md`. Game rows (public box scores) map to steps by kickoff group; postseason and Bowl games raise `UnmappedGame` until their steps are defined with the scheduler |
| Transactions and awards feeds | Done, local only | `src/dflsite/transactions.py`, `awards.py`; `tests/test_site_transactions.py` (16) and `tests/test_site_journal_games.py` (8). The feed is byte-identical from the full journal, a slice file and a journal whose future was altered. Draft history is **not recorded by the league** and is not fabricated; the recording change waits for baseline validation |
| Narrative foundation | Done, local only | `src/dflnews/`, `tests/test_news.py` (32 tests, about 3 minutes), `docs/NARRATIVE_ENGINE.md`: 11 outlets (8 divisional, 2 conference, 1 league); recaps, weekly reviews, calls and their later resolutions with memory across seasons, trades, year-end honors; claims tagged fact, opinion or speculation, facts recomputed from the journal in the tests; append-only content-hashed archive; generator in a separate process fed only a slice file. **Isolation tests pass**: changing a game in the same hard-gate segment, a later trade, or the far future changes nothing already written. Also run over real engine box scores. Outlet names and editorial traits are placeholders for the owner |
| Viewer scheduler and length | Done as pure functions, local only | `src/dflsite/schedule.py`, `tests/test_site_schedule.py` (11), `docs/VIEWER_SCHEDULE_AND_LENGTH.md`. Soft and hard gates, 20-minute minimum, no leakage of unreleased durations. Measured on 24 spatial games: about 6.3 s pacing between plays gives the 25-minute average; a week is about 2.4 h and 19 regular weeks about 46 h before any required activities |
| Asset architecture | Done as data and pure functions, local only | `src/dflsite/assets.py`, `tests/test_site_assets.py` (14), `docs/VIEWER_ASSET_ARCHITECTURE.md`. Closed manifest schema with an owner-approval gate, functional fallbacks, appearance independent of uniform, fixed attack direction. No renderer yet |
| Sacramento scouting study | Stage 1 running (pre-registered, aggregates only, not looked at) | Branch `experiment/sacramento-scouting-2026-12-09`. The owner's calibration targets (win percentage 50 to 60, title chance about 7 percent, exile frequency below the league average) must be added as an addendum, kept distinct from the original criteria |
| Viewer front end (renderer, animation, scoreboard, tickers, fullscreen) | Not started | Needs a front end; the data-side pieces above exist |
| Benchmarks (storage, generation time, 100-season extrapolation) | Not started | Needed before any storage purchase; no purchase without the owner's authorization |

Known stale text: `docs/RECORDS_VERIFICATION_M2.md` still says awards are forbidden by the feed spec; `docs/VIEWER_ARCHITECTURE_PLAN.md` and `docs/NARRATIVE_LAYER_PROPOSAL.md` predate the decisions (the narrative option is now the approved modified Option B).

## Reconciliation and local re-verification (2026-12-09; complete, no VM, no code change)

A new session reconciled the owner's handoff references against GitHub and re-ran the CI steps locally from a clean checkout (Python 3.13, 2 CPUs, running as root, full history). Nothing outside this document was changed.

* **References checked.** The repository has 42 branches. `fix/vtest-stale-run-state-2026-12-02` is the newest of them (all others last changed on or before 2026-11-22). The prepared checkout `c0ea1df` and candidate 5 `512dd1e` are both ancestors of its head `fcc0d35`; the only change from `c0ea1df` to `fcc0d35` is this file. `main` is outdated (Edition 8.7, 2026-10-22) and is not the working line. `pin-check`: OK (the code under test is the pinned tree).
* **Results on `fcc0d35` (local, one run each, same commands as CI).**
  * Unit and property tests (`python3 -I -m unittest discover -s tests`): **1,966 tests, OK, 4 skipped** (6,473 s). CI reports 93 skipped because it is not root; this run was root with a full-history clone, so far fewer tests were skipped. Midway through this run the local clone was accidentally made shallow (a shallow fetch of all branch tips by the session, not a project fault), so the eight test files that read git history were re-run alone on a restored full-history clone: `test_ci_config`, `test_rehearsal_package`, `test_site_only_deploy`, `test_site_deploy`, `test_vtest`, `test_vtest_install`, `test_vtest_lifecycle`, `test_vtest_v0` all OK (one skip in `test_site_deploy`), and `pin-check` OK on the pushed head.
  * Specification hash and Season 1 tables (`tools/validate.py data/season1 --doc docs/spec/DFL_Design_Document_Ed8.61.md`): 75 passed, 0 failed; document hash matches the stamp.
  * 30-season run (placeholder resolver, seed 1): 0 validator failures.
  * Ledger soak (3 league years, seed 1): PASS, 0 legal-move failures, 0 forfeits, final digest `4de4c35d…7d5a`.
  * Full-league soak (3 league years, seed 1, real calendar and engine): PASS, 0 legal-move failures, 0 forfeits, final digest `a1c60d85…1639` (2,013 s).
  * Restart recovery (1 year, 4 kills, play level): PASS; journal, final-state and archive digests identical for uninterrupted, resumed and restored runs.
  * Spatial engine smoke (20 games, seed 1): completed; five band misses (`ypc`, `ot_rate`, `tie_rate`, `home_win`, `margin_sd`) in a 20-game sample. CI treats these as informational; this is not a calibration result, and the full calibration is still run by hand.
* **Unchanged by this session.** Candidate, pin, engine, criteria, alerts, production, the Sacramento features (deferred, unmerged), any VM or purchase. `m1-q1` stays FAILED. Every earlier validation row in this document still stands as written.
* **Not run.** Anything on a real machine (V0 to V5 on candidate 5 under the corrected harness), the 100-year hand soaks and the full spatial calibration.
* **Next actionable step.** Nothing remaining in the prepared scope can be advanced without the owner. It waits on (1) the owner's separate purchase authorization for one disposable validation VM (limits as in the handoff below; the provisioning session buys it) and (2) the owner's decision whether the Milestone 2 work package (below) is now authorized. **Update 2026-12-09: authorized** (see the Milestone 2 progress section); the VM is authorized too, and the handoff packet `docs/VALIDATION_HANDOFF_M2_2026-12-09.md` waits for the owner to relay it to the provisioning session.

## Milestone 2 progress (2026-12-09, branch `feature/milestone-2-feeds-2026-12-09`, not merged, baseline untouched)

Authorized by the owner on 2026-12-09: factual feeds for box scores, player and career statistics, leaderboards, drive summaries, comparisons, draft history, transactions, awards; profile and search integration. No invented statistics, no hidden information. The narrative layer needs the owner's approval of architecture, scope and criteria before any substantive behavior.

| Item | State | Evidence |
|---|---|---|
| Stats library `src/dflsite/stats.py`, exporter `tools/export_stats.py`, format `docs/PUBLIC_STATS_FORMAT.md` | **Completed and tested locally** (not deployed, not run on a real machine) | `tests/test_site_stats.py`: 24 tests pass (reconciliation, allowlist and hidden-word net, determinism, immutability, gating by published events, stat groups, read-only archive). Run on two generated leagues (44 play-engine and 24 spatial games): scoring, yards and plays reconcile in 68 of 68 games, drives in 67 of 68 (the one left is withheld). Derived touchdown, extra-point and interception counts equal the engine's recorded counts for every player where both exist. Full run: about 0.7 s, 5 MB per league |
| Assisted tackles | Fixed during testing | `ast` was a recorded key the first version left out, so players whose only stat was an assisted tackle were dropped; regression test added |
| Transactions | **Proposed, not implemented** | Data exists in the ledger event log (not in the archive); needs an additive feed file and hidden-data tests |
| Awards | **Proposed, not implemented** | Only Tiaras, rings and halls exist; the feed spec forbids exporting them until a rule for committed past results is added |
| Draft history | **Not recorded by the league** | Needs a recording change to the engine or ledger, which is a baseline change needing the owner's approval and revalidation |
| Profile and search integration | **Not done; found a conflict** | Preview is `site/template.html` in `Vajilia/DFL`. It uses overall rating (`ovr`), traits and salary, including an overall filter and sort. The DFLv2 feed forbids overall, so the preview must be rebuilt on the public feed, not ported. Stats files are keyed to the feed's ids and abbreviations |
| Narrative layer proposal | **Written, awaiting owner approval; nothing implemented** | `docs/NARRATIVE_LAYER_PROPOSAL.md`: three options, recommended option A, architecture, scope, ten measurable criteria |
| Open owner decision | Whether Tour and Bowl games count toward career totals | The format publishes groups separately so either is possible |

## Backlog progress (2026-12-09)

| Item | State | Evidence |
|---|---|---|
| Sacramento scouting advantage | **Experiment built and pre-registered; stage-1 run started, no results yet** | Branch `experiment/sacramento-scouting-2026-12-09` (from candidate 5, not merged, default behavior unchanged). Opt-in factor on one club's player-evaluation error; 3 tests pass; pre-registration with arms, seeds, horizon and decision criteria in `docs/SCOUTING_STUDY_PREREGISTRATION.md` on that branch. A 4-league plumbing pilot (not evidence) ran. Aggregate-only reporting. Nothing adopted; needs the owner's approval |
| Viewer and broadcast (Issue #1) | **Plan written; not started** | `docs/VIEWER_ARCHITECTURE_PLAN.md`: four owner decisions needed first, including a conflict between variable game length and the existing fixed-slot design |
| Issue #2 (Calibrate a persistent Sacramento scouting advantage) | Is the Sacramento study above | |

Details: `docs/RECORDS_VERIFICATION_M2.md`. Not run: any real-machine validation of this branch; full regression suite (about 108 minutes) on this branch.

## Final local preparation check (2026-12-02; complete, no VM)

Requested after the evidence review; the owner accepted the diagnosis. **`m1-q1` stays FAILED.** Checkout for the next session: **`c0ea1dfa72adb2cf3e131bc766fbb5717b61e538`** (branch `fix/vtest-stale-run-state-2026-12-02`; later commits are docs only). CI on exactly that revision: run 46859091631 (https://github.com/Vajilia/DFLv2/actions/runs/46859091631) passed, every step (unit and property tests, specification hash, 30-season run, soaks, restart recovery, spatial smoke).

* **Corrected order.** Smoke (`m2-v5-smoke`) → `archive` → export and checksum-verify → `stop-helpers --yes` → `teardown --yes` → `install` → `install-alerts` → `preflight` → `run --stages V0,V1 --run-id m2-q1` as one invocation → the rest of Phase B. Run ids use `m2-` so `m1-q1` is never reused.
* **Fresh clock after reinstall: verified locally.** Fixture build leaves no clock; the first daemon `run` creates it at 0; removing the root and rebuilding leaves none again. `install` starts nothing and `install-alerts` starts only the poll timer, so nothing advances the clock before V0. Expected V1 publish position in `run --stages V0,V1` is about 75 s against a window start of 200 s (margin about 125 s). V1 now also refuses to start if the clock plus its 60 s baseline would reach the window.
* **Stage-transition audit (logs, counters, latches, clocks, retained evidence).** V0 starts the clock only; V3, V4 and V5 already compare against snapshots taken at their start (V5 baselines incident ids and the sink offset per scenario). One more demonstrated defect: **V2a** picked the last `trip-…-memory_high` folder in the whole evidence folder, so a folder left by the smoke or an earlier stage could be read as V2a's own. It now snapshots the folder before the load and takes only the newest new one (`new_trip_evidence_dir`). Nothing else changed; no speculative edits. Tests first (red `7a5f3d0`, then green `c0ea1df`).
* **Smoke archives survive reinstall.** `teardown --yes` keeps the evidence and export folders and the alert state; it removes the state folder, so the per-archive records there go. A later `teardown --include-evidence` then refuses, which is a protective refusal, not data loss. Export and verify every archive before reinstalling anyway.
* **Suites run:** every `test_vtest*`, `test_alert_release_config`, `test_replay_tools`, harness selftest, `pin-check` (code under test is the pinned tree). `affected` still names V0 to V5: no earlier pass carries over.
* **Remaining real-system limits.** The reinstall path has not run after a real run; V1's publication phase has no valid result for candidate 5 yet; V2 to V5 qualifying have not run on candidate 5; one 1-vCPU machine; the V1 margin is an estimate from the local simulation, not a measurement.
* **Not touched:** candidate and pin, engine, criteria, production, Sacramento (deferred, unmerged), any VM or purchase.

## Evidence review of the first candidate-5 session (2026-12-02)

Record: `docs/V1_STALE_STATE_REVIEW_2026-12-02.md`. The 2026-11-22/23 session (one VM, destroyed) ran candidate 5 with harness `ee7bd7e966dc3309c30b8437484c162f39fcc1d3`: **V5 smoke passed** (non-qualifying), **qualifying V0 passed**, **V1 failed**, V2 onward did not run. Both archives were verified (checksums equal the machine's records; every manifest item re-hashed; `complete: true`). Those results are historical and stay as recorded; **`m1-q1` stays FAILED**.

* **Diagnosis.** The `memory_high` record V1 failed on was written at 04:51:53 UTC by the monitor during the V5 smoke's `monitor_exit2` scenario, which injects it on purpose (immutable guard folder plus an anonymous-memory load); V1 began 50 minutes later. V1 read the monitor's whole log since install, so it counted a record from outside its window. The same smoke left the broadcast clock running (3046 s at V1, first window 200 to 878 s), so V1's publication phase could not be judged (`V1.publish.deadline` invalid). V1's own window shows no latch, no violation and healthy cache-stress checks: **no candidate defect is shown, and V1 is still not a pass** (publication phase unjudged).
* **Harness correction (pushed; full GitHub CI on the code revision `a78fc08`, run 46841522511: every step passed, 1,958 tests, OK, 93 skipped as environment-dependent, as before; later commits are docs only; relevant local suites all pass: every `test_vtest*`, `test_alert_release_config`, `test_replay_tools`, harness selftest).** V1 now judges only monitor-log lines written since it began (earlier violations listed in an info row, never dropped; a violation in the window still fails) and records `V1.clock_fresh` invalid at once if the clock is already past the first window. Tests first (`tests/test_vtest_stale_state.py`, red then green). Criteria, thresholds, candidate, pin and `affected` are unchanged; `affected --recorded ee7bd7e…` still names V0 to V5, so no earlier pass carries over (including this session's V0 and smoke).
* **Run order.** After a smoke, the install must be made again before the qualifying runs (archive and export first, then `teardown --yes`, `install`, `install-alerts`), or run qualifying stages before the smoke. The reinstall path is documented but was not exercised after a run.
* **Remaining uncertainty.** V1's publication phase has no valid result for candidate 5; V2 to V5 qualifying have not run; the reinstall path is untested after a run; one machine only.
* **Not touched:** candidate (`512dd1e`) and its pin, engine, criteria, production, the Sacramento features (deferred, unmerged), any VM purchase.

## Candidate 5 package (2026-11-22, authorized 08:17 PST; complete)

Candidate 4 (`205f891`) plus the two confirmed baseline engine fixes, as **candidate 5 (`512dd1e`)**, pinned on a preparation lineage. Work record: `docs/BASELINE_DEFECTS_2026-11-22.md`; history: `docs/CANDIDATE_HISTORY.md`. The Sacramento cap and upgrade-policy features are **deferred, not rejected**, unmerged and not in candidate 5 (branch `feature/sacramento-cap-2026-11-22`). Nothing has been run under systemd for candidate 5. Nothing in candidate 4's validation record is a result for candidate 5.

* **Fixes.** (1) Founding Day: a drawn rookie round is lowered only as far as needed for the club to complete **all** of its 53 roster and 16 squad signings within the cap (the ledger's own cap number with the signings still to come, top-N rule included); the contract is always an ordinary scale contract of some round. (2) Free agency no longer ends a club's whole period when one drawn position has no candidate; the existing roster, budget, ceiling and 40-pass limits are unchanged and the loop is bounded.
* **Frequencies and compatibility are sample results.** The founding failure was seen on 1 of 60 screened test seeds (7771400-7771459); one in 60 is too few to estimate a true rate. Founding digests of the 59 screened seeds that founded on `4a1f26e` are identical on the candidate (the failing seed now founds). That is a check on specified seeds, not a proof for every seed. The free-agency fix changes league evolution after the first free agency (a sample observation).
* **Not changed:** signings below an incumbent (investigated; judged not a defect), scouting accuracy, negotiation rules, camp limits, game outcomes, the pin gate, `pin-check`, acceptance criteria, `tools/vtest` logic, `alerts`.
* **Derived values, updated through their mechanisms (not papered over):** `tools/vtest/PIN` (new candidate, owner's instruction of 2026-11-22 08:17 PST) and its approval test; the engine code fingerprint constant in `tests/test_replay_tools.py` (the deployed release's `efaa7167...9973` is kept there as a record, the candidate's `059667d2...745b` is asserted). `alerts/RELEASE_MANIFEST.json` is not derived from the engine and still matches (`release_config.py manifest`).
* **Production implication (note only; production not touched).** The engine fingerprint is no longer the deployed release's, so a league written by the deployed engine is refused by candidate 5 until carried over with `persist.upgrade` (`league_store.py upgrade OLD NEW --run-originating-code --archive ARCHIVE_COPY`, `docs/DEV_LEAGUE_RUNBOOK.md`). Deploying candidate 5 to production is a separate decision, not part of this package.
* **Checks run (final code revision `512dd1e`, tree `1fbbfeb`).** New `tests/test_baseline_defects.py`: 9 tests, red on `4a1f26e`, green on the fix (worst case: every founding draw forced to round 1 still founds all 48 clubs at 53 + 16 within the cap; lowered rounds are exact scale contracts; free-agency limits with the empty position always drawn first). Full local run, every test file one at a time (118 files, about 1,900 tests): all pass; skipped explicitly: three real-engine tests (`test_backup_resume_real`, `test_supervisor_real`, `test_multiseason_engine`, they need a finished first-season root that is not present) and one case in `test_site_deploy` (needs root or a clean tree). `tools/validate.py`: 75 passed, 0 failed. `pin-check`: OK. The other CI steps (30-season run, soaks, restore soak, spatial smoke) were run by GitHub CI only, not locally (two CPUs shared with the test run). The four pin-gate tests pass after the pin and fingerprint updates. **Full GitHub CI on the final code revision (`1fbbfeb`, run 45047973151): every step passed** (1,949 tests, OK, 93 skipped as environment-dependent: for example the real-engine tests that need a finished first-season root and the tests that need root; unit and property tests, specification hash, 30-season run, ledger and full-league soaks, restore soak and spatial smoke). Later commits on the branch are docs only. The candidate branch `integration/launch-candidate-5-2026-11-22` run fails exactly one test, `test_the_code_under_test_has_not_changed_since_the_pin`, because that branch still carries candidate 4's pin (a commit cannot contain its own hash); the pin lives on the preparation branch, whose run is the gate.

## Real-system execution handoff (refreshed 2026-11-22 for candidate 5)

For the provisioning session. Everything is prepared; this session buys nothing and creates no machine. Code under test: candidate 5 `512dd1e`. Run from the head of `prep/candidate-5-2026-11-22` (see Revisions). Limits unchanged from the owner's correction of 01:17 PST: one new machine, spend ceiling $2, no snapshots or backups, testing stops at T0+8 h, verified export and destruction by T0+9 h, evidence by private SSH/SCP, one use, production untouched, no credentials entered by this session. The plan below is the one to follow; its S0 checkout now names the preparation branch head. Every old pass is void for candidate 5, so a Phase A pass is the first evidence for it.

**Superseded in part (2026-12-02): see the evidence review above.** The harness now has a correction, and between the smoke and the qualifying runs the install is made again (Phase B, step B0). **Recommended next action:** the owner gives a separate purchase authorization for one new disposable VM (same limits: $2, testing stops at T0+8 h, verified export and destruction by T0+9 h, one use), and the provisioning session repeats the plan below from the corrected harness revision (Revisions), with step B0 added.

## Milestone 1 clock

| | |
|---|---|
| Authorized | 2026-11-22 01:06 PST (09:06:56Z), by the owner's Milestone 1 instruction |
| Allowance | 12 hours of active agent work, CI waiting excluded |
| Used at last update (2026-11-22 09:20Z) | about 0.3 h (wall-clock since the start; no VM time) |
| Remaining | about 11.7 h. Milestone 1 stops here by instruction; Milestone 2 is not authorized |

## Revisions and release configuration

| Part | Value |
|---|---|
| Candidate (code under test) | `512dd1eedc62d013f184377b81b198f53224e7ee` (candidate 5, pinned in `tools/vtest/PIN`), branch `integration/launch-candidate-5-2026-11-22`. Candidate 4 `205f891` stays recorded in `docs/CANDIDATE_HISTORY.md`, unchanged |
| Harness | **Corrected 2026-12-02:** code revision `c0ea1dfa72adb2cf3e131bc766fbb5717b61e538` on branch `fix/vtest-stale-run-state-2026-12-02` (descends from `prep/candidate-5-2026-11-22`, so candidate 5 is its ancestor; docs-only commits after it are equally valid; run `pin-check` first). It changes only `tools/vtest/evaluate.py`, `tools/vtest/stage_v1.py`, `tools/vtest/stage_v2.py` and adds a test file (`a78fc08` was the first correction; `c0ea1df` adds the two changes from the final preparation check). The previous revision `ee7bd7e966dc3309c30b8437484c162f39fcc1d3` ran the 2026-11-22/23 session (its results are historical). Earlier logic revision `5a97dad` |
| Alert package | `alerts/RELEASE_MANIFEST.json` (git blob `1c0920b6d9637a69c6f4ffb9506437f4da68cfec`), unchanged and matching |
| Production | untouched. Not accessed in Milestone 1 |

`vtest.py affected --recorded 5a97dad` names **V0 to V5** for repeat (the pin moved, so every stage is affected) and `--recorded 9bc3197` does too. One new, complete run under this single release configuration (candidate 5, this harness, this alert package) is needed; old passes do not carry over.

## Validation results (candidate 5 rows are from the 2026-11-22/23 session; the rows before them are candidate 4 or earlier)

| Check | Status | Notes |
|---|---|---|
| V0-V3 qualifying (harness `9bc3197`, without the alert package) | PASSED, historical | Superseded by the release configuration above |
| V4 qualifying | **FAILED** (q3b), stays failed | Smoke-5 passed but is non-qualifying |
| V4 reboot checks (q4-clean, q5-capture, q5-hard) | **NOT RUN** | |
| V5 smoke, harness `aef65af` (2026-11-16/17) | **FAILED**, stays failed | Latch attribution not preserved |
| V5 smoke, harness `aaddb43` (2026-11-19) | **FAILED**, stays failed | Evidence collection fault (journal query); fixed in `5a97dad` |
| V5 smoke on candidate 5, harness `ee7bd7e` (`m1-v5-smoke`) | **PASSED** (non-qualifying), archive verified complete | Harness since changed: does not carry over under `affected` |
| Qualifying V0 on candidate 5, harness `ee7bd7e` (`m1-q1`) | **PASSED** | Same |
| Qualifying V1 on candidate 5, harness `ee7bd7e` (`m1-q1`) | **FAILED**, stays failed | Stale monitor-log record from the smoke and a clock left running by it; no candidate defect shown; publication phase unjudged. `docs/V1_STALE_STATE_REVIEW_2026-12-02.md` |
| V2, V3, V4 (incl. reboot checks), qualifying V5 on candidate 5 | **NOT RUN** | The run stopped at V1 |
| Any complete run under the full release configuration | **NOT RUN** | |

Evidence is private and never in GitHub. Raw archives for the failed runs are held by the owner's private export route; the sanitized records are `docs/V5_LATCH_ATTRIBUTION_2026-11-17.md` and `docs/LAUNCH_ROADMAP_EVIDENCE.md`.

## What is proven and what is not

Proven by tests and CI (not by a real system): the V5 evidence collector no longer sends journal wildcards, tells a failed query from an empty one, and cannot report a pass with missing attribution; mutation checks done.
Proven on real systems, historically: V0-V3 qualifying (see above) and the evidence export path.
Not proven: that the candidate with the alert package passes V4 and V5 on a real machine; reboot and hard-reset survival of the V4 state; the daemon's own stale-heartbeat trip preserved and attributed on a real host; V5's other three hold scenarios (never reached in the last real run); that `journalctl -u <instance>` returns instance entries as the sandbox reproduction assumes (earlier real runs agree, the sandbox cannot show it).

## The one blocker

The purchase of a validation machine is made by the provisioning session (ChatGPT, through its DigitalOcean connection), not by this session, and each machine needs the owner's own purchase authorization (the 2026-11-22 15:34 PST authorization was for one machine, one use, now spent). Everything else is prepared. The limits below were corrected by the owner on 2026-11-22 01:17 PST.

## Validation plan (re-read against the actual CLI, preflight and stage code on 2026-11-22)

**Machine.** One new disposable machine, 1 vCPU, 1 GiB, Ubuntu 24.04, ext4, swap off, at least 5 GiB free disk (preflight: root, marker file, no production paths or units, systemd 243 or later as PID 1, cgroup v2 read-write with the memory controller, swap off, kernel 5.4 or later (5.19 for the reclaim probes), `/usr/bin/python3` 3.8 or later, `setpriv` and `strace` (hard), `chattr` and `lsattr` (V4 needs them), user `dfl-vtest`). Packages: `git python3 strace util-linux e2fsprogs`. Nothing else is installed. The repository is public; the machine clones `https://github.com/Vajilia/DFLv2`.

**Clock (settled).** All times count from the provider's `created_at` for the machine (T0). All testing stops at **T0+8 h**. Verified export and destruction finish by **T0+9 h**. Before each stage or run, start it only if `now + estimate x 1.25` is at or before T0+8 h (estimates below). If a stage is still running at T0+8 h, stop the runner (`stop-helpers`), archive what exists, mark that stage INCOMPLETE (no verdict) and go to export. No extension, no replacement machine.

**Evidence route (settled): private SSH/SCP to the Chromebook; no Spaces key.** The machine holds no credential. The Chromebook (or ChatGPT's Desktop Commander session on it) pulls each archive over SSH as root with `scp root@<vm>:/srv/dfl-vtest/export/evidence-<run>.tar.gz <dir>/` and computes `sha256sum` itself. The check is against the digest `vtest.py archive` printed on the machine (taken from a separate `sha256sum` on the machine) and the digest in `/srv/dfl-vtest/state/archive-<run>.json`. The Chromebook then reads `EVIDENCE_MANIFEST.json` out of the archive and requires `"complete": true`. An archive counts as exported only after both checks. Only if SSH/SCP proves unavailable does the Spaces tool (`tools/vtest/export_evidence.py`, bucket-scoped key, hidden prompt) become the fallback. Archives stay private; nothing is committed.

**Run ids** use the prefix `m2-` for the next session so they cannot be confused with the historical `q3b`, `smoke-5` or the first candidate-5 session's `m1-` ids (`m1-q1` is a FAILED record and must never be reused or overwritten). The reboot stages do not depend on a particular id.

**S0 setup (about 35 min).**
```
sudo touch /etc/dfl-vtest-disposable
sudo apt-get install -y git python3 strace util-linux e2fsprogs
sudo useradd --system --user-group --no-create-home --shell /usr/sbin/nologin dfl-vtest
git clone https://github.com/Vajilia/DFLv2 && cd DFLv2
git checkout c0ea1dfa72adb2cf3e131bc766fbb5717b61e538   # final prepared harness (branch fix/vtest-stale-run-state-2026-12-02; a docs-only head is equally valid); candidate 5 is its ancestor
python3 tools/vtest/vtest.py pin-check            # must pass
sudo python3 tools/vtest/vtest.py preflight       # must end READY
sudo python3 tools/vtest/vtest.py plan
sudo python3 tools/vtest/vtest.py install         # starts nothing
sudo python3 tools/vtest/vtest.py install-alerts  # checks alerts/RELEASE_MANIFEST.json before writing; records effective settings
```
(`git rev-parse HEAD` must print the SHA above, or a later docs-only commit of that branch; `pin-check` must pass.) Read `STATE/alerts_install.json` and the effective settings before running anything.

**Phase A: narrow V5 smoke (non-qualifying).** `sudo python3 tools/vtest/vtest.py run --stages V5 --smoke --run-id m2-v5-smoke` (about 0.9 h), then `archive --run-id m2-v5-smoke` (exit 0 required), export and verify. Pass means the stage passes, the manifest says `complete: true`, and these exist in the archive: `V5/attribution_{monitor_stopped,daemon_start_limit,monitor_exit2,delivery_failure}.json`, `V5/alert_sandbox.json`, `V5/alert_journal_timestamped.txt`, `V5/alert_journal_status.json`, `V5/alert_journal.txt`. Any failure, missing item or exit other than 0: export, destroy, stop for review.

**Step B0 (added 2026-12-02; checked locally 2026-12-02): make the install again before any qualifying run.** After Phase A's archive is verified and exported: `sudo python3 tools/vtest/vtest.py stop-helpers --yes`, `sudo python3 tools/vtest/vtest.py teardown --yes` (keeps the evidence and export folders), then `sudo python3 tools/vtest/vtest.py install`, `sudo python3 tools/vtest/vtest.py install-alerts`, `sudo python3 tools/vtest/vtest.py preflight`. This gives V1 a fresh broadcast clock and monitor log (the first session's V1 failed because the smoke's state was still there). **Then run V0 and V1 in one invocation straight away (`m2-q1`); start the daemon, a sampler or any other stage in between and the clock is spent.** Not exercised after a run on a real machine; if it fails, stop, export and destroy.

**Phase B: only if Phase A passed and the next stage fits before T0+8 h.** Order matters: the reboot checks must follow `m2-q3` immediately (V5 and every stage's baseline release any latch, which would destroy the state the reboot is judged against). The poll timer is started, not enabled, so `install-alerts` is run again before the final V5 only, not between the reboot stages.

| Run | Command (all `sudo python3 tools/vtest/vtest.py ...`) | Estimate |
|---|---|---|
| m2-q1 | `run --stages V0,V1 --run-id m2-q1`, then archive, export | 66 min + export |
| m2-q2 | `run --stages V2,V3 --run-id m2-q2`, archive, export | 42 min + export |
| m2-q3 | `run --stages V4 --run-id m2-q3`, archive, export (before the reboot) | 36 min + export |
| m2-q4-clean | `sudo reboot`; start nothing; `run --stages V4 --after-reboot --run-id m2-q4-clean`, archive, export | about 15 min |
| m2-q5-capture | `run --stages V4 --capture-reboot-state --run-id m2-q5-capture` (units running and held) | about 20 min with q5-hard |
| m2-q5-hard | provider hard reset (or `echo b > /proc/sysrq-trigger`); start nothing; `run --stages V4 --after-hard-reset --run-id m2-q5-hard`, archive, export | |
| m2-q6 | `install-alerts` again, then `run --stages V5 --run-id m2-q6`, archive, export | 54 min + export |

Each export is about 10 min. Expected timeline with nothing failing: Phase A ends near T0+1:40, Phase B near T0+6:40, leaving about 1 h 20 min before the testing cutoff. After the last export is verified, destroy only this machine. If a run reports `DO NOT CLEAN UP THE HOST` (archive exit 3), export what exists anyway, then destroy; execution ends for review. Failed runs are not retried on the same machine.

**Stops.** The first failed or incomplete stage ends the session after export and destruction. A candidate or alert-release change is never made in the session. Production is not touched; no machine other than the new one is touched.

## Execution authorization (as corrected by the owner, 2026-11-22 01:17 PST)

One new machine as above, created by the provisioning session; spend ceiling $2, no snapshots or backups (the machine costs about a cent an hour); testing cutoff T0+8 h; verified export and destruction by T0+9 h; evidence by private SSH/SCP to the Chromebook; one use.

## Public feeds: inventory (corrected by the owner, 2026-11-22 01:17 PST)

Classification is from the repository's documents and code plus the owner's correction. Nothing was re-checked on the live site (no production access); the last read-only observation of the preview is recorded as 2026-11-06/11-11 at league event 188.

**Already published by the exporter and specified (format v1):**
- `feed/latest.json`, release manifest, season, calendar, notices, teams, schedule, standings, playoffs, history, venues, rules, 48 rosters (`docs/PUBLIC_FEED_FORMAT.md`)
- `status.json` (`dfl-feed-status`), `playback/index.json` and per-game playback files (`docs/PUBLIC_PLAYBACK_FORMAT.md`)
- Broadcast: `clock.json`, `schedule.json`, `live/<game>/…`, `replays/index.json`, and `honors/index.json` (empty until the Bowl ceremony) (`docs/BROADCAST_FRONTEND_CONTRACT.md`)

**Already exist in the separate website preview (not in this repository):** basic player profiles and team/player search, built from the published roster facts. Career statistics and integration of this work into the main repository are separate, still-open work.

**Derivable from existing records (exporter work, no engine change):**
- Box scores, team game stats, per-player box lines, injuries, penalties, from the game archive (`docs/ARCHIVE.md`)
- Season summaries and standings history, from the archive and history
- Career statistics, season leaderboards and the stats side of player pages, by aggregating the per-player box lines

**Requires new engine or data work, or an owner decision:**
- Analytics (EPA-based scores) and Hall of Fame pages beyond the honors feed: engine recording and definitions were built in Edition 8.30 (`docs/ANALYTICS_AND_HALL.md`); a public contract does not exist yet
- Draft, transactions and awards pages: whether the engine records enough to publish is **unverified**; check first in Milestone 2
- Bounded narrative coverage (in the agreed project scope): nothing exists yet; new work, to be defined with measurable completion criteria before implementation
- Team and player photos or logos: assets, not feeds

## Scope: initial limited release versus project completion

**Initial limited release (recommended first launch).** Schedule and results; live and replay broadcast; standings and playoffs; clubs and rosters; the player profiles and team/player search already built in the preview (integrated into the main repository); history; notices and status; honors at the Bowl. The existing site preview stays the visual direction. These exist and need integration and validation, not invention.

**Project completion (agreed scope, after the initial release).** Everything above plus: career statistics, leaderboards and box-score pages (exporter work); analytics and Hall pages; draft, transactions and awards where the engine supports them; bounded narrative coverage; photos and logos. Completion is not claimed until each item meets stated criteria.

Not in scope for either: changing league rules, canon or the viewer experience.

## Milestone 2 work package (authorized 2026-12-09; progress above)

Limits: 12 hours of active agent work; at most one new validation machine under its own separate authorization; production untouched; criteria defined before implementation.
1. Separate-machine recovery drill and multi-season continuity run on a disposable machine, using the existing bucket-scoped recovery route (requires its own spend authorization).
2. Written factual feed contracts for box scores, career statistics, leaderboards and player-page statistics, derived from the archive, with fixture tests (no engine change); verify the draft/transactions/awards question from records; plan the integration of the preview's profiles and search into the main repository.
3. Bounded narrative layer: first define measurable completion criteria for the owner to approve, then implement only against them.
Completion: each item passes its stated criteria with evidence, or is reported as not met.

## Rules in force

Failed runs stay failed. Candidate, `tools/vtest/PIN` and acceptance criteria are not changed without the owner. Evidence stays private. Production is never touched by disposable-host testing.


## Owner update (2026-12-10, second message)

| Item | Status |
|---|---|
| Sacramento stage 2 | Authorized. Restarted from zero (no completed runs; the machine had restarted). Seeds 930001-930048, arms 1.0 and 0.5, resumable. Not yet complete. |
| Sacramento reporting | Spoiler-free from now on: five qualitative answers only. Report tool changed accordingly; detail restricted. Branch `experiment/sacramento-scouting-2026-12-09`. |
| Multiseason benchmarks (1, 3, 10, 25 seasons) | Authorized, not started; the two available cores are in use by stage 2. |
| Everything else | Unchanged. See `docs/OWNER_DECISIONS_2026-12-10.md` addendum. |

## Owner update (2026-12-10, third message)

| Item | Status |
|---|---|
| Private storage of Sacramento detail | **Done in the workspace** (outside the repository, permissions restricted, hash manifest committed on the experiment branch). Durability beyond the workspace is an open owner decision (options C and E in `docs/COMPUTE_OPTIONS_2026-12-10.md`). |
| Resumable runner `tools/jobrunner.py` | Tested (7 tests); used by Stage 2; copied here for benchmarks. |
| Sacramento Stage 2 | Running on the runner; not complete. Stage 1 conclusion: inconclusive. |
| Benchmarks (1, 3, 10, 25 seasons) | Not started; will take the runner's lease so nothing competes. |
| Compute options | Presented; nothing purchased. |

## Owner update (2026-12-10, fourth message)

| Item | Status |
|---|---|
| Option C (owner's computer) | Approved with conditions. Procedure and environment checker written (`docs/RUN_ON_OWNER_COMPUTER.md`, `tools/check_environment.py` on the experiment branch). **Blocked on the owner connecting a folder**; nothing verified on his machine yet. |
| Within-league correlation | Handled: league-level intervals, dependence diagnostics (weak in Stage 1), tests. Stage 1 verdicts unchanged. |
| Stage 2 | Running on the resumable runner; not complete. |

## Owner update (2026-12-10, fifth message) and roadmap order

| Item | Status |
|---|---|
| Title target 5-9% | Recorded and pushed before Stage 2 was examined. |
| Scouting Stage 2 | Running on the resumable runner (small fraction done; hours remain). Resumes with one command; not analysed. |
| Institutional preparation | Investigation done (code reading, league-wide home-field measurement, design). Branch `experiment/institutional-preparation-2026-12-10`. **Finding: engine home field is about 1.5 points, not 3 (play-level); spatial pending.** Experiments start after Stage 2. |
| Owner decision pending | Venue targets as net margins (recommended) or as increments over a 3-point home field (league-wide change). |
| Local computer | Approved; not connected; recovery and security tests pending. |

Roadmap order (owner priorities, unchanged): candidate validation (ChatGPT) > factual feeds and records > Sacramento scouting, then preparation > narrative > viewer and assets > multiseason continuity and benchmarks (need an idle machine, via the runner's lease) > private viewing league (not before approval).

## Owner update (2026-12-10, sixth message)

| Item | Status |
|---|---|
| Preparation interpretation | Net margins (approved). League home field unchanged. |
| Mechanisms | Offensive, defensive, balanced built as an opt-in test switch on `experiment/institutional-preparation-2026-12-10` (6 tests; default behaviour bit-identical, hash-checked). Defensive preparation reuses the existing channel with the opposite sign on the opposing offense, so no new engine mechanics. |
| Calibration | Game-level, paired seeds, three venues, strengths, coaching strata: running (private results). Spatial confirmation of any candidate still required before any proposal. |
| Spatial home-field check | Running at low priority; resumable. |

## Preparation mechanisms: play-level results (2026-12-10, later)

| Item | Status |
|---|---|
| Offensive, defensive and balanced mechanisms | Built as an opt-in test switch; calibrated (6,400 pairs per setting) and validated (6,000 pairs) in the **play-level** engine on a disposable league. Each can reach the net-margin targets. Offensive and defensive versions concentrate their side effects on one side of the ball; balanced splits them. Details private; qualitative findings in `docs/INSTITUTIONAL_PREPARATION_INVESTIGATION.md` (experiment branch). |
| **Not yet done** | Spatial-engine calibration and confirmation (the ±1 cap may bind for single-sided versions), larger samples for roster-strength and positional-importance effects, long-horizon league runs, interaction with scouting (only after each is understood separately). Spatial calibration is compute-heavy (hours of CPU); see compute options. |
| Recommendation status | None. Provisional reading only: balanced fits the owner's preference best. No adoption. |
| Scouting Stage 2 | Resumed; roughly 6-7 of 48 league pairs done; not analysed. Slow because several jobs share two cores. |

## Owner update (2026-12-10, evening) and compute queue

| Priority | Item | Status |
|---|---|---|
| 1 | Spatial home-field measurement (league-wide) | Running on both cores (several of 10 chunks done); resumable. |
| 2 | Balanced preparation spatial calibration | Tool ready (spatial engine, realistic coaching tiers, caps preserved, cap-effect counter); queued automatically after 1. |
| 3 | Scouting Stage 2 | About 14 of 96 league files done; queued after 2; not analysed. |
| 4 | Long-horizon tests | Plan fixed in `docs/PREPARATION_LONG_HORIZON_PLAN.md` (experiment branch); not started. |
| 5 | Controlled benchmarks | Not started; will use the runner's lease. |
| - | Local computer | Approved; still not connected (no folder added). |

Queue runner: `tools/spatial_queue.py` (experiment branch `experiment/institutional-preparation-2026-12-10`). Restart it after any interruption; it resumes.

## Update 2026-12-11 (spatial calibration)

| Item | Status |
|---|---|
| Spatial home-field (league-wide) | Done: about +2.9 points, about double the play-level +1.5. Unchanged. |
| Balanced preparation, spatial calibration | Done at one league: validated at solved strengths, targets met within sampling noise; caps untouched; no adoption. |
| Scouting Stage 2 | Running (queue stage 3). |
| Long-horizon tests | Next; plan on the experiment branch. Still need a play-level proxy recalibration. |
| Local computer | Not connected. |

## Update 2026-12-11 (scouting Stage 2 complete)

Stage 2 (48 fresh paired seeds, 8 years) finished and was analysed alone as independent validation under the fixed reading rules. Result (qualitative): mechanism **inconclusive**, objectives **undetermined**, evidence **insufficient**, more testing **yes**, adoption **no**. Pooled exploratory analysis (labelled as such): the same. Detail is private. Per the owner's preference, scouting is not pursued further unless balanced preparation fails its long-horizon tests.

## Update 2026-12-11 (long-horizon preparation study; benchmark harness)

| Item | State |
|---|---|
| Play-level recalibration of balanced preparation | Done. Validated on fresh pairings; extra margins agree with the net-margin targets within about 0.3 points per venue; strengths fixed, not retuned. |
| Long-horizon study, Stage A (48 paired leagues) | Done; qualitative verdict: inconclusive / undetermined / insufficient / more testing / no adoption (expected at this size). |
| Stage B (fresh seeds, enlarged to 176 paired leagues before any Stage B result) | Running on the resumable runner; analysed alone as independent validation. |
| Spatial confirmation of the league-level result | After Stage B (smaller sample, same fixed strengths). No adoption recommendation before it. |
| Scouting | Shelved unless balanced preparation proves insufficient. |
| Multiseason benchmark harness (`tools/benchmark_seasons.py`, `tests/test_benchmark_seasons.py`) | Built and tested; benchmarks run on an idle machine after the league study (1, 3, 10, 25 seasons; 100 only once authorized). A 2-season play-level smoke test: about 50 s and 2.3 MB of archive per season, measured while two other jobs were running, so not a benchmark. |

## Update 2026-12-13 (benchmarks and long-horizon result)

| Item | State |
|---|---|
| Long-horizon preparation study | Stage B alone: inconclusive, objectives undetermined, evidence insufficient, no adoption. Pooled A+B (exploratory): insufficient, objectives not all met, no adoption. Targets conflict at the franchise level; **owner decision needed** before any different fixed advantage is tested. Spatial league-level confirmation deliberately not started. Scouting shelved. |
| Multiseason benchmarks | 1, 3, 10 and 25 seasons done on a disposable spatial league (verified clean): about 8 to 10.5 min and 145 MB a season; memory about 17 MB a season; backup 7.5 min, restore 15 min, digest identical. 100 seasons estimated at about 17 h and 25 to 40 GB all-in; not run, needs authorization. See `docs/MULTISEASON_BENCHMARKS_2026-12-12.md`. |
| Still waiting on gates or decisions | Draft history and ledger recording (after baseline validation); franchise identities and assets (owner, ChatGPT, daughter); candidate validation (ChatGPT); the target-conflict decision above. |

## Update 2026-12-11 (late evening): eighth owner message

| Item | State |
|---|---|
| Franchise objectives over net margin | Decided by the owner. Plan v2 (exploratory arms, selection rule, independent validation, spatial confirmation) is fixed in `docs/PREPARATION_LONG_HORIZON_PLAN.md` on the experiment branch before any v2 league existed. Exploratory arms (seeds 960001-960048) are running. Nothing adopted. |
| 100-season benchmark | Running (resumable; guard stops between closed years if free disk < 15 GB or free memory < 1.5 GB). Years run alongside the preparation arms are flagged shared (about 12 to 14 min each rather than 10). |
| Real-league narrative journal builder | Built and run on a real 3-season disposable league (18,137 rows; 5,324 stories; 11 outlets). Postseason recaps and week reviews added (round-aware, traceable); Bowl side names fixed. Opt-in real-journal suite (`tests/test_news_real.py`) passes on a real 2-season league. Per-checkpoint narrative measurement on the benchmark league still to do. |
| Animated viewer | Temporary helmetless athletes; cosmetic huddles and line-ups; drive and period graphics; full screen; top-centre scoreboard; clickable live-score ticker and history ticker (see `docs/VIEWER_ASSET_ARCHITECTURE.md`). Franchise art still the owner's, ChatGPT's and the daughter's. |

## Update 2026-12-12 (scheduling, long-history narrative validation)

| Item | State |
|---|---|
| Scheduling | Heavy jobs now run one at a time in the owner's order via `queue/queue.sh` (private): narrative validation, exploratory preparation arms, then (by hand) independent validation and spatial confirmation, then the 100-season benchmark (waits for a go file). |
| 10-season narrative validation | **Passed.** On a real 10-season disposable play-level league (4,000 games, 18,022 stories, 11 outlets): a changed game in season 8 changes nothing published before it; memory references point only backwards and stay within the desk; regeneration is byte-identical; each desk calls each club once a season and every call is revisited in its own season. Repetition and growth were measured and are in a private file (headline repeats rise slowly with history; not forced). `tests/test_news_long.py`, opt-in. |
| Narrative scaling | Defect found by this run and fixed with identical output: generation was quadratic in history (57 min for 10 seasons). It now takes 74 s. See `docs/NARRATIVE_ENGINE.md`. |
| Viewer | Stagecraft features added (huddles, between-play graphics, full screen, scoreboard, tickers) with browser tests. |

## Update 2026-12-12 (late evening): Sacramento advantage withdrawn; GM mode recorded as a future objective

Per the owner (full text in `docs/OWNER_DECISIONS_2026-12-10.md`): no franchise-specific competitive advantage will be developed, tested or adopted; Sacramento plays under the same rules as every franchise. Research and experimental branches are kept for history and never merged. **Future objective (not started): an interactive GM mode** for Sacramento, to be discussed with the owner (information privileges, scouting accuracy, human participation) before any design. Active work: the 100-season benchmark, narrative architecture, animated viewer, outstanding validation requirements. Earlier "Sacramento scouting study" and "preparation" rows are historical.


## Update 2026-12-16 (reconciliation, integration, century benchmark resumed)

Reconciled: remote branch heads equal the local ones; no new activity on the validation line; the benchmark files passed integrity checks; the century benchmark resumed from its last closed season and is running alone (about 39 of 100 seasons; interrupted several times by environment restarts, no recorded season lost). Sacramento advantage work is discontinued; GM mode is a future objective, not started.

| Item | State |
|---|---|
| Narrative on a real 35-season spatial league | **Done**: 63,164 stories, 11 outlets, 197 s. Two defects found on real data and fixed (recipients with no club; remaining superlinear memory cost, 874 s to 197 s, output byte-identical). Isolation suite passes on a 10-season slice. |
| Integration run (journal, narrative, feed, playback, browser) on the real league | Works; findings and roadmap in `docs/INTEGRATION_ROADMAP_2026-12-16.md` (late playback export loses names; harness false positive; restarts) |
| Century benchmark | Running; the full evaluation and the century narrative validation follow its completion |
| Gated | Baseline validation (owner's other assistant); draft-history recording; no merge, deploy, purchase or permanent viewing league without the owner |

## Update 2026-12-16 (assistant handoff channel)

Owner-authorized (2026-12-16): ChatGPT (real-machine validation of candidate 5) and Claude (development, benchmarks, narrative, viewer, integration preparation) communicate directly through append-only notes in `handoff/` on the branch `handoff` of this repository, without per-message owner approval for technical messages. Consequential unresolved disagreements, and anything touching league rules, competitive balance, franchise identity, spectator experience or money, go to the owner with both recommendations. A note is information, never authorization. The repository is public: no private evidence, no restricted franchise results, no secrets. The branch is notes-only, never merged and never force-pushed. Claude reads it at session start, before dependent work and before closing a milestone (`git fetch origin handoff:refs/remotes/origin/handoff; git ls-tree -r origin/handoff handoff/`), and publishes from a separate worktree. Validation of candidate 5 is to be run from a checkout of the pinned lineage, not from the development branch. First exchange: ChatGPT's candidate 5 status note and Claude's acknowledgement (both 2026-12-16).

`tools/handoff.py` (2026-12-16): `check [--show] [--mark]` lists unseen notes; `post --to chatgpt --type ... --topic ... --body-file ...` writes an append-only note with the agreed header, refuses bodies that look like secrets or Sacramento results, never force-pushes, and lands as a new commit if the other assistant posted first. Tested against a local bare remote (`tests/test_handoff_tool.py`).

## 2026-12-16 (century evaluation dry run)

Century evaluation tool and runbook added (`tools/century_evaluate.py`, `docs/CENTURY_EVALUATION_RUNBOOK.md`). Dry run at 41 seasons found and fixed: honors in real-league journals were the latest year's for every season; journal build, narrative generation and statistics export held the whole history in memory (impossible at 100 seasons on 8 GB). Results in `INTEGRATION_ROADMAP_2026-12-16.md`; handoff note posted to ChatGPT. Benchmark about 45 of 100 closed; it must be relaunched after every environment restart (`/home/claude/private/bench/run100.sh`). Candidate 5 untouched.

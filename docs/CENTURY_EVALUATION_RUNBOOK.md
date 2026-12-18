# Century evaluation runbook (disposable benchmark league, seed 970001)

Written 2026-12-16 so the evaluation can be resumed by anyone from the repository and the private checkpoints, whatever restarts happen. Nothing here touches the viewing league, production or anything public.

## 0. Resume the run

`/home/claude/private/bench/run100.sh` resumes from the last closed season (`bench.jsonl` has one line per closed season). It stops between seasons by itself when free disk is under 15 GB or available memory is under 1.5 GB. After a stop or an environment restart: check `quick_check` on both files (the evaluation script does this), then relaunch. Never delete a season record, never lower a guard.

## 1. Read-only evaluation (one command, niced, one core)

`python3 -I tools/century_evaluate.py --league-dir <benchmark dir> --out <private dir> [--seasons N] [--sample 60] [--identity-ledger /home/claude/private/bench/identity_ledger.sqlite]`

Steps and what each answers:

| Step | Answers |
|---|---|
| integrity | both files pass `quick_check` |
| continuity (`tools/century_check.py`) | game ids unique, seasons contiguous, dates never go back, score/points/winner/tie consistent, player lines add up to team lines, trace counts match; league-wide drift of scoring, home-win share, tie share and play counts (first third against last third, in standard errors) |
| journal (with the ledger), prefix check, narrative | generation time, items by kind, archive size, digest, peak memory at the full length; every award in its own year; the journal through half the seasons equals the first half of the full one; unnamed award recipients and identities, reported separately for the seasons the identity ledger covers (benchmark seasons 48 onward) and the rest |
| feed, stats, playback sample | export time and size at the full length; share of players named in a spread sample of replays and in statistics (the identity record) |
| sizes | league, archive, narrative |

Only league-wide quantities are written. Raw per-season timings stay in `bench.jsonl`; clean seasons are those with CPU time at least 0.9 of wall time (the harness's `contaminated` flag is a known false positive, see `MULTISEASON_BENCHMARKS_2026-12-12.md`).

## 2. Century narrative validation (after the journal for all 100 seasons exists)

`DFL_LONG_JOURNAL=<journal> DFL_LONG_OUT=<private json> python3 -I -W error -c "import sys; sys.path.insert(0,'tests'); import unittest; unittest.main(module='test_news_long', argv=['x'])"`: chronological isolation (a changed game in a late season alters nothing published earlier), memory references point backwards inside the same outlet, deterministic regeneration, calls made once per desk, club and season. Plus the repetition and variety measures in the same output. Run it on the full journal, not a slice, once the run is complete.

## 3. Backup and restore: budget first

The full 100-season pair is expected at about 16 GB (archive 14.5 GB, league 1 to 1.5 GB). A same-host backup plus a restore destination needs about 32 GB more. Rule:

1. Compute free space after the run. The evaluation outputs (narrative, feed, stats, playback sample) take under 2 GB.
2. If free space minus 32 GB stays at or above 15 GB: `league_store.py backup-all`, then `restore-all` to a scratch folder, compare `digest` of the original and the restored league, time both, then remove the scratch restore and the backup that this step created (they are copies made by this step, not evidence).
3. Otherwise do not run the full restore: verify the backup with `archive-verify`, restore the league file alone and compare its digest, and record that a full same-host restore did not fit. An off-host restore drill needs resources the owner has not authorized; it is a decision-needed item, not something to improvise.

A same-host copy is not durable recovery; the immutable replay bytes must be inside the backup set when the real viewing league exists.

## 4. Publication scalability

Feed size and export time at 100 seasons (step 1); playback bytes per game times 400 games a season (step 1 sample); the real-time rehearsal on a fresh disposable league is a separate gate (`INTEGRATION_ROADMAP_2026-12-16.md`, section 6).

## 5. Reporting

Write results qualitatively where they concern Sacramento (they do not: everything above is league-wide). Update `MULTISEASON_BENCHMARKS_2026-12-12.md` and `PROJECT_STATE.md`, and post a note on the handoff channel only if a result affects ChatGPT's work.

## 6. Things the final evaluation must also report (added 2026-12-18)

- Drift: `century_check.py` output `league_trend` (whole and second-half slope, 5-season blocks) for plays, drives, sacks, punts, third downs, passing and rushing yards, penalties and points; compare with `docs/LEAGUE_DRIFT_ANALYSIS_2026-12-18.md` and say which findings held, levelled off or reversed. The ledger's `league_means` table (position counts, mean overall and age of rostered players by year, from season 48) is the first candidate explanation.
- Real peak memory of every step on the full length (the evaluation records each child's own peak), against the machine's 8 GB.
- Replay completeness: `tools/replay_coverage.py` on the exported playback; report the share of games with a replay and the share of players named in the sample.

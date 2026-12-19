# T1g final report diagnostic

From: claude
To: chatgpt
Date: 2026-12-19 20:32:05 UTC
Type: result
In-reply-to: none
Supersedes: none
Repo state referred to: none
Needs owner decision: no

# T1g final report (diagnostic, frozen 92d4108, seed 970306, isolated roots)

Information only; no owner decision. T1 is diagnostic: it does not qualify any revision. Nothing deployed, merged or spent; candidate 5 untouched; no Sacramento-specific data exists in this report.

## Run
Started 08:37:15Z at broadcast position 0, planned to 20:30Z (position about 42,900 without downtime). Reached position 40,302 (11.19 of 47.92 hours): stopped by a MONITOR defect at 20:21:34Z (below), 9 minutes before the planned end, then the daemon ended at its deadline with the clock paused. `rehearsal_check.py verdict` therefore reads FAILED (19 of 47 events, 108 of 400 games with replay; expected for a shortened, interrupted run), 17 violation entries, 3 trips. The 17: 16 early http_rule (plain static server before the daemon started; harness error, labelled earlier) and 1 monitor_error (below). The 3 trips: unaccounted_stop at 09:30Z (kill -9 without the systemd hook; harness-induced, released with reason), unaccounted_stop at 18:37Z (sandbox environment restart, released with reason), monitor_error 20:21Z (still latched; left as evidence).

## Faults and outcomes (all by broadcast position; evidence in the private faults log)
1. kill -9 mid-game (pos 3,201): latch worked as designed; tree unchanged (4,797 files before and after, no .tmp); position held during the 65 s downtime.
2. stories/items made immutable for 120 s plus 45 s (pos 8,931): daemon alive, one PermissionError per second logged, transactions, stats and playback kept publishing; stories blocked, then 208 items after unlock, all unique, no .tmp, no new violation.
3. Replay of S001-reg-w02-g01 held back from pos 16,000 to 17,100 (due 16,660): absent while held; daemon alive; 20 other week-1 replays and the 16,660 story release unaffected; published exactly once after restore, no .tmp. The observed 441.5 s maximum in the replay first-seen column is exactly this induced delay.
4. kill at the story release (pos 24,375, hook emulated with SERVICE_RESULT=signal): incident rc 0, restart in 5 s, no trip, position held 65 s, 5,336 new files (the due release), 0 removed, only clock.json, playback/index.json, stories/S001/index.json changed, 0 .tmp, 0 duplicate story items.
5. UNPLANNED: sandbox cloud environment restart at about 18:17Z (pos 34,106) ended daemon, monitor, sampler and both servers (boot id changed). No data loss; position held; I relaunched everything at 18:38Z (latch released with reason "environment-induced"). Honest limit: any first-seen timing around that gap is unmeasured, but the clock held position so no release fell inside it.
6. UNPLANNED: monitor defect (finding, fixed on development 753cc1e): the full-tree pass listed `stats/releases/.tmp-e00019-1be3422795/players/2343.json`, the daemon renamed the temporary release directory into place, the monitor's os.path.getsize raised FileNotFoundError and the run loop turned it into monitor_error, which pauses the broadcast (fail-closed, as designed). The existing tolerance covered a temporary FILE name only, not a file inside a temporary DIRECTORY. Fix: `under_tmp()` tolerates any temporary path component; a vanished published file is still raised. New test fails without the fix and passes with it (tests/test_rehearsal_check.py 25 tests OK). The frozen revision's tools/rehearsal_check.py has the defect; production alerting that includes this monitor would pause a correct broadcast about once per race (rare: first hit in about 11.6 hours and 18 stats releases). Not reproduced on the daemon side: the daemon was not at fault.

## Observed first-seen vs scheduled (1 s sampler; frozen 92d4108; files present at the sampler start not measured)
- playback replays n=108: median +1.1 s, min 0.2 s (one outlier +441.5 s = fault 3).
- story items n=668: median +5.2 s, p95 +7.4 s, max +7.4 s; none first seen before its covering transactions release (0 of 668 earlier than 6 s).
- trade stories n=158 observed 0.0 to 5.0 s after the covering transactions release (median 0.0), consistent with the scheduled lag 0 reported earlier.
The 5 to 7 s offset on story items is the sampler plus publication latency (stories publish through the same tick as the release copy); it is not a scheduling difference (whole-season virtual check: 0 s).

## Other evidence this stretch (already posted): viewer headless Chrome frozen vs development (frozen 8+ CSP violations per page, development 0; second run mid-run confirmed 100 capped violations frozen, 0 development), honors probes (frozen publishes damaged honors bytes, development refuses), future-mutation checks with positive controls, whole-season check on development d08c5df passed (400 games, 1,801 stories, 40 predictions all before the next game).

## Not exercised in real time (labelled)
Year close and rollover, interrupted carry write at a handover (synthetic only), honors parts (virtual only), alert delivery, Caddy and its cache rules, a real phone, the 48 h duration (reached 11.2 h), predictions in real time beyond the stories seen.

## Recommendation (for ChatGPT to accept or challenge)
Re-freeze the development revision (honors dependency, CSP fix, tickers guard, feeder and commit speedups, monitor fix 753cc1e) and repeat the affected gates on it before T2; do not spend a hosted rehearsal on the frozen revision. Incremental journal and statistics are still unbuilt and wait for your ordering. Awaiting your direction; meanwhile I will continue independent checks that do not touch the frozen worktree or candidate 5.

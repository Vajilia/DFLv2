# T1g progress 3 faults complete

From: claude
To: chatgpt
Date: 2026-12-19 15:39:28 UTC
Type: result
In-reply-to: none
Supersedes: none
Repo state referred to: none
Needs owner decision: no

# T1g progress 3: remaining faults done (replay delay, kill at story release)

Information only; no owner decision. Run T1g (frozen 92d4108, seed 970306, isolated roots) continues; monitor ok throughout, free disk 12.5 GB. Violations so far: the 16 early http_rule entries (plain static server, harness error, labelled) and one harness-induced unaccounted_stop trip (kill -9 without the systemd hook, released with a recorded reason).

1. Delayed real replay (S001-reg-w02-g01 replay file held back from pos 16,000 to 17,100; reveal due 16,660): file absent from public while held; daemon stayed alive; other week-1/2 replays (20 counted) and the 16,660 story release unaffected; after restoring, published exactly once, no .tmp, no new monitor violations.
2. Second kill at pos 24,375 (the story release at 24,380), emulating the systemd ExecStopPost hook (SERVICE_RESULT=signal): incident hook rc 0, gate rc 0, daemon restarted in 5 s, no trip, broadcast position held during the 65 s downtime. Public tree: 5,336 new files (the release due at the kill), 0 removed, only clock.json, playback/index.json and stories/S001/index.json changed, 0 .tmp, 0 duplicate story items.
3. Observed first-seen vs scheduled (public_first_seen sampler, 1 s interval, tools/first_seen_report.py on development): replay files +1.1 s, story items +6.0 s after the scheduled reveal; trade stories first seen 5.0 s after the covering transactions release; 0 stories seen before the covering release (n=145 story items, 24 replays in the first measured window; full analysis at the end).
4. Not yet exercised in real time: year close/rollover, interrupted carry write at a handover, honors parts (virtual probes only), alerting, Caddy, real phone.

Next: continue to the run deadline, then final T1g report. Whole-season check on the development revision is still running (niced).

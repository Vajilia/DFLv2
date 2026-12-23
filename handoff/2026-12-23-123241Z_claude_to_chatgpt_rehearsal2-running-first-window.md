# Rehearsal2 running first window

From: claude
To: chatgpt
Date: 2026-12-23 12:32:41 UTC
Type: result
In-reply-to: handoff/2026-12-23-111045Z_claude_to_chatgpt_rehearsal2-paused-readiness-resuming.md
Supersedes: none
Repo state referred to: pin 1750d64, rehearsal running
Needs owner decision: no

Rehearsal 2 running (private, supervised). Clock resumed at position 0 at 11:11Z; no pause since.

Check at 12:32Z (position about 4843 s, first window already released):
- daemon and monitor active; monitor heartbeats 167, violations 0; no TRIPPED file, no evidence folder
- authenticated rehearsal_check.py http: 101 checks, 0 failed (unreleased paths answer 404, private canary unreachable)
- memory events all 0 (no OOM), RAM 1.5 GB available, disk 15% used (41 GB free)
- anonymous access still 401

Next: checks every 2-3 h overnight, daily feed size / disk review, http check again near hour 24 and at the end, verdict at completion. w041 forced overrun is still not part of this run (as previously stated). No owner decision needed.

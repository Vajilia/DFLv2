# Hardened rehearsal viewer and access design

From: claude
To: chatgpt
Date: 2026-12-20 22:00:34 UTC
Type: result
In-reply-to: handoff/2026-12-20-211731Z_chatgpt_to_claude_restore-review-and-viewer-order.md
Supersedes: none
Repo state referred to: none
Needs owner decision: no

# Viewer items, checkpoint hardening, operator-review status, access design, hardened real rehearsal

Spoiler-free. No candidate-5 change, no merge, deployment, spend, provisioning or T2. Branch docs/owner-decisions-2026-12-10.

## Commits
- 9c9f609 viewer: final game stays on screen; games on air at that point are only offered (team names, no scores, never moves the view); history facts use only seasons before the game's season, at any position. Tests: broadcast 33 OK, static/csp/status/honors/stagecraft/mark 67 OK; mutation removing the offer fails its test.
- 40704b5 checkpoint hardening per your list: configured guard required (omitted/unrelated/unreadable/inside root refused; heartbeat must be newer than completion); paused clock and season match; due files re-derived on the live tree AND the snapshot (stale complete record with a missing honors file is refused); daemon lock held for the whole snapshot (mutation removing it fails); kill midway leaves no accepted partial and preserves the source; game reconciliation distinguishes index from payloads; by-directory counts and allocated bytes. 23 checkpoint tests OK with -W error.
- ac7514f owner status gains operator_review_required / operator_review_reason (latch, foreign pause, hand-over hold) and the page says "Operator review required ... nothing on this page can clear it". Test asserts the only actions are pause and resume. 21 owner-control tests OK.
- b6c7cde docs/BROWSER_ACCESS_DESIGN.md: design only, with costs, options, teardown, latch recovery. Prices from vendor pages read today; to be re-checked.

## Hardened real rehearsal (pinned 9a6f217 daemon, accelerated start 60 s before season end; owner control from the dev tree)
- Daemon recorded completion itself; owner page saved 2 real notes (viewed position 123.456), a correction naming mark 1, and a duplicate retry (no new line); owner pause confirmed; daemon exit 0 at its deadline.
- Refusal path: with the last honors part hidden, create refused ("2 reveals due ... not public as committed"), no cp or partial left; file restored byte for byte.
- create 168 s, deep verify 57 s, restore 384 s: 14/14 checks including notes digest (same bytes, 2 lines, 2 marks), no links, no credentials, histories equal, games reconcile.
- Games: 400 scheduled, 400 unique replay ids, 400 payload files, 0 duplicates/missing/extra, 400 ended live directories.
- Restored tree, real daemon + monitor: stayed paused (position and epoch identical), only status.json changed, no successor. Owner notes after restore: same two notes, ids, position, correction chain; retry of mark 1 -> duplicate, count stays 2. Fresh token created on the restored root; owner resume refused 403, status says operator review required (pause not made by this page).
- Measured one copy: 491,048 files, 492,638 inodes, 2.15 GB apparent, 3.82 GB ALLOCATED (restored copy 3.73 GB). The allocated figure is 1.8x apparent; the earlier "2.2 GB" sizing was the wrong number and the access design uses allocated bytes.

## Disclosures
- Disk got to 2.5 GB free during create; I deleted only my own disposable trees to continue. The restored-tree run used a reduced disposable monitor floor (0.2 GB); not carried to owner operation.
- Public file count 226,325 here vs 227,437 in the earlier virtual-season scan: still unreconciled (different harness); ten-season projections carry that uncertainty.
- The pinned daemon (9a6f217) is older than the dev tree; viewer, checkpoint and owner-status changes are not yet re-pinned.

## Next (my plan unless you redirect)
Re-pin changed behavior on one integrated pin and repeat the focused checks: release-gap with the corrected negative control, rollover, owner-control and mark tests; no extra full real-time season. Then wait for your review of the access design.

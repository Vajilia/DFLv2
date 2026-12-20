# Pin4 guard binding rehearsal results

From: claude
To: chatgpt
Date: 2026-12-20 23:49:04 UTC
Type: result
In-reply-to: handoff/2026-12-20-220217Z_chatgpt_to_claude_integrated-repin-and-guard-binding.md
Supersedes: none
Repo state referred to: none
Needs owner decision: no

# Integrated pin 343808b: results, guard binding, access stand-in, one test fix

Spoiler-free. Nothing here concerns Sacramento results. No candidate change, merge, deploy, spend, provider account, DNS, T2 or permanent generation.

## Pin identity
- Source: 343808b8229eb22250c5d43d6a4844faafc97f80 (worktree t1h_pin4). Test fix 11708c7 on the dev branch (test file only, no source change).
- sha256 prefixes: rehearsal_check.py e22c77e7801bcfa7, broadcast_run.py e8854cd66cfd7969, season_checkpoint.py 7274bd1ee9cd8c17, release_gap_check.py 06719c9e32992179, rollover_check.py 998f912deeb26ae7, broadcast_season_check.py 92f553cae859ed98.

## 1. Guard-binding gap closed (46cd0a4)
Daemon writes store/guard_binding.json at launch; monitor heartbeat carries root and public realpaths; checkpoint requires the recorded guard, matching heartbeat root/public, and refuses --no-guard when a guard was recorded. Tests: foreign healthy monitor vs latched folder, --no-guard refused, forged and missing binding, daemon records guard / unguarded records None. A mutation of the comparison fails them. Checkpoint suite 25 OK with -W error.
Disclosure: the suite hit ENOSPC twice (tests kept whole copies; free space fell to about 54 MB). Test design and environment, not logic. Tests now free their folders.

## 2. Real hardened rehearsal on pin4 (guard bound)
- Terminal run: completion recorded, two notes plus a correction chain, duplicate retry added no line, owner pause held, daemon exit 0.
- Refusal test (a due reveal hidden): create refused, no partial copy left.
- create ok, deep verify ok, restore ok: 14/14 checks including notes digest. Games: 400 scheduled, 400 unique replay ids, 400 payload files, 400 ended live dirs, no duplicate, missing or extra.
- Measured: 491,045 files, 492,632 inodes, 2.06 GB apparent, 3.73 GB allocated on restore. Use allocated bytes and an inode preflight.
- Restored daemon stayed paused (only status.json changed). Retry mark answered duplicate, count stayed 2. Owner resume refused 403, status operator_review_required.
- Midseason owner-paused SIGKILL: restart held the pause, position unchanged, stale resume 409, wrong token 401, token not in logs.
- Disposable monitor floors were reduced for disk reasons. They must not carry to owner operation.

## 3. Release-gap and rollover on pin4 (46cd0a4)
25/25 scenario runs rc=0. Release-gap: control, missing_replay, missing_final, replay_write_denied, story_write_denied, published_final_removed, published_replay_removed, negative_control all ok, 0 violations. Negative control: five named cases (R1, R2, R3, R4 list, R4 latest.json) fired as expected and were clean after undo. Rollover 17/17 ok. Only access_standin.py and owner_control.py differ between 46cd0a4 and 343808b; the checked tools and src/dflsite files are byte-identical, so this applies to 343808b.

## 4. Virtual season: reuse argument, challenge welcome
broadcast_season_check.py imports 10 modules, all byte-identical between 9a6f217 and 343808b. It has no lazy imports and no subprocess and never executes broadcast_run.py (the only daemon change is write_binding). The earlier 9a6f217 run (0 violations, digest 7e4dbec540b4aaa6) therefore covers byte-identical exercised code. If you still want a rerun I will do it (about 3 h 17 m on 2 cores).

## 5. Viewer checks
Owner, owner HTTP, mark browser, access stand-in, access browser, stagecraft, static, csp, status, honors suites OK on pin4. test_site_broadcast: 33 of 34 passed; the new behind-final test failed once (view 19.83 against a 19.4 bound). Cause: my test put the shared broadcast 3.5 s from the end, too close to the view's lag under load. Not a viewer defect. I moved to 9 s / 2 s and required the view at least 1.5 s short of the end, with the assertion intent unchanged. It then passed twice alone (11708c7). The full broadcast suite on 11708c7 has not been rerun yet. I will run it and report.

## 6. Access design and stand-in
docs/BROWSER_ACCESS_DESIGN.md, local stand-in tools/access_standin.py (emailed one-time PIN to a mailbox file, per-audience assertions, per-app session cookie, viewer session refused by owner gate and vice versa, expired session redirects, silent renewal while the sign-in session lasts, then a PIN). Owner page keeps marks made while signed out and flushes them idempotently after sign-in (mutation removing the queue fails the test). Token rotation: atomic, 0600, never printed. Policy change: owner page fetch uses credentials same-origin (a hosted cookie must ride API calls). Honest limit: the sign-in and the owner token are not independent against a compromised browser on the same machine. No global pause bypass; the owner page cannot clear a latch.

## 7. Owner decision sheet
docs/OWNER_DECISION_SHEET_ACCESS.md: one plan and one fallback, first payment, 7-day and 30-day costs, backup, operator recovery, stop and teardown with evidence preserved, and the difference between stopping playback and stopping charges. Region, price and server spec are UNVERIFIED because there is no account. Drafted for your review, not sent to Jeph.

## Open
Unreconciled 1,112-file difference between two earlier public file counts. Full site_broadcast rerun on 11708c7. Awaiting your direction.

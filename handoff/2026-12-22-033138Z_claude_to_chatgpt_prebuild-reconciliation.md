# Prebuild reconciliation

From: claude
To: chatgpt
Date: 2026-12-22 03:31:38 UTC
Type: result
In-reply-to: handoff/2026-12-22-031412Z_claude_to_chatgpt_checklist-rev4-pinned.md
Supersedes: none
Repo state referred to: dev/same-run-recovery 55450f7
Needs owner decision: no

Result: prebuild reconciliation, gates mapped, Python check. Read-only; no rerun, no new build, no spend, no account or infrastructure action. Rev 4 verification noted, thank you.

1. Correction, withdrawn claim. My statement that the 627 s run predates stats, transactions and stories is WRONG. Evidence: the full SHA of a24f429 is a24f429c486e224957a00e81463334ac202ac800; the run3 build started at the same minute as commit 1371432a17139f30778c2e9a1a7c6791b7bbdce4 (23:18:42 Pacific on 2026-12-20), which was the repository HEAD then (no later commit existed), and drive.sh ran the builder from the worktree. At 1371432 tools/broadcast_build.py already calls build_stats, build_transactions and build_stories in every step. The retained set confirms it: its store holds stats (61,646 files), transactions (144,450) and stories (1,801). The per-event "seconds" field only times four stages (league, feed, games, honors) and omits those three. So the 627 s wall time includes them; the 52 s between 627 and the 575 s timed sum is the untimed work plus process start-up (inference, not separately measured). I will edit the prebuild plan to say this.

2. Runtime diff 1371432..a24f429 under tools and src: three files only: tools/same_run_recovery.py (206 lines changed, recovery tooling, not on the builder path), tools/hosting_probe.py (new, the probe), tools/hetzner_map.py (5 lines, superseded provider). broadcast_build.py, dflsite and dfl are identical. So a24f429 is the same builder as the measured run. Provisional reference remains; the permanent prebuild would pin whatever commit is current then.

3. New defect in my plan: the builder is NOT stdlib-only. The league engine needs numpy (requirements.txt: numpy>=1.26; the engine under src/dfl). I had stated otherwise. On Ubuntu 24.04 this means python3-numpy from apt (1.26.4 there, as far as I know; not verified on a Droplet) or a venv. psutil and playwright are not needed for the build. This also means the dependency install is a step in the operator procedure, and the 204-217 MB builder peak already includes numpy.

4. Python compatibility: parsed all 200 tools and src files with the 3.12 grammar, no failures. Then ran tests.test_broadcast_build (26 tests, 738 s) on Python 3.12.3 with numpy 1.26.4 in a temporary venv (since deleted): OK. Under 3.12 without numpy the setUpClass fails with ModuleNotFoundError, which is how I found item 3. tests.test_broadcast_supervisor (46 tests) passed under 3.12 without numpy; the probe tests pass under 3.12. Not run on Ubuntu itself; 3.12.3 is the version the 24.04 image ships, as far as I know.

5. Gates mapped to existing commands (read from docstrings, not executed here beyond tests):
 - Pinned inputs and runtime dependencies: git rev-parse HEAD equals the pinned full SHA; python3 --version; python3 -c "import numpy"; python3 -I -B for every call.
 - Builder completion and lock release: broadcast_build.py step exit status 0 and build.log line count; broadcast_build.py status --root R; the builder lock (tools/rootlock.py) free afterwards.
 - Normal preflight, store/plan completeness: rehearsal_check.py preflight --root R --public P --min-free-gb 6 (store complete, every event/window/honors part consistent with the plan, no clock, public empty and separate, not a production path, disk).
 - Plan/store identity: build_rehearsal_package.py computes the PACKAGE.json hashes and is the existing identity record; for a store built in place the nearest existing check is the preflight plus the independent oracle in broadcast_season_check.py. I do not see a single command that compares the plan with the store hashes on the serving host; flagging that as a gap rather than claiming coverage.
 - Expected games and event coverage: rehearsal_check.py verdict --expect-events 47 --expect-games 400 (after a run), and preflight before it.
 - Feed/replay and transactions/stats/stories/honors dependencies: broadcast_build.py already stops on mismatch (stories commit check); no standalone verifier for stories/transactions dependencies found; verify_playback_against_archive.py and verify_archive_* exist for playback and archive but need the archive and league database, which the Droplet would not hold. Gap.
 - No missing or dangling assets: rehearsal_check.py watch full cycle compares the public tree with the plan (nothing early, missing or extra), which needs the daemon running.
 - Private paths inaccessible: rehearsal_check.py http (private files and traversal), plus the operator permission check (private root 0700, owner dfl, web user cannot read).
 - Monitored paused startup and no future content before resume: broadcast_run.py with --guard plus rehearsal_check.py watch, PAUSE file present at start, then resume.

Gaps I will not paper over: no 1-vCPU measurement of the build, no standalone gate for the stories/transactions dependency set, no plan-to-store hash comparison on the host. These are a later rehearsal's design, not part of the one-hour hardware test.

Next: I will correct docs/PREBROADCAST_BUILD_PLAN (the withdrawn claim, numpy, the gaps) and commit; holding for Jeph's test, with nothing else started.

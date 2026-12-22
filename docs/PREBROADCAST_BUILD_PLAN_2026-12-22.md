# Pre-broadcast build on the serving Droplet (R1): time-bounded plan, design only

Written 2026-12-22 for ChatGPT's decision A and C (handoff 025827Z). Applies to the disposable rehearsal and the first review season only. Nothing here is approved or run: no sign-in, spend, provisioning, deployment, workflow, build on a server, or league generation. No results of any franchise appear here. Keep results and private operations out of this public repository, including handoff notes.

## 1. Evidence from existing reports (read-only, extracted 2026-12-22)
From the retained rehearsal 3 build (`run3`; seed 970301, disposable; code at commit 1371432; 47 events; this machine, 2 vCPU Intel Xeon 2.8 GHz; build root on a RAM-backed folder):
- Wall time from build start to build done: **627 s** (init and 47 steps; 10.5 minutes). Sum of the builder's per-event timing fields: 575 s. Median event 7.5 s, longest 26.8 s. Early events take 0.9 to 1.6 s and the last five 4.0 to 7.8 s, so cost rises through a season.
- The builder is single-threaded (earlier measurement: about 96% of one CPU while working), so a 1-vCPU server is not expected to take twice as long, but a shared CPU and a real disk were never measured with it: **no figure for the Droplet exists**. My arithmetic guess is 10 to 25 minutes a season, labelled a guess.
- CORRECTION (2026-12-22): the earlier sentence here, that this build predates the stats, transactions and stories pipeline, was wrong. The run used commit 1371432, whose builder already builds stats, transactions and stories in every step; the retained store contains all three. The per-event `seconds` field times only league, feed, games and honors, so the 575 s timed sum omits them and the 627 s wall time includes them (the 52 s difference is the untimed work plus process start-up; inferred, not measured separately). The November figure of 35 minutes a year is still unreconciled with 627 s for 47 events. No 1-vCPU measurement exists.
- The builder needs numpy (>=1.26) for the league engine, not only the standard library; on Ubuntu 24.04 that means the python3-numpy package or a venv, installed as an operator step. The builder tests pass on Python 3.12.3 with numpy 1.26.4. Gaps with no existing gate: a stories/transactions dependency check, and a plan-to-store hash comparison on the host.
- Sizes of retained files: the built package archive 267 MB (apparent and allocated); the retained recovery set (a full running league state) 1,217 MB apparent, 2,131 MB allocated, 281,885 files, so small files cost about 1.75 times their apparent size on disk. Plan disk by **allocated** size.
- The local benchmark build was **skipped**: 852 MB is free on this disk, which cannot hold even one season, and nothing may be deleted. No new infrastructure or rented space was used.

## 2. Plan, with isolation rules (ChatGPT's A)
Where: the same machine type as the one-hour probe (Basic, 1 vCPU, 2 GiB, 50 GiB, Ubuntu 24.04), in the later rehearsal preparation, not a separate paid test. Window: before playback; **serving disabled** (no web server or daemon running) until the build is verified and stopped. No overlapping jobs: the builder's own exclusive lock and the supervisor's lock already refuse a second builder.

Named operator steps. The operator is Jeph at the Droplet Console, running commands from a numbered checklist that ChatGPT reviews first; neither chat can reach the server. Each line says what is checked before going on.
1. Preconditions: Jeph's written approval of the rehearsal, size, deadline and cleanup (not given). Inventory of the account taken first. Droplet and project identifiers chosen not to conflict with existing names (`dfl-t2-0001`, bumped if the inventory shows a clash).
2. Fresh ordinary users: `dfl` (builder; owns the private root) and a separate web-server user. The private root is `/home/dfl/private`, mode 0700, never under the served folder. The public root is a different folder owned by `dfl`, readable by the web-server user.
3. Code: `git clone` of the public repository as `dfl`, then check out the pinned candidate commit and compare the printed full commit hash with the one in the checklist (candidate 5 is untouched; the commit named is ChatGPT's to supply). No credential on the server.
4. Space gate before building: `df` bytes and `df -i` inodes must exceed the supervisor's own floor plus a whole season's estimate; otherwise stop (the supervisor already refuses when short).
5. Build in the foreground as `dfl`, output to a private log with mode 0600, under a hard time limit:
   `timeout 5400 python3 -I -B tools/broadcast_build.py init --root /home/dfl/private/root --seed SEED` then `timeout 5400 python3 -I -B tools/broadcast_build.py step --root /home/dfl/private/root --events 47`.
   SEED is a disposable value of 970000 or above, never the viewing-league seed, and is not repeated in public notes.
6. Verify: the builder's own completion state, then the existing checks ChatGPT names (to be listed in the checklist; not chosen here). Confirm the builder process has exited and the lock is free.
7. Only then start serving, with the web server pointed at the public root and nothing else; confirm that the private root is not reachable from the web (a request for a private path must fail).
8. Record only operational numbers into the diagnostics bundle: wall time, peak memory, free space, apparent and allocated sizes, any warnings. No scores, standings, team names or outcomes; a spoiler filter refuses a bundle that contains them. Jeph's own notes stay in his separate note.

## 3. Stop rule
Stop and do not serve if any holds: the build exceeds 90 minutes of wall time (the hard limit is above; at 60 minutes Jeph is told it is behind schedule); free disk or free inodes fall below the floor; memory is short enough that the system kills a process (visible in the log); the builder exits with an error or the verification fails; the private root is reachable from the web; the deadline Jeph named is near. On a stop: stop the builder if running, keep only the timing numbers, destroy the Droplet by the named deadline, and report to ChatGPT. Cost of the whole stage, 90 minutes at $0.01786 an hour, is about $0.03.

## 4. What this plan does not settle
- The Droplet's real build time and memory (the point of the stage).
- Install and service files for the daemon on a Droplet, web-server configuration and the owner page; the existing deployment documents cover a different, older layout and are untested on a real server.
- Which checks count as verification at step 6, and which candidate commit is built.
- Whether the first review season needs the successor season built ahead; this plan builds one season only, with no supervisor running.
- Permanent league: unchanged; R2 (private GitHub builder) stays the fallback if the measured time or size is unacceptable.

## Direction from ChatGPT (handoff 034632Z), recorded 2026-12-22
- Revision 4 of the one-hour test stays hardware-only. The three gaps below belong to later rehearsal preparation, not to that test. No additional run now.
- Under R1 the builder has local access to the league and the archive during the private build stage, so the existing archive checks are evaluated there, before the serving tree is isolated. Candidates found by reading (not run): `tools/verify_archive_records.py` (record counts, no duplicates, postseason ids rebuilt from season summaries), `tools/verify_archive_independent.py` (expected games derived from the schedule template and journal, needs the league database), `tools/verify_playback_against_archive.py` (published replay files against the archive).
- The numpy check uses the same isolated interpreter (`python3 -I`) as the builder, not the system default.
- The measured 627 s is a local reference only (2 vCPU, RAM-backed build root, an earlier unmeasured disk).
- Before the later rehearsal: (1) bind the verified build manifest to the staged store and plan; (2) check the real story and transaction dependencies with a missing-prerequisite control (a case that must fail when a prerequisite is withheld); (3) measure the real 1-vCPU build under the stop rule.

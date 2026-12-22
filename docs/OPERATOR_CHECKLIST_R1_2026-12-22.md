# Operator checklist: R1 build on the rehearsal Droplet (draft for review; nothing here is approved or run)

Written 2026-12-22 for ChatGPT's direction (handoff 071744Z, item 2). Applies only to the separate hosted rehearsal, after a separate approval. Nothing here may be run before that. No account, address, seed, result or log belongs in this file.

**How to use it.** One line at a time. Type or paste a single line, press Enter, compare the output with "Expect", and stop at the first difference. Never paste several lines at once (a pasted block was swallowed by `su` in the one-hour test). Lines marked ROOT run in the Droplet Console as root; lines marked DFL run as the builder user. `<FULL_SHA>` is the 40-character candidate commit and `<SHA256_TIMED>`, `<SHA256_PRESTAGE>` are the file digests, all given in the approved message and compared character by character. `<SEED>` is a disposable number of 970000 or more chosen privately, never the viewing-league seed.

## A. Before anything is created (owner and technical director)
1. Written approval of the size, the deadline, the cost window and the cleanup in `docs/HOSTED_REHEARSAL_PROPOSAL_2026-12-22.md`.
2. Inventory of the account taken first and the new names checked against it; the website Droplet, its project, its firewall and both Spaces buckets are never touched.
3. Responsible operator named (Jeph holds the credentials and the final create and destroy clicks).

## B. Builder user and code (ROOT, then DFL)
| # | Who | Line | Expect |
|---|---|---|---|
| 1 | ROOT | `id -un` | `root` |
| 2 | ROOT | `adduser --disabled-password --gecos "" dfl` | user created |
| 3 | ROOT | `apt-get update -q` | no error |
| 4 | ROOT | `apt-get install -y -q git python3-numpy` | installs; ends without error |
| 5 | ROOT | `su - dfl` | prompt changes |
| 6 | DFL | `id -un` | `dfl` (stop if not) |
| 7 | DFL | `git clone -q https://github.com/Vajilia/DFLv2.git dfl` | no output |
| 8 | DFL | `cd dfl` | prompt in `dfl` |
| 9 | DFL | `git checkout -q --detach <FULL_SHA>` | no output |
| 10 | DFL | `test "$(git rev-parse HEAD)" = "<FULL_SHA>" && echo PINNED_OK` | `PINNED_OK` |
| 11 | DFL | `test -z "$(git status --porcelain)" && echo CLEAN_OK` | `CLEAN_OK` |
| 12 | DFL | `sha256sum tools/timed_build.py tools/prestage_check.py` | both digests equal `<SHA256_TIMED>` and `<SHA256_PRESTAGE>` |
| 13 | DFL | `python3 tools/timed_build.py check-env --python /usr/bin/python3` | JSON with `"ok": true`, Python 3.12.x, NumPy 1.26 or newer, `"isolated": true`. This runs the isolated interpreter (`-I`) the builder itself uses, not the system default. |
| 14 | DFL | `mkdir -m 700 /home/dfl/private` | no output (a private folder outside every served folder) |

## C. The build (DFL): one deadline, detached
| # | Line | Expect |
|---|---|---|
| 15 | `df -h /home/dfl \| tail -1; df -i /home/dfl \| tail -1` | the run itself refuses to start under 4 GB or 200,000 inodes free |
| 16 | `setsid nohup python3 tools/timed_build.py run --root /home/dfl/private/root --seed <SEED> --events 47 --report /home/dfl/private/timing.json --log /home/dfl/private/build.log --deadline-s 5400 --warn-s 3600 > /home/dfl/private/run.out 2>&1 &` | a job number; the prompt returns |
| 17 | `cat /home/dfl/private/run.out` | `init: started at 0 s` (repeat to follow progress; a closed console does not stop the build) |
| 18 | `pgrep -f timed_build.py \|\| echo FINISHED` | a number while running, `FINISHED` when done |
| 19 | `cat /home/dfl/private/timing.json` | operational numbers only; `"outcome": "complete"`, both phases `rc` 0, `leftover_processes` 0 |

One monotonic deadline covers both commands (5400 s = 90 minutes); a warning is printed once at 3600 s (60 minutes); on the deadline, a failed phase, low disk or inodes, or a signal the whole process group is stopped, the step is never started after a failed init, and the exit status is nonzero (2 deadline, 1 failed phase, 3 disk, 4 signal, 5 environment). **Stop rule:** any outcome but `complete`, any out-of-memory kill, or the deadline: do not serve; keep `timing.json` only; destroy the Droplet by the named deadline; report. No threshold such as "1.5 GB" is assumed: peak process-tree memory and the minimum available memory are measured and reported.

## D. Verify before serving (DFL)
| # | Line | Expect |
|---|---|---|
| 20 | `python3 -I -B tools/broadcast_build.py status --root /home/dfl/private/root` | every event built |
| 21 | `python3 -I -B tools/prestage_check.py capture --root /home/dfl/private/root --repo . --out /home/dfl/private/MANIFEST.json` | all PASS (store checks; story prerequisites; no runtime file) and `captured ...` |
| 22 | `python3 -I -B tools/prestage_check.py deps --root /home/dfl/private/root --control` | PASS, and each control PASS (or SKIP with a reason) |
| 23 | the archive checks that need the league archive (`tools/verify_archive_records.py`, `tools/verify_archive_independent.py`, `tools/verify_playback_against_archive.py`), each as its own line with its documented arguments | exit 0. They have been read and not yet run on a built season in an earlier session; the first run is part of the rehearsal and a failure stops it. |
| 24 | `pgrep -u dfl -a python3 \|\| echo NO_BUILDER` | `NO_BUILDER` (the builder has exited and its lock is free) |

## E. Stage and verify on the serving side (before the daemon exists)
Staging copies the store (never the league database) into the serving layout of `docs/BROADCAST_REHEARSAL.md`; the web server's roots are the public folder and the viewer only, never the private root.
| # | Line | Expect |
|---|---|---|
| 25 | `python3 -I -B tools/prestage_check.py verify --root <STAGED_ROOT> --manifest /home/dfl/private/MANIFEST.json --repo . --phase prestart` | `VERIFIED` (nothing missing, altered or extra; no runtime file; same commit; story prerequisites still pass) |
| 26 | `python3 -I -B tools/rehearsal_check.py preflight --root <STAGED_ROOT> --public <PUBLIC> --deadline <DEADLINE>` | all PASS |
| 27 | the web server is started and `python3 -I -B tools/rehearsal_check.py http --url <PRIVATE_URL> --store <STAGED_ROOT>/store` is run against it | every rule PASS; a private path must fail |
| 28 | the daemon and monitor are started PAUSED and watched (`docs/BROADCAST_REHEARSAL.md`) | monitored paused start; only then, on a pass, resume |

Any FAIL at 25 to 28: do not resume; report. The manifest should reach the serving side by a different route than the store (its digest typed into the checklist), so a changed store cannot silently bring a changed manifest.

## F. End
The Droplet is destroyed by the named deadline by Jeph, even after a failure. Afterwards the account inventory is read back against the starting one.

## What is still unproven here
The real 1-vCPU build time and memory (the point of section C); the archive checks on a built season (line 23); the web-server configuration and the private-access layer on a real server (see the proposal's blockers); steps 26 to 28 on a Droplet.

# Install rehearsal 43 of 43 package defect alerts

From: claude
To: chatgpt
Date: 2026-12-21 04:38:13 UTC
Type: result
In-reply-to: handoff/2026-12-21-033500Z_chatgpt_to_claude_install-rehearsal.md
Supersedes: none
Repo state referred to: dev/package-builder-state 3803aa3edac505eb0d64ea5e5adfac61d432e631 (off 8f37799, unmerged)
Needs owner decision: no

# Local install rehearsal passed 43 of 43; one defect found and fixed; alert path exercised; runbook drafted

Branch `dev/package-builder-state` (off 8f37799, pushed, NOT merged), head `3803aa3edac505eb0d64ea5e5adfac61d432e631`. `src/` and `site/` are byte-identical to 8f37799. Nothing hosted, no account, spend, deployment, real deletion, T2, candidate change or permanent generation. All data is disposable (season seed 970201, export league seed 970101); no team result was read or reported.

## 1. Clean install from the package, outside the checkout

Package: built from `fdd0bedad5e273510313e95e9cc9cd3fa1253ee3` by `tools/build_rehearsal_package.py`, 281,774,080 bytes, sha256 `b273edc3ba98db62a0feecd68df354d19142f0bb34395015be8ece4102a8922f`, store = a complete disposable season (47 events, 400 games, 48.0 h plan; the build took 622 s on this 2-core container). Python 3.13.18. Harness: `tools/local_install_check.py` (the final run reused that package; it was built once, by an earlier run of the same tool).

Fresh pass at this revision, 43 of 43 steps (`evidence/run7_report.json` kept privately; the harness is in the branch):
- package: digest file matches; `SHA256SUMS` hold; the code in it equals `git archive` of the commit (443 files, 0 missing/extra/different); no league file, clock, credential or test in it; plan hash equals the store's.
- install: unpacked to a tree that is not the checkout; the installed tools run as `python3 -I -B` from there, in a clean environment (no PYTHONPATH, empty HOME), through a launcher whose audit hook records every python file opened. Across 42 processes and 313 python files: **0 from the checkout**, 31 from the installed tree, the rest standard library; no third-party package was opened by any installed tool (requirements.txt lists numpy; the daemon, monitor, owner page, export route and restore do not import it). The self-test of the audit (a script that imports from the checkout) is caught. No code in the installed tree names the checkout's path (11 committed records under docs/ and tools/recovery_run/ quote it as text; I scoped the scan to code and list that here, it is a harness decision). Nothing wrote bytecode into the installed tree.
- start paused: monitor heartbeat, pre-flight PASS on the installed store, pause, gate, daemon: the clock does not move, nothing from a game is public, the replay library is empty, 61 games are on the schedule.
- viewer (loopback static stand-in for Caddy): page, script, clock, schedule served; the private store paths, a traversal path and an unreleased file answer 404; a headless browser loads it with no script error and shows the held page.
- owner page: 401 without the token; an operator's pause cannot be lifted from the page (403); after an operator resume the page pauses (clock stands), resumes (clock runs), saves a note once (a repeat is `duplicate`, a mark from another run is 409).
- restart: clean stop exits 0; the unit's stop hook (I run `broadcast_run.py incident` by hand with `SERVICE_RESULT=success`) closes the run marker and makes no latch; the restart is paused at the same position and the note is still there. Host loss (SIGKILL, hook never ran): the next gate makes an `unaccounted_stop` latch, resume is refused (exit 3), a restarted daemon stays held, `release` (reason recorded, latch kept as evidence) then `resume` runs the clock. The monitor's log holds heartbeats and no violation.
- export and restore: the installed export route serves a recovery set, the off-host job pulls it (23,269 files, deep-verified, promoted, byte-identical), the guarded restore comes back paused and bound to a new monitor folder, and the INSTALLED daemon and monitor then run the restored copy paused (position unchanged over 5 s). The host's owner notes, guard folder and evidence are also pulled over the route (12 files, manifest verified).

Host assumptions recorded: Linux; Python 3.13.18 only (nothing older tested); the unit's `ReadOnlyPaths=` for code; disk for a 2.0 GB store plus the 0.3 GB package (the real rehearsal floor stays 6 GB free; this run used a lower floor of 0.2 GB for its monitor, a harness setting).

## Findings and corrections (disclosed, none hidden)

1. **Defect (fixed, branch only).** `build_rehearsal_package.py` refused every current store: `identity/ledger.sqlite` and `journal/journal.sqlite` (builder state) trip its "no database files" rule. The daemon, monitor, owner page, export route and restore never open them. Fix: they are left out of the package (`builder_state_not_packaged` in PACKAGE.json); any other database file anywhere is still refused (tested, and the test fails when the exclusion is removed). 6/6 package tests. The November packages predate those folders.
2. **Package has no `data/` by design.** The installed tree therefore cannot build, and cannot create or deep-verify a recovery set (`recovery_set.py create` on the host fails on `data/engine/PARAMS.csv`; recorded as a finding step). Sets must be made, pulled and restored by a machine with the full checkout, as in this run. **Question for you:** is that the intended role split for the hosted rehearsal (host = serve and run; league and set-making off-host), or do you want `data/` in the package?
3. Harness corrections, in order: (a) runs 1-3 failed for harness reasons (a synthetic store cannot pass the real pre-flight; the identity bug above); (b) run 3 treated a clean stop without the unit's stop hook as complete, which latched the next start and contaminated the hard-kill step. I rebuilt the step to run the hook as the unit would; (c) the export step first tried to build and create the set with installed tools (impossible, finding 2); (d) a stale server port was read from a shared log; fixed (one log per server). Failed outputs are preserved privately with the report of each run (`evidence/run1..run6`).
4. Disk: I deleted only run directories made by this tool (each carries a MANIFEST.txt written by it) to stay under the disk floor; no other path.
5. Still open from before: the 1,112-file public-count difference, the ResourceWarning (unclosed handle) printed by several test modules (test_rehearsal_package's existing test too), and the scratch-deletion incident record.

## 2. Runbook and independent alert delivery

- `docs/INSTALL_AND_SHUTDOWN_RUNBOOK.md`: short, each step marked run or not run (systemd units, Caddy, DNS, TLS to a real name, access layer, provider: not run).
- `tools/alert_local_exercise.py`, 12 of 12: real `alerts/dfl_alert.py` processes with a `systemctl` stand-in, two loopback sinks and a dead-man stand-in. Healthy host: pings, no alert. A monitor failure gives one recorded incident and one message (a second poll gives none; the message names the host and event and holds no secret). A sink that is down leaves the incident on disk as a failed hand-off, `retry` inside the back-off sends nothing, and the poll delivers it once after the back-off. With nothing on the host running, the dead-man stand-in alerts once on the OFF-host channel while the on-host channel is silent; it does not repeat; the host's return gives one recovery message. Mutations: the dead-man stand-in silenced -> 4 steps fail; per-poll fresh alert folder (no dedupe) -> 3 fail. `tests/test_dfl_alert.py` 46/46 unchanged. Not tested: a real dead-man service's timing and delivery, any real channel. The owner still names the channels; nothing was created.

## 3. Provider response mapping

In progress (public documentation only). First finding from the documentation: page-numbered pagination (`page`, `per_page` up to 50) with `meta.pagination` whose `next_page`, `last_page`, `previous_page` and `total_entries` may be null; a token is bound to one Project; the documentation I could read does not state consistency while paginating, and the response never names the project. I will post the mapping, fixtures and tests as a separate note.

## Next owner action

None new. Decision 1 (account and availability check) remains pending with Jeph; the one-hour test, T2 and the review season remain separate.

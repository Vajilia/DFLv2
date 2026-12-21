# Same-run recovery of the running installation (local rehearsal)

Status: rehearsed locally on a disposable season; nothing hosted, nothing provisioned. Tools: `tools/host_cut.py` (host), `tools/cut_assemble.py` (off-host), `tools/same_run_recovery.py` (the rehearsal).

## 1. What is kept where

| Kept OFF the host (immutable, bound by digest) | Taken FROM the host (mutable, at a freeze) |
|---|---|
| the package file (SHA-256) and its `PACKAGE.json` (id, commit, plan, builds and league identity) | the store's **delta** against the install-time manifest (7 of 268,605 files in the rehearsal: clock and its record, the owner's notes and their lock, the guard binding, hand-over files) |
| the package's store, bound by the digest of its file manifest (computed by streaming the tar, nothing unpacked) | the digest of the WHOLE store's manifest at the cut |
| the league, as a verified league backup (`data/` and the league never go to the host) | the public folder, as a verified backup (hidden files and reference closure included) |
| | the monitor folder's and the evidence folder's files, as they were |

Not taken: the owner token (a restore issues a new one), the builder's state (never on the host), any league file.

## 2. The host procedure (the freeze is the operator's pause)

1. `broadcast_run.py pause --root SRV` (freeze starts; wait until the clock is held).
2. `host_cut.py cut ...` — refuses unless PAUSE is present and the clock is not running; records the position before and after and the digest of every store file before and after; refuses if anything moved (a partial cut is kept as `.partial`, never served). `CUT.json` describes the bytes the cut HOLDS: the owner-note facts come from the copy of the notes inside the cut and the public release from the captured public backup, never from live files read afterwards. A note saved after the capture is recorded as `state.owner_notes_after_capture = {count, last_seq}` and is not in the cut (it is lost with the host and can be asked again). A note saved while the cut is being captured makes the second hash pass differ: the cut is refused ("the freeze did not hold"), the partial is kept as evidence, and the cut is retried under the same pause.
3. `broadcast_run.py resume --root SRV --guard GUARD` as soon as the cut is committed (freeze ends). The viewer pause is pause-to-resume, including any retry; it is reported separately from the successful copy time. The cut folder is immutable once committed, so exporting and pulling it can happen while the clock runs: serve it with `export_readonly.py serve --folder CUT`; the off-host job pulls it (`pull`, no `--set`).

The freeze is an operator action, not an automatic recurring one: how often it is taken (and so how much broadcast is rolled back by a loss) is the operator's choice of cut interval; nothing in the tools schedules recurring freezes.

At install, once and before the first start: `host_cut.py baseline --root SRV --out FILE`.

## 3. The off-host procedure

`cut_assemble.py assemble --baseline BASE --package PKG --cut CUT --work WORK --out SET` binds the cut to the baseline (package id, commit, plan, builds, league id, the install-time store manifest), rebuilds the store from the package plus the delta and requires its manifest digest to be **exactly** the one the host recorded at the cut, restores the public folder from its verified backup, restores the league, re-derives the notes and the public release and compares them with what the host said, then runs the normal `recovery_set.py create` (pre-flight included) and `verify --deep`. `recovery_set.py` rules S1-S4 plus **S5 (one league)**: the league backup's `league_id` must equal the id in the store's `builds.json` (and any season `builds.json`) and the id in the public release on air; a missing id is refused, at `create` and again at `verify`/`restore`. Then `guarded_restore.py restore --host-only` (the league is neither restored nor moved; `RESTORE_RECORD.json` records `host_only`; the pause, guard binding and review reason are kept), and a clean installation (the package unpacked again) runs the restored `store/` and `public/`; the league stays off the host.

## 4. Refused (each is a step of the rehearsal)

Mixed runs (league id, package id, plan, install-time manifest), a cut whose freeze did not hold, a cut.tar that is not the file CUT.json recorded, a cut missing state (the notes), a changed file that is not the file its manifest recorded, an altered public backup, a missing CUT.json, a package file that is not the baseline's, a cut of a running host, an interrupted pull (the last good generation stays CURRENT).

## 5. Rehearsal 2 (all 46 steps pass) — measured

See the handoff note for the numbers: freeze (pause to resume) 31.1 s, of which the cut tool 25.5 s (two passes over 268,605 files); cut.tar 13.3 MB; rollback 181 s of broadcast, one release, one note; assembly 205 s.

## 5b. Rehearsal 3 (cut at 16,279.9 s with public playback; 63 of 64 steps pass) — measured

Same-host continuation control (the original keeps running after the cut; the restored host is compared with it; no parallel host). Package 1371432, harness 82b35bd (the run used 58c2c53; the one failed step was a harness defect, below).
* Playback is public only with the event release that ends a block of games, so the cut was taken between two result releases: 24 playback entries (week 1) public at the cut, five game windows' playback unreleased, next release (e00014) 380 s ahead. After the loss the restored public folder held exactly the 24 entries; after the authorized resume the restored host published e00014 and the 20 new entries once, in the original's order (44 = 24 + 20, byte-identical playback folder and release directories).
* Cut: first attempt refused (a note was saved during capture; partial kept), retry under the same pause succeeded; both notes in the cut; 7 of 266,013 store files changed; cut.tar 125.4 MB. Viewer pause pause-to-resume 23.4 s (tool wall 17.9 s over both attempts; successful copy 11.3 s). Pull after resume 0.7 s.
* Assembly under strace 1,948 s (880,128 distinct paths opened; 0 forbidden, 0 unexpected); guarded host-only restore 67.4 s; restored catch-up to the next release 518 s. Whole run 19,532 s.
* Space (observed minimum free): disk 0.83 GB, RAM-backed folder 5.8 GB. Rechecks with actual sizes before the cut, the assembly and the restore all passed.
* The failed step: the release-order clause of the publication-history step compared the last N releases of the restored host (2, it started at the cut release) with the last N of the original (3). The histories agree (original from the cut release on = restored); the predicate is fixed; the run was not repeated and the failure stays in its report.json.

## 5c. Proposed cut policy for a review season (pending Jeph; nothing here is a bound)

* Cuts are taken at natural breaks of the plan or at owner-chosen pauses, announced to viewers as a short break. No recurring or automatic freezes.
* Record who paused and who may resume (the operator's pause is the freeze; the owner page cannot lift it); the cut's resume is the same person's or role's authority.
* Report separately: ROLLBACK (broadcast progress lost since the latest independently recoverable cut: in rehearsal 3 the loss happened 509.9 s after the cut and cost one release, 20 playback entries and one note), DETECTION time (how long before anyone knows) and RESTORATION time (assembly, restore and catch-up). The 510 s is what that run lost, not a bound.
* Owner notes saved after the last cut are lost with the host, including notes saved while the broadcast is paused (the owner page works during a pause): tell the owner when the last cut was taken.
* The release-order check is anchored to the cut release recorded by the cut and to the next release read from the package's plan and build record (the release of each block's last event; multi-event blocks publish one release). Histories are polled about once per second: only observed transitions are known, not writes between polls.

## 6. Not shown

Real host, systemd units, a real access layer, real network, Python older than 3.13; the freeze time scales with the number of store files (hashed twice); the disk needed off-host is about twice the store (rebuilt store + set) plus the restored copy.

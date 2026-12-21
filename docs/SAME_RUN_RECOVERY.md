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

## 6. Not shown

Real host, systemd units, a real access layer, real network, Python older than 3.13; the freeze time scales with the number of store files (hashed twice); the disk needed off-host is about twice the store (rebuilt store + set) plus the restored copy.

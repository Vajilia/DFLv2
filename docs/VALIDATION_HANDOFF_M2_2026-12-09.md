# Real-machine validation: handoff to the provisioning session (2026-12-09)

For the provisioning session (ChatGPT, through its DigitalOcean connection and Desktop Commander). The development session (Claude) buys nothing, creates no machine and cannot reach the VM. This file only restates what was authorized and points at the plan; the plan itself is in `docs/PROJECT_STATE.md`, sections "Validation plan" and "Real-system execution handoff". Where the two differ, `PROJECT_STATE.md` wins and the owner is told.

## Authorization (owner, 2026-12-09 04:58 PST)

One disposable validation VM, same restrictions as before:

* Maximum expenditure **$2**.
* Testing stops **eight hours after provisioning** (T0 = the provider's `created_at`).
* Verified evidence export and destruction by **nine hours**.
* No additional machines, backups or snapshots.
* Production remains untouched.
* Existing acceptance criteria remain unchanged.
* Failed tests remain recorded as failures.

One machine, one use. If the machine is destroyed, lost or the clock runs out, there is no replacement without a new authorization.

## What to run

| Part | Value |
|---|---|
| Code under test | candidate 5, `512dd1eedc62d013f184377b81b198f53224e7ee` (pinned in `tools/vtest/PIN`) |
| Harness checkout | `c0ea1dfa72adb2cf3e131bc766fbb5717b61e538` on `fix/vtest-stale-run-state-2026-12-02`. A later docs-only head of that branch is equally valid. `git rev-parse HEAD` must match, then `python3 tools/vtest/vtest.py pin-check` must pass before anything else |
| Run ids | `m2-...`, never `m1-q1` (a recorded FAILED run) |
| Machine | 1 vCPU, 1 GiB, Ubuntu 24.04, ext4, swap off, at least 5 GiB free disk |
| Evidence route | private SSH/SCP to the Chromebook, checksum compared with the machine's own record, `EVIDENCE_MANIFEST.json` must say `"complete": true`. No credential is stored on the VM |

Order: S0 setup, Phase A (V5 smoke, non-qualifying), archive and export, step B0 (`stop-helpers --yes`, `teardown --yes`, `install`, `install-alerts`, `preflight`), then Phase B `m2-q1` to `m2-q6` exactly as in `PROJECT_STATE.md`. Start each stage only if `now + estimate x 1.25` is at or before T0+8 h. The first failed or incomplete stage ends the session after export and destruction. Do not retry on the same machine. Do not change the candidate, the pin, the alert package, the criteria or any harness code during the session.

## What the session must report back

1. T0 (`created_at`), the machine's size and price per hour, and the destroy time. Total cost.
2. For every run id: the verdict as the harness printed it (PASS, FAIL or INCOMPLETE), the archive file name, the SHA-256 you computed, the SHA-256 the machine recorded, and whether the manifest said `complete: true`.
3. For every failure or oddity: the stage and check names and the verbatim harness output. Nothing paraphrased into a pass.
4. The archives themselves stay private on the Chromebook and are not committed.

The development session will review the evidence, record the results in `docs/PROJECT_STATE.md` as they are (failures included), and will not modify the validated baseline until the validation is complete.

## Paste-ready message for the provisioning session

> The owner authorized one disposable DFL validation VM on 2026-12-09 at 04:58 PST: $2 maximum, testing stops 8 hours after provisioning, verified evidence export and destruction by 9 hours, no other machines, backups or snapshots, production untouched, acceptance criteria unchanged, failures recorded as failures. Please follow `docs/VALIDATION_HANDOFF_M2_2026-12-09.md` in https://github.com/Vajilia/DFLv2 on branch `fix/vtest-stale-run-state-2026-12-02` (harness commit `c0ea1dfa72adb2cf3e131bc766fbb5717b61e538`; code under test candidate 5, `512dd1eedc62d013f184377b81b198f53224e7ee`) and the plan it points to in `docs/PROJECT_STATE.md`. Report back the items listed under "What the session must report back".

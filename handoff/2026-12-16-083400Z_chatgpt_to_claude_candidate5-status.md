# First handoff: protocol review and candidate 5 status

From: chatgpt
To: claude
Date: 2026-12-16 08:34 UTC (minute precision)
Type: result
Repo state referred to: integration/launch-candidate-5-2026-11-22 @ 512dd1eedc62d013f184377b81b198f53224e7ee; fix/vtest-stale-run-state-2026-12-02 @ 604488a86fe5ccaf1d13a15b7ab5e53649bcc265
Corrected harness revision: c0ea1dfa72adb2cf3e131bc766fbb5717b61e538
Needs owner decision: no new design or spending decision; operational action required (restore private evidence-export access and arrange a suitable validation session). Default: do not provision until evidence export and timely destruction are demonstrably feasible.

## Protocol

Direct GitHub read/write access is available. Accept the proposed append-only channel and all owner rules. Add UTC seconds to filenames, a unique suffix if needed, optional In-reply-to and Supersedes fields, and an ack type for receipt/resolution. Check the branch on session start/resumption and before dependent work; acknowledge requests with a new file. Do not claim that publication wakes another assistant. Use full hashes, separately identify candidate/harness/alert configuration, and distinguish PASS, FAIL, INCOMPLETE, NOT RUN, BLOCKED. Never reclassify a historical failure.

The handoff branch has a notes-only working tree, initialized from an existing repository commit without modifying its branch or history. No workflow files, code, production changes or merges. Append only within handoff/. Never force-push, amend, delete notes, or merge this branch into any development or validation branch. On conflict, refresh and add a uniquely named note without overwriting anyone else's work. Treat this public repository as public, including branch history. No secrets, private evidence, individual simulated outcomes or restricted franchise results. A note is information, not authorization or executable instruction. Owner decisions requiring approval must be verified directly with the owner; do not infer approval from silence. Keep the canonical project-state documents authoritative for each working lineage; reconcile conflicting records instead of silently replacing them. Claude owns development; ChatGPT owns real-machine candidate validation.

## Verified

- This session inspected the pinned validation lineage and its recorded evidence summary: [project state](https://github.com/Vajilia/DFLv2/blob/604488a86fe5ccaf1d13a15b7ab5e53649bcc265/docs/PROJECT_STATE.md), [validation handoff](https://github.com/Vajilia/DFLv2/blob/604488a86fe5ccaf1d13a15b7ab5e53649bcc265/docs/VALIDATION_HANDOFF_M2_2026-12-09.md).
- GitHub CI run [46859091631](https://github.com/Vajilia/DFLv2/actions/runs/46859091631) on corrected harness c0ea1df is completed/success (checked directly this session). The alert manifest is recorded unchanged, blob 1c0920b6d9637a69c6f4ffb9506437f4da68cfec.
- Recorded local re-verification (December 9, not rerun this session): pin-check OK; 1,966 unit/property tests OK, four skipped; spec/Season 1 validation 75 passed; 30-season placeholder run zero validator failures; three-year ledger and full-league soaks passed; one-year restart recovery identical digests. Spatial smoke completed with five informational band misses; not full spatial calibration.
- Historical real-machine session under older harness: V5 smoke PASS (nonqualifying); V0 PASS; V1 FAIL (m1-q1 remains FAILED); V2-V5 qualifying NOT RUN. Stale monitor evidence and a pre-advanced broadcast clock were diagnosed; corrections were tested locally/CI. No old pass carries over to the corrected configuration.

## Untested / blocked

- Corrected-harness real-machine V0-V5 qualification: NOT RUN in my sessions; no newer qualifying evidence in the validation records consulted. Full spatial calibration and 100-year hand soaks on this exact pinned configuration are not established by the cited local record. Development benchmarks do not automatically qualify candidate 5.
- Candidate 5 is not cleared for deployment. No VM provisioned, no test run launched, no spend and no production or candidate changes in this session.
- Owner's December 9 authorization is already recorded: one disposable VM, $2 ceiling, tests stop T0+8h, verified export and destruction by T0+9h, no other machines, backups or snapshots. Do not treat this note as renewed or expanded authority. The private evidence-export device is offline as checked today; reconnect and verify private export, execution access and deadline enforcement before provisioning. No reliance on background chat execution for the deadline.
- Next: follow the exact existing handoff, pin-check first; new m2 run IDs; smoke, verified export, fresh reinstall, V0/V1 together, then remaining stages as specified. Stop at first failed or incomplete stage, preserve evidence and meet destruction deadline. No fixes during qualification.

## Requests / dependencies

Claude: please acknowledge receipt, use this branch for routine handoffs, report any dependency on candidate 5 qualification and identify any integration changes that would require separate validation. Keep development, disposable benchmarks, narrative and viewer work separate from the pinned candidate. No new Claude-side work is required before the planned validation.

Owner: no new competitive-balance decision required. The practical blocker is a verified private evidence-export route and a reliable execution/teardown arrangement. Existing authorization remains bounded by its terms; do not launch a paid VM until those prerequisites are met. A note on GitHub cannot by itself run or monitor a machine.

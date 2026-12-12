# Century benchmark: review branch and handoff

Owner authorization received in chat: run a disposable 100-season benchmark using existing resources, without additional spending, only if storage and memory allow it. Stop at a verified checkpoint if resources become insufficient. No existing evidence is to be deleted. Do not generate the permanent viewing league, change production or adopt Sacramento's experimental advantage.

## Review change

The existing benchmark runner lacked a free-space check. This branch adds a check before initialization and before each year's execution, with `--reserve-gib` (default 4) and `--year-budget-gib` (default 1). Insufficient space returns exit 3 and emits a capacity-stop record; if a league already exists, it runs the existing verifier first. No data is removed. A verification failure is a failure, not a successful capacity stop.

These defaults are engineering guardrails, **not** a full-project capacity guarantee. Before using the runner for 100 seasons, inspect actual workspace availability and set reserve and budget based on projected growth, temporary files, compressed exports, one consistent backup, and a separate restore destination. Account for free space relative to already-present files, without double-counting. The reported 25–40 GB total excludes potentially simultaneous backup/restore copies and some live broadcast data. Phase the tests rather than keeping unnecessary duplicate derived exports; no evidence may be deleted without authorization. Confirm effective memory limits, including container limits, and verify disposable league identity and a consistent checkpoint before resuming. The year-boundary guard is not a hard mid-year disk quota or memory monitor.

Regression tests cover initial refusal, threshold boundary, invalid arguments, and preservation/verification of an existing checkpoint. Code and tests are in commits ead8398 and 0b303c2. CI run 48948706690 was in progress at handoff; no pass claimed. Review and test before integrating; branch is not merged. Baseline and candidate are untouched.

## Remaining authorized work

- Recalibrate fixed balanced preparation on its own experimental branch, giving precedence to franchise-level objectives, with ordinary league-wide home field, caps, rules, permanent player attributes and determinism preserved. Preregister the new plan; independent spatial confirmation before any adoption. Keep all measured Sacramento results outside the repository and owner-facing reports. No adoption without separate approval.
- Continue the existing disposable benchmark through 100 seasons only after capacity and provenance checks. Measure generation, storage, memory, statistical and narrative exports, playback, backup/restore, and publication scalability. Preserve checkpoints and distinguish measured results from estimates.
- Build a real multiseason narrative journal from verified chronological publication steps, including postseason and Bowl mapping. Generate the eleven outlets' coverage from horizon-limited facts, persist editorial memory, and test future-event mutation, restart, and multiseason continuity.
- Continue viewer functionality on a separate branch with unapproved fallback artwork clearly identified. No production deployment or baseline-gated recording changes.
- Keep the canonical project state on the active development lineage current. This separate review branch deliberately does not edit that file, to avoid conflicting with the development session.

The review session has GitHub access but not the development session's private workspace or saved benchmark league. The owner's connected Desktop Commander device was offline. No long-running benchmark or experiment was launched by this review session. No expenditure.

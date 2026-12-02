# V1 failure on the first candidate-5 session: review of the evidence (2026-12-02)

Sanitized: no host or provider identifiers, no archive digests, no raw journals. The evidence stays private with the owner; this is the record of what it showed.

**Subject.** Session of 2026-11-22/23 on candidate 5 (`512dd1e`), harness revision `ee7bd7e966dc3309c30b8437484c162f39fcc1d3`, one disposable VM, now destroyed. Runs: `m1-v5-smoke` (V5, non-qualifying), then `m1-q1` (qualifying V0, V1). Results as recorded by the harness: V5 smoke **pass**; V0 **pass**; V1 **fail** (`V1.publish.no_trip`, `V1.no_trip`, and `V1.publish.deadline` which was `invalid`); V1 stopped the run, V2 onward never ran. **Those results are historical and stay as recorded.**

## What was verified before analysis

* Both archives' SHA-256 values, computed after transfer to the owner's Chromebook, equal the values the machine recorded (`archive-<run>.json`) and the owner's verification records. Archive exit status 0 for both; both manifests say `complete: true` with nothing missing or not produced.
* Every required item named in each manifest (26 for the smoke, 28 for `m1-q1`) was extracted and its SHA-256 matched. The manifest copies kept beside the archives equal the ones inside as JSON.
* `m1-q1`'s own exit status was 2 (the stage failed); the smoke's was 0.

## Finding

**The `memory_high` record was written during the V5 smoke, 50 minutes before V1 began, by design. V1 counted it because V1 judged the monitor's whole log.**

| Question | Answer from the evidence |
|---|---|
| When was it written? | 04:51:53 UTC on 2026-11-23, in the V5 smoke (the smoke ran 04:42:56 to 04:57:52). `m1-q1` began at 05:41:21; V1's publication phase at 05:42:31. The record is 49 minutes 28 seconds before the run began and 50 minutes 38 seconds before the V1 observation window. |
| Which process wrote it? | The monitor (`source: monitor` in `trips.jsonl`; the failed latch write left a temporary file name that carries the writing process's id, by the writer's own naming rule, and it was the monitor's), the instance that was running during the smoke's `V5.monitor_exit2` scenario. That scenario makes the guard folder immutable and loads the daemon's cgroup with anonymous memory (the harness's own loader, target 178 MB of the 201 MB limit, 5 MB/s). The monitor saw about 188 MB pinned for 60 s, tried to write its latch, could not (Operation not permitted, as designed) and exited with status 2 (the designed exit; the smoke records it as such). The smoke's own record of that scenario carries the same line at the same instant. |
| Is it inside V1's observation window? | **No.** Of the 192 lines of the monitor's log saved with V1, 110 were written before `m1-q1` began (all during the smoke) and 82 after; the only violation line is among the 110; none of the 82 is a violation. `trips.jsonl` has four lines, all from the smoke (three `monitor_silent` from the daemon's own check, which the smoke provokes on purpose, and the `memory_high`). |
| Why did V1 count it? | `stage_v1.run` read `watch.log` whole (`E.summarize_watch(ctx.watch_lines())`). The log is append-only and kept from install on; nothing resets it between runs. Stages V2 to V4 already compare `trips.jsonl` with a snapshot taken at their start (`lifecycle.new_lines`); V1 did not. The earlier qualifying V0-V3 passes were made without a V5 smoke on the same install, so this had never been exercised. |
| Did smoke state contaminate anything else? | **Yes, one more channel: the broadcast clock.** The smoke started the daemon at 04:42:57 and nothing stopped its clock; at V1 the clock stood at 3046 s, past the fixture's first window (starts at 200 s, ends at 878 s). V1 therefore reported the first window as "reached" at once and `V1.publish.deadline` as `invalid` ("earlier segments cannot be judged"): the publication phase did not test publication. The cache-stress phase started at position 5519 s, still before the next window (8300 s), so `V1.separation` was unaffected. |
| Does V1's own window show a candidate problem? | **No.** In V1's window: no latch; no violation line; the workload was real (daemon cgroup at or above 90% of its limit for 2403 s, peak 100%, `memory.events max` rose, `pgscan`+`pgsteal` rose by about 781 million pages); no restart, no OOM event; estimated footprint peak 10.2 MB against a bound of 43 MB (idle 8.8 MB plus the loader's 14.2 MB plus margin); 10 of 10 reclaim probes; 184 of 184 heartbeats with a consistent breakdown; lease never lapsed (smallest margin 85 s); no publish error. |

## Diagnosis

1. **A harness defect, proven:** V1 judged the monitor's lifetime log instead of the log since the stage began, so a trip injected on purpose by an earlier scenario failed it. Of the three failing checks, `V1.publish.no_trip` and `V1.no_trip` are this one record counted twice (once per phase).
2. **A run-order defect, proven:** V1 assumes the daemon's broadcast clock has not yet reached the first window. A V5 smoke run first on the same install leaves the clock running, so V1's publication phase cannot be judged (`V1.publish.deadline`). The harness verdict (`invalid`) was honest, but it was only discovered after about 40 minutes of the stress phase, and **even with the log fix V1 could not have passed on that install**.
3. **No candidate defect is shown.** The candidate-facing checks of V1's cache-stress phase passed. But V1 is **not** a pass for candidate 5: its publication phase has no valid result.

## Correction (harness only; `tools/vtest/evaluate.py`, `tools/vtest/stage_v1.py`; the code under test, criteria and thresholds are unchanged)

* `E.stage_watch(before, after)`: judge only log lines written since a snapshot taken when V1 began. Earlier violation lines are reported in an informational row (`V1.prior_violations_excluded`) and never dropped silently. A violation written inside the stage still fails; if the log is not an extension of the snapshot (rewritten or truncated) nothing is excluded.
* `V1.clock_fresh`: if the clock is already at or past the first window's start when V1 begins, V1 records `invalid` at once, before starting a sampler, probe or dataset, and says how to fix the install. It cannot stop a run that could pass: the later deadline check needs a position below the window start, which this guard also requires.
* Tests: `tests/test_vtest_stale_state.py` (9 tests, made-up records only; red first, commit `c7d40bc`). Replaying the corrected logic over the real saved log (privately): 0 violations judged, the smoke's record listed as excluded, one injected violation inside the window still judged.
* Not changed: `m1-q1` stays FAILED; V1's historical result is not rewritten; the pin gate, `pin-check` and `affected` are untouched. `vtest.py affected --recorded ee7bd7e…` still names V0 to V5 for repeat (a harness file that every stage uses changed), so **no earlier pass carries over**, including this session's V0 and V5 smoke.

## What a correct run looks like

The clock and the monitor's log restart with a fresh install. After the smoke has been archived, exported and verified: `vtest.py teardown --yes` (removes the harness's trees and units, keeps the evidence folder and the export folder), `install`, `install-alerts`, then the qualifying runs. This is the documented way to install again (`tools/vtest/README.md`); it was **not exercised after a run** in this review. The evidence from the smoke must be exported before teardown (the machine's `archive-<run>.json` records live in the state folder that teardown removes). Alternatively run the qualifying stages before the smoke.

## Remaining uncertainty

* V1's publication phase has never been judged for candidate 5 (and the candidate-4 history has no V1 with the alert package).
* Stages V2 to V5 have not run on candidate 5 in a qualifying run. V2 to V4 snapshot `trips.jsonl` at their start, so the same defect is not expected there, but no stage after a smoke on one install has been exercised.
* The reinstall-after-a-run path is documented, not exercised in this session.
* One run on one 1-vCPU machine: nothing here bears on the candidate's behaviour on another host.

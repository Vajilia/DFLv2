# Incremental per-event build: design note (not implemented)

Status: **design only, written 2026-12-18. Nothing here is built, tested or proposed for the T1 rehearsal.** It answers one measured problem and states what must be proven before any of it is trusted.

## 1. The problem, with the numbers that exist

At every event the private builder (`tools/broadcast_build.py`, `step_one`) rebuilds from history: the journal from the league (`tools/build_narrative_journal.py`), the statistics release, the transactions release, and the stories (a copy of the journal, truncated to the closed horizon, run through `dflnews.pipeline.run` into a temporary archive, then compared with every committed story).

- Measured on the second-seed T1 run (two seasons): the non-league, non-games overhead per event grows from about 0.1 s (event 14) to about 6 s (event 94), roughly 3 s per season, niced beside another job.
- Measured on the 98-season benchmark (`tools/century_evaluate.py`): one full journal build 101 s, peak 0.97 GB; one full narrative 1,302 s, peak 2.97 GB, 174,639 items; statistics 179 s, 0.8 GB (513 MB retained).
- Linear extrapolation: a few minutes per event by season 100 for the stories alone; with the journal, tens of minutes; and 47 events a season. This is an extrapolation from two seasons plus one century snapshot, not a measurement of a century of per-event builds.

A rehearsal of one or two seasons is unaffected. A long-running league is not possible without the change below.

## 2. What makes resuming possible (read from the code)

- `dflnews/worker.py` holds no state between calls except the slice reader; every call gets its outlet memory from the archive (`Archive.memory(outlet, upto)`), and `pipeline.run` visits units in history order: week trades, then per segment each game, then the week summary; after a season's last week the season close. Items are appended once, in order.
- The closed slice is append-only by construction (the seal): rows below the closure never change. So the slice file the worker reads can be kept and only extended.
- A unit's output depends only on the slice up to the unit's horizon and on the archive memory before it.

## 3. Proposal

1. **Resumable stories.** Keep a persistent per-league narrative archive and slice file under the private store (committed with the event record: item count, last unit key, archive digest, slice row count and digest). At event N: verify the persistent slice equals the closed journal's prefix (count and digest, as `committed_closed_rows` already does), extend it with the newly closed rows, skip every unit whose closing horizon is already below the recorded unit key, run only the units that the new closure completes, append the items. A unit is eligible only when its whole horizon is below the closure, as today.
2. **Equivalence is the whole proof.** The resumed archive must equal a from-scratch run over the same closed slice, item for item and byte for byte, for every event of a real season, across a restart between any two events, across a season turn, and with a killed builder at each phase (the existing fault hooks). Until that is shown on real seeds, the from-scratch path stays the reference and runs periodically as an audit (for example at every year close).
3. **Journal and statistics.** Same pattern, separately: append the new closed rows to the persistent journal instead of rebuilding it (the seal already requires the old rows to be byte-identical, so a rebuild is pure verification cost), and keep statistics as cumulative with a new release per event. Not designed in detail here; the journal rebuild is 101 s at a century, which is smaller than the narrative but still per event.
4. **Verification cost.** Keep a cheap per-event check (row count, digest, last unit key) and a full audit at season boundaries; report both.

## 4. Risks

- A resumed run that differs from a from-scratch run is silent history divergence, the worst failure for a league that must be a single history. The audit and the equivalence tests are the guard; no resume path without them.
- Archive memory (`Archive.memory`) may itself scan history; its cost must be measured before assuming the resume is cheap.
- A persistent slice or archive is private state that a crash can leave half written; it needs the same atomic-commit discipline as the honors files (named by a committed record, digest verified, orphans ignored).
- Not decided here: whether to retain every per-event statistics release (513 MB at the century for the final state alone; per-event releases multiply that) or keep a bounded window.

## 5. What this note does not do

It does not change `src/dfl`, `data` or candidate 5, does not change league rules, and does not authorize or schedule any work; it is for ChatGPT's review and ordering.

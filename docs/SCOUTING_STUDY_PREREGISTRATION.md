# Sacramento scouting advantage: pre-registration

Status: **proposed design; experiment branch `experiment/sacramento-scouting-2026-12-09` (from candidate 5, `512dd1e`); not merged; nothing adopted.** Written before any confirmatory run. Failed or null results will be reported as such.

## Question

Can Sacramento get a *meaningful but not guaranteed* competitive edge from better institutional scouting, with the ordinary salary cap and gameplay unchanged? What is the smallest scouting advantage that does it?

## What "scouting accuracy" means in the engine today

A club never sees a player's true overall. Its estimate is `true overall + position bias + error` (`World.view`, Edition 8.21). The error is one fixed draw per club, player and league year: `sd = 6.0 / sqrt(1 + 0.7 × credited seasons)`, scaled by the club's general manager's evaluation rating (±50%), by 0.6 for the club's own players, and never below 1.0. Clubs choose draftees, free agents, releases and trades by this estimate.

**The advantage tested:** a per-club factor `m` on that error (`sd *= m`, before the floor of 1.0). `m = 1.0` is today's league; `m = 0.5` halves Sacramento's evaluation error. The random draw `z` is keyed by seed, club, player and year, so it is identical across arms; only its scale changes. Nothing else changes: cap, rules, engine, other clubs, position bias (a further decision: this study leaves Sacramento's bias toward overrating passers, backs and receivers untouched).

Not changed: how clubs judge coaches and general managers (a separate error in `coaching.py` and `governance.py`).

## Implementation (experiment branch only)

`World.scout_mult` (default empty) and `Universe(scouting_edge={"Sacramento": m})`. Default behavior is unchanged; a test will confirm that a league without the option is identical to candidate 5. The multiplier lives on the league object, so it is persisted in snapshots; it would need a neutral-format field before any adoption.

## A league rule that matters here

The last-place club of each division is **exiled**: it sits out the next regular season as the ambassador (design document, "Exile and seeds"). So 40 of 48 clubs play each year, and Sacramento's participation itself depends on how it finished. A better-scouted Sacramento should be exiled less often, which is part of the advantage. This is recorded in the measurements below. (Found when the first stage-1 attempt crashed in a year Sacramento did not play; that attempt's output was discarded unread, and the harness was corrected before any result was looked at.)

## Design

* **Arms:** `m` = 1.0 (control), 0.8, 0.7, 0.6, 0.5. Staged: stage 1 runs 1.0 and 0.5 only (the largest effect). If stage 1 shows no detectable gain, the other arms are not run and I report that scouting accuracy alone is too weak a lever.
* **Leagues:** disposable, shipped rules (`profile "tight"`, standard cap), play-level engine for speed (about 26 s per league year versus much more for the 22-player engine; a confirmation on the default engine at the final recommended setting is part of the plan). Seeds are 910001 and up for stage 1, 930001 and up for independent validation, and are not the viewing league's seed. Raw files stay outside the repository.
* **Pairing:** the same seed in every arm.
* **Horizon:** 8 league years per league; first 2 are burn-in (the edge builds as drafts and signings accumulate); analysis uses years 3 to 8.
* **Sample:** stage 1: 24 seeds per arm. Validation: 24 fresh seeds for the recommended setting and the control.
* **Reporting:** aggregates only (means over seeds and years, paired differences, bootstrap 95% intervals over seeds, shares of leagues). No individual league's seasons are printed or committed.

## Measurements (per analysis year, Sacramento)

Win percentage in years Sacramento plays the regular season; playoff appearance and title per league year (an exile year counts as neither); exile rate; share of years played; strength gap (the mean true rating of the best starters, minus the league mean). Balance checks: league-wide standard deviation of win percentage; mean win percentage of the other 47 clubs.

## Decision criteria, set now

"Meaningful": paired gain in mean win percentage (years played) of at least **+3.0 points** with a 95% interval above zero, **and** a paired gain in playoff rate (per league year) of at least **+8 points**. The exile-rate change is reported alongside; it supports the result but is not a separate criterion.
"Not guaranteed": in the arm, Sacramento's title rate is at most **20% per year**, its playoff rate is at most **80%**, and at most **10%** of leagues have a mean win percentage of 75% or higher.
"Smallest effective": the largest `m` (least advantage) that meets both on stage-1 data and again on the independent validation seeds. If none does, no setting is recommended, and I say so. If the effect appears only at an `m` that breaks "not guaranteed", I say that too.
These thresholds are my proposal; change any of them before the confirmatory run and I will use yours.

## Known limits

The engine's play-level mode is a proxy for the default 22-player engine. Eight years is short for an edge that compounds. Sacramento's scouting edge could be partly offset by its own GM's evaluation rating and by position bias. A scouting error only matters when the club has choices to make, so the gain may be small; a null result would be informative.

## Not done

Adoption. After the recommendation I stop and wait for your approval; an adopted setting would then go through regression testing and revalidation on a new candidate.

## Addendum, 2026-12-10: the owner's calibration targets (kept separate from the criteria above)

The owner's direction of 2026-12-10 gives calibration **targets**, not rigid thresholds for a small sample: Sacramento's average regular-season win percentage 50 to 60 percent; annual title probability about 7 percent; exile frequency below the league average (one club in six is exiled each year, 16.7 percent, so about one in six clubs sits out); salary cap and gameplay unchanged. A title rate of 20 percent was called far too dominant.

How this relates to what was registered above, stated plainly so the experiment is not redefined after the fact:

* The **original criteria stand as registered**: "meaningful" (win percentage +3.0 points with an interval above zero, and playoff rate +8 points) and "not guaranteed" (title rate at most 20 percent, playoff rate at most 80 percent, at most 10 percent of leagues at 75 percent or better). They are evaluated on stage-1 and validation data exactly as written, and the outcome against them is reported as such, including a failure.
* The owner targets are a **second, separate reading** of the same data. The 20 percent bound registered above is far looser than the owner's view of acceptable (7 percent target), so a setting can pass "not guaranteed" and still miss the owner's targets. Both readings are reported side by side; neither replaces the other.
* With 24 seeds per arm and 6 analysis years, a title rate near 7 percent is estimated from roughly 144 league years per arm, which gives an interval of several points either side. That is too wide to tune to a target, so the intended path is: report stage 1 with its uncertainty, then run further independent seeds (930001 and up) and a longer horizon at the arms of interest, and recommend the smallest multiplier whose interval is consistent with the targets. If the data cannot separate candidate multipliers, I say so rather than choosing one.
* Confirmation on the default 22-player engine at the recommended setting is still required before adoption, and aggregates only are reported (no individual simulated season is described).
* Nothing is adopted without the owner's final approval.


## Addendum 2026-12-10 (owner update)

Calibration targets now stated by the owner: regular-season win rate 50-60%, annual title probability about 7%, exile frequency below the league average, ordinary cap and gameplay rules unchanged. Natural volatility (title clusters, droughts, losing seasons, exile and rebuilding) is acceptable; no corrective mechanism may steer Sacramento toward preset outcomes. Owner-facing reports are limited to five qualitative answers (see `docs/SCOUTING_STATUS_OWNER.md`). The original criteria above are unchanged.

Second addendum 2026-12-10: results are no longer committed; detailed results are kept privately outside the repository (git history of this branch still contains the Stage 1 write-up and is not rewritten). Conclusions are reported with the vocabulary in `docs/SCOUTING_STATUS_OWNER.md`, and every analysis is labelled as the pre-registered primary, the independent validation, or exploratory. The original criteria remain untouched.

## Third addendum 2026-12-10: revised owner target (recorded before any Stage 2 result was examined)

Three layers are kept distinct:

1. **Original pre-registration** (above): criteria unchanged and never altered.
2. **Owner targets of 2026-12-09/10 (`owner-2026-12-10a`):** win rate 50-60%, title probability "about 7%", exile frequency below league average. The report tool first read "about 7%" strictly, as the interval needing to include exactly 7%.
3. **Owner clarification (`owner-2026-12-10b`, effective from this commit):** annual title probability target is a range of **5-9%, centred on 7%**. A title target is missed only if its interval lies wholly outside 5-9%, and met only if wholly inside it; otherwise undetermined. The other targets are unchanged.

Consequences recorded for honesty: Stage 1 was analysed before this clarification, under reading (a). Re-reading Stage 1 under (b) changes only the objectives answer (from "no, marginally, on one target" to "undetermined"); the conclusion about the mechanism (inconclusive) and the recommendation (no adoption) do not change. The Stage 1 re-read is therefore post hoc with respect to the target and is labelled as such. Stage 2 is analysed under (b) only, with no Stage 2 data examined before this commit. The tool prints which target version each report used.

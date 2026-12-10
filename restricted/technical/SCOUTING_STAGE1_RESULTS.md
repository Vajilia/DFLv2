> **RESTRICTED - TECHNICAL USE ONLY. Owner asked on 2026-12-10 not to see Sacramento's exact rates, frequencies or individual outcomes. Do not quote this file in owner-facing reports or progress summaries.**

# Stage 1 results (2026-12-10): aggregates only

Pre-registered design (`SCOUTING_STUDY_PREREGISTRATION.md`): arms 1.0 (control) and 0.5, seeds 910001 to 910024, play-level engine, 8 league years with the first 2 as burn-in (6 analysis years per league), paired by seed, bootstrap 95% intervals over seeds. Nothing was looked at before all 48 leagues finished, and the report was run once. Raw files are outside the repository; no individual league or season is described here.

| Measure (Sacramento, years 3 to 8) | Control (1.0) | Halved scouting error (0.5) | Paired difference, 95% interval |
|---|---|---|---|
| Win percentage, in years she plays | 52.2% | 55.9% | +3.7 points, [-1.5, +9.2] |
| Playoff rate (per league year) | 34.7% | 42.4% | +7.6 points, [-5.6, +20.8] |
| Title rate (per league year) | 4.9% | 2.8% | -2.1 points, [-7.6, +3.5] |
| Exile rate | 12.5% | 9.0% | -3.5 points, [-9.7, +2.8] |
| Strength gap (best starters' true rating minus league mean) | 0.05 | 0.62 | +0.57, [+0.34, +0.79] |
| Share of years played | 87.5% | 91.0% | |
| Leagues with mean win percentage at or above 75% | 0% | 4.2% | |
| Leagues never in the playoffs in the window | 4.2% | 12.5% | |
| League-wide standard deviation of win percentage | 0.197 | 0.194 | |

## Against the original, pre-registered criteria (unchanged)

* **"Meaningful" (win percentage +3.0 points with the interval above zero, and playoff rate +8 points): not met.** The win-percentage gain (+3.7) is above 3.0 but its interval includes zero; the playoff gain (+7.6) is below 8 and its interval includes zero.
* **"Not guaranteed": met** (title rate 2.8% against a 20% bound, playoff rate 42% against 80%, 4.2% of leagues at 75% or better against 10%).
* The strongest arm registered (0.5) therefore shows **no detectable gain** on the registered measures. The pre-registered consequence is that the other arms (0.8, 0.7, 0.6) are not run, and the finding is that scouting accuracy alone, at the strongest setting registered, is a weak lever on results at this sample size.

## Against the owner's calibration targets (a separate reading)

* Win percentage 50 to 60%: **control already sits at 52.2%** and the 0.5 arm at 55.9%. Both are inside the range.
* Title probability about 7%: control 4.9% and the 0.5 arm 2.8%. With 144 league years per arm (7 titles and 4), a title rate near 7% cannot be told from 3% or 10%. **Neither reading is evidence about the target.**
* Exile below the league average (one in six, 16.7%): control 12.5%, 0.5 arm 9.0%. Both below, with wide intervals.

## What this does and does not show

* Halving Sacramento's scouting error does improve the quality of her best starters (the strength gap rises by about 0.6, interval clear of zero), so the mechanism works. How much that improves results is not resolved: the intervals are wide (a gain of anything from slightly negative to about +9 points of win percentage is consistent with the data).
* The control arm is an ordinary club (52% wins, 5% titles on a noisy estimate), so the owner's win-percentage and exile targets say little by themselves; the title target is the informative one, and it is the one this sample cannot resolve.
* Power: the per-seed differences have a standard deviation of roughly 14 points of win percentage, so seeing a +3.7 gain with 80% power takes on the order of 100 seeds, not 24. Longer horizons help less than more seeds because the variation is mostly between leagues.
* The play-level engine is a proxy. Nothing here has been run on the default 22-player engine.

## Next step (within the owner's authorization, compute only)

Stage 2 runs 48 fresh seeds (930001 to 930048) for the control and the 0.5 arm at the registered horizon, so the two samples can be pooled for 72 seeds in total. Stage 1 and stage 2 will be reported separately and pooled. If a pooled gain is still not detectable, the honest conclusion will be that scouting accuracy alone cannot deliver a meaningful, bounded advantage and a different lever would be needed, which is a design decision for the owner. Nothing is adopted.

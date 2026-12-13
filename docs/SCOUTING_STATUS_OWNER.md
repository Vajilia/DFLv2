# Sacramento scouting study: owner-facing status (spoiler-free)

Updated 2026-12-10. This file never contains Sacramento's exact win rates, title frequencies, exile rates or individual simulated outcomes. Detailed results are kept privately **outside this repository**.

## Current answers (Stage 1, pre-registered analysis)

| Question | Answer |
|---|---|
| Is the mechanism effective? | **Inconclusive.** Not enough evidence either way. |
| Does it broadly satisfy the owner's objectives? | Cannot be determined yet (read under the 5-9% title range recorded before Stage 2 was examined; under the earlier strict reading of 'about 7%' it was a marginal no on one target). |
| Is the evidence reliable? | No. Stage 1 had too few seeds. |
| Is more testing necessary? | Yes. Stage 2 (48 new independent paired seeds) is running. |
| Recommend adoption? | No. Nothing is adopted without the owner's final approval. |

## Vocabulary for conclusions

* **Inconclusive:** insufficient evidence to determine effectiveness.
* **Insufficient:** evidence suggests an advantage, but not one that meets the objectives.
* **Ineffective:** sufficient evidence of no meaningful advantage under the tested conditions.
* Also used: **effective** (advantage evident and objectives broadly met) and **excessive** (advantage evident and stronger than the target range).

These reading rules are conventions of the reporting tool, written after the pre-registration and not part of it. The pre-registered criteria are unchanged and are not altered retrospectively.

## What counts as validated

* Stage 1 (seeds 910001-910024) is the pre-registered primary analysis.
* Stage 2 (seeds 930001-930048) is the independent validation. It is analysed on its own (`--analysis stage2-independent-validation`).
* A pooled analysis of both is exploratory, because Stage 2 was sized after seeing Stage 1 (`--analysis pooled-exploratory`).

## Statistical treatment

Seasons within one simulated league are correlated, so a season is never treated as an independent observation. Every interval resamples whole leagues (paired by seed between arms). For the rare title event, the interval used is the wider of the league-level interval and the exact binomial interval that would hold if seasons were independent. Within-league dependence is measured (private detail file) and was weak in Stage 1. A target counts as missed only if its interval lies wholly outside it, and as met only if wholly inside it. The title target is the range 5-9% (owner clarification of 2026-12-10, recorded before Stage 2 was examined).

## Process rules

Reports come from `tools/scouting_study.py report`, which prints only the answers above. Detail goes to a private path outside the repository via `--detail-out`, and the tool refuses a path inside the repository. If scouting alone proves insufficient, structural alternatives are proposed before anything is implemented. Any recommended mechanism is confirmed on the default spatial engine before adoption. No corrective mechanism steers Sacramento toward preset outcomes.

## Status: discontinued, 2026-12-12

The owner withdrew Sacramento's competitive advantage. This branch is preserved for historical reference only; it must not be merged or imported into the production engine.

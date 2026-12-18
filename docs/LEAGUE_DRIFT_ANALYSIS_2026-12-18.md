# League-wide drift in the century benchmark (47 closed seasons, 2026-12-18)

League-wide quantities only (regular-season games, 360 a season, disposable league seed 970001). Measured with `tools/century_check.py` (`league_trend`) and checked by an independent pass over the archive. The 100-season figures will replace these when the run ends.

## What the first look said, and why it was too simple

The first-third against last-third comparison reported plays per game +2.8 standard errors at 41 seasons and +4.1 at 47. Taken alone that reads as an unbounded drift. It is not:

| Quantity per game | whole-history slope | second-half slope | 5-season block means (first to last) |
|---|---|---|---|
| Plays | +0.016 / season (t 3.4) | flat (t -0.5) | 119.7, 119.5, 120.0, 120.2, 120.5, 120.2, 120.2, 120.3, 120.3, 120.3 |
| Drives | +0.015 (t 4.3) | +0.019 (t 2.1) | 23.7 ... 24.3 |
| Sacks | +0.013 (t 4.1) | +0.023 (t 2.4) | 5.3 ... 6.0 |
| Punts | +0.015 (t 2.9) | +0.041 (t 3.2) | 11.0 ... 11.4 |
| Third-down attempts | +0.012 (t 2.8) | +0.034 (t 3.0) | 25.1 ... 25.5 |
| Passing yards | -0.37 (t -2.6) | -0.86 (t -2.2) | 463 ... 450 |
| Points (both teams) | -0.02 (t -1.1) | - | 39.8, 39.9, 41.2, 42.4, 40.9, 41.8, 42.1, 39.7, 38.2, 39.7 |

(t values come from an ordinary line through the season means; seasons are not independent, so they overstate certainty. Block means differ by far more than their sampling error, about 0.15 for a five-season mean of plays or sacks, about 0.35 for points.)

## Findings

1. **Plays per game: settled, not drifting.** It rose about 0.6 plays (0.5%) over the first two decades from the founding state and has been flat since (second-half slope -0.0075 +/- 0.014 per season). Magnitude 0.6 plays on a game standard deviation of 6.2 (0.1 standard deviation); practically negligible. The original "drift" flag is an equilibration signature. `century_check` now reports a second-half slope so this is visible directly.
2. **Real, continuing movement elsewhere.** Sacks per game rose from about 5.3 to 6.0 (+14%), with drives, punts and third-down attempts up a few percent and passing yards down about 3%. The movement is in the second half too. It is small per season but if linear would reach roughly +25% sacks by season 100. This is a pass-defence or pass-protection balance drifting, not a pace change.
3. **The scoring environment varies by era.** Points per game (both teams) moved from about 40 to about 42 over seasons 11-35 and back to 38-40 since, a swing of about 10% at multi-decade scale, well beyond sampling error. Whether that is wanted (eras) or a balance defect is a league-concept question for the owner, not an engineering one.
4. **Cause not yet identified.** Candidates: the age and quality profile of the league's players by position as the founding cohort turns over, coach and general-manager quality turnover, and the free-agency and draft dynamics. The identity snapshots the benchmark now takes at each year close also record league-wide position means (count, mean overall, mean age of rostered players), starting with season 48, so these can be compared with the outcome series. Earlier years cannot be backfilled.

## Recommendation (no engine change)

- Do not change the engine for any of this. Candidate 5 is frozen and nothing here is a defect in a rule or a calculation: the continuity checks (scores, totals, calendars) are clean.
- Wait for 100 seasons. Then (a) report whether sacks, drives, punts and passing yards keep moving, level off or oscillate like points, (b) relate them to the position-level means from the ledger, (c) put a one-page choice in front of the owner only if a balance quantity leaves a band that the owner considers acceptable (the band is not defined yet; proposing one is the owner's call).
- Treat plays-per-game drift as closed unless the second-half slope becomes significant at 100 seasons.

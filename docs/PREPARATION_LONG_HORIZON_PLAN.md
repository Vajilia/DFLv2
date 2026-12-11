# Balanced institutional preparation: long-horizon plan (fixed before any long-horizon result exists)

Experimental branch `experiment/institutional-preparation-2026-12-10`. Written 2026-12-10, after the owner's decision to prioritise balanced preparation. No long-horizon league has been run. Nothing is adopted; the viewing league is never used.

## Order of work (owner's priorities)

1. Spatial-engine home-field measurement (league-wide). 2. Balanced preparation calibration in the spatial engine, existing caps preserved. 3. The remaining scouting Stage 2. 4. Long-horizon competitive-balance tests. 5. Controlled multiseason benchmarks. A queue (`tools/spatial_queue.py`) runs stages 1 to 3 in that order on the resumable runner; benchmarks take the runner's lease so nothing competes.

## Spatial calibration (stage 2 above)

* Balanced only: the edge is split evenly between the club's offense and the opponent's offense. Dose-response at three strengths and the three venues, paired seeds, coaching tiers within 1.5 standard deviations of the generated coordinator ratings, many independent seeds. The strengths for the owner's net-margin targets are solved with the *measured* spatial home-field advantage (extra needed = target minus the normal club's margin), then checked in a separate validation sample.
* **Caps are kept.** The engine counts, for every prepared play, how much of the intended edge survives the ±1 limit, so a shortfall can be traced to the cap before anything is proposed. If the cap prevents the targets, the interaction is investigated and reported; the cap is not raised or bypassed.
* Distortion checks: rushing and passing effectiveness, defensive effectiveness, turnovers, penalties, sacks, injuries, positional importance (margin against each unit's rating), coaching effectiveness, roster strength (weak, average, strong), and league balance. Sacramento must remain able to win through whatever philosophy its personnel and staff support, so no mechanism may favour a style.

## Long-horizon design (stage 4), same logic as the scouting study

* **Arms:** control (no preparation, no scouting) and balanced preparation at the fixed strengths approved after calibration. Scouting is not combined. If balanced preparation alone meets the objectives, scouting development is discontinued (owner's preference); a combined arm is run only if preparation alone falls short and the owner agrees.
* **Seeds and pairing:** paired independent seeds, disposable leagues, never the viewing league's seed. Eight analysed seasons per league after a burn-in. Stage A (primary) and Stage B (independent validation on fresh seeds), analysed separately; pooling is exploratory only.
* **Engine:** the spatial engine is far too slow to play full leagues for many seeds (a single spatial season is of the order of an hour of CPU). The long-horizon runs use the play-level engine as a proxy, with the preparation strength recalibrated *in that engine* to the same game-level margins, exactly as the scouting study used the play-level proxy. A small number of full spatial leagues then confirm the result. Any compute option beyond the two cores needs the owner's approval with a figure.
* **Statistics:** the league is the unit (seasons within a league are correlated); intervals resample leagues, and for rare events the wider of the league-level and exact-binomial intervals is used.
* **Targets, read as the owner stated them:** average regular-season win rate within 50-60%; annual title probability within 5-9% (centred on 7%); exile frequency below the league average; natural volatility (title clusters, droughts, losing seasons, rebuilding, occasional exile); cap rules and permanent player attributes unchanged. A target counts as missed only if its interval lies wholly outside it and as met only if wholly inside it.
* **Conclusion words:** inconclusive, insufficient, ineffective (plus effective and excessive), fixed before results.
* **Fixed once approved:** no dynamic adjustment of any kind in response to Sacramento's results. Calibrating the underlying advantage, not engineering outcomes.
* **Reporting:** owner-facing answers only (effective, meets objectives, reliable evidence, more testing, adopt); detailed results private, outside the repository, with a hash manifest committed.

## Safeguards

Default gameplay is bit-identical with the switch off (hash-checked against candidate 5); the switch is on this branch only; deterministic by seed; all runs resumable and checkpointed.

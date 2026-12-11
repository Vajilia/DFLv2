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


## Addendum 2026-12-11: play-level calibration done, stage design and reading rules (fixed BEFORE any league result exists)

* **Play-level calibration** (realistic coaching tiers, 12,800 validation pairs per venue, targets from the measured play-level home field): the extra margins at the solved strengths agree with the net-margin targets within about 0.3 points at every venue (away is slightly above its target, about two standard errors). The strengths were not retuned. They are a fixed property of the club in every league run: home 0.458 z, away 0.650 z, neutral 0.354 z, split evenly between own offense and the opponent's offense (the balanced mechanism). These are calibration parameters, not outcomes.
* **Treated arm** (`tools/preparation_study.py`, arm code 0.5): Sacramento carries those strengths in every game she plays, regular season and postseason, for the whole run. Nothing is adjusted from results. Control arm (code 1.0) is the shipped league. A control league made by `scouting_study.py` is the same league, so controls for seeds 930001-930048 already exist and are reused (checked: a control rerun reproduces the stored league exactly).
* **Stage A** (analysis label `stage1-preregistered`, meaning the first, primary stage of this study): seeds 930001-930048, treated arm new, controls reused, 8 years per league with burn-in 2.
* **Stage B** (`stage2-independent-validation`): fresh seeds 950001-950096, both arms, same rules, analysed alone. Pooling is labelled exploratory. Stage B is larger because a title rate has to be pinned inside a 4-point band, which needs on the order of a thousand analysed seasons.
* **Reading rules**: the tested report of the scouting study, unchanged (league is the unit; the title interval is the wider of the league-level bootstrap and the exact binomial interval; win rate within 50-60%, exile below 1/6, title within 5-9%; "no" only if an interval lies wholly outside, "yes" only if wholly inside; effective, excessive, insufficient, ineffective, inconclusive). No threshold or criterion will be changed after results.
* **Spoiler-free**: the report prints only verdict words; detail goes to a private path outside the repository.
* **Confirmation in the default spatial engine** (priority 3) happens after the play-level result: a smaller set of full spatial leagues at the same fixed strengths (fewer, because a spatial season is far slower), analysed with the same rules and labelled as confirmation. No adoption recommendation before that.

## Addendum 2026-12-11 (later): Stage A read, Stage B enlarged (decided before any Stage B league was examined)

* Stage A (48 paired leagues, label `stage1-preregistered`) is done. Its verdict words: mechanism inconclusive, objectives undetermined, evidence insufficient, more testing yes, adoption no. It was expected: 48 leagues cannot pin a rare title rate inside a 4-point band. A plumbing check, which reads no outcomes, confirmed that preparation is applied in Sacramento's games (non-zero preparation edges are counted on her snaps and on no one else's).
* **Stage B is enlarged from 96 to 176 paired leagues** (seeds 950001-950176; both arms). Reason: with 6 analysed seasons per league, the exact binomial interval for a title rate near 7% is narrower than the 4-point target band only after roughly 1,000 analysed seasons, i.e. about 170 leagues. This changes the sample size only; no reading rule, target or threshold changes. It is recorded before any Stage B league was analysed.
* Stage B is analysed alone (`stage2-independent-validation`); anything pooled with Stage A is exploratory.

## Result record 2026-12-12 (qualitative; numbers private)

* **Stage B alone, independent validation** (176 paired fresh leagues, 6 analysed seasons each, fixed strengths, reading rules as written above): mechanism **inconclusive**, objectives **undetermined**, evidence **insufficient**, more testing yes, adoption **no**.
* **Pooled Stage A + B (exploratory; not validation):** mechanism **insufficient** (an advantage is evident but the objectives are not all met), objectives **no**, evidence sufficient for that reading, adoption **no**.
* Reading: the mechanism does what it was built to do at the game level (the advantage is evident), but the pooled evidence says the set of targets is not met by this mechanism alone. This is a conflict between targets and franchise-level outcomes, not a defect found in the engine; it is a competitive-balance question for the owner. Detail stays private. No criterion was changed after any result.
* **Open decisions for the owner** (not made here): which target takes precedence when the net-margin interpretation and the franchise-level targets disagree, and whether to test any different fixed advantage. Neither is adopted or tested without that decision.
* The spatial-engine league-level confirmation was not started: confirming a league-level result that is already short of the targets would spend compute without informing the decision.

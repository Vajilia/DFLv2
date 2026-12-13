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

## Plan v2, 2026-12-11 (written before any v2 league exists; owner decision of that date)

**Owner decision:** the franchise-level objectives take precedence over the net +3 margin, which was a calibration instrument. Objectives: average regular-season winning percentage 50-60%; annual title probability centred on 7% (range 5-9%); exile frequency below the league average; natural volatility. Authorized: further experimental recalibration of the fixed balanced preparation mechanism, different fixed strengths and venue distributions, league-wide home field unchanged, caps, salary cap, permanent attributes and determinism preserved; smallest effective intervention preferred; no assumption that "more" is the answer; practical, not exact, precision; the final mechanism must be confirmed in the default spatial engine; nothing is adopted without the owner's approval; the reports stay spoiler-free (no statement of which objective is missed, in which direction or by how much).

**Honest disclosure of what the designer knows.** Before writing this plan I had read the private detail of Stage B and the pooled analysis. That informs which region of the design space is plausible, so the v2 exploratory arms below are NOT a blind test; they are exploratory calibration. Independent validation uses a separate stage (below). The arms deliberately span both directions and a venue redistribution, so the evidence, not my prior, picks the direction.

**Family.** Balanced preparation, split evenly between the club's offense and the opponent's offense, fixed for every league and game. A setting is a triple of per-venue strengths (home, away, neutral) in z. The reference vector B is the Stage A/B setting (home 0.458, away 0.650, neutral 0.354 in the play-level engine). Because the play-level and spatial engines differ in margin per z, every arm is defined by its multipliers of the reference *game-level margins*, and is converted to z separately for each engine by the same linear dose-response used in the calibration (the spatial conversion repeats the spatial solve with the multiplied margin targets).

**Exploratory arms (play-level league proxy, fresh seeds 960001-960048, treated arm only; the objectives are judged on the treated arm against the owner's absolute targets):**

| Arm | Multipliers of B (home, away, neutral) | Why |
|---|---|---|
| s050 | 0.5, 0.5, 0.5 | the smaller intervention |
| s150 | 1.5, 1.5, 1.5 | a uniformly larger one |
| s200 | 2.0, 2.0, 2.0 | a clearly larger one, to bracket the response |
| skew | 1.5, 0.5, 1.5 | same average strength, redistributed toward home and neutral venues (the postseason and neutral-site games) |

Stage A and B (multiplier 1, all venues) are the existing reference point. 48 leagues per arm, 8 years, burn-in 2, the same seed set for every arm (paired across arms).

**Selection rule, fixed now.** From the exploratory detail (private) take, per arm, the point estimates of the treated club's regular-season win rate, title rate and exile rate (league clustered). Among the scaled arms plus the reference, interpolate linearly in the multiplier for each of the three quantities and take the **smallest multiplier** whose interpolated win rate is within 50-60%, title rate within 5-9% and exile rate below 1/6. If no uniform multiplier satisfies all three, look at the skew arm in the same way. If neither family does, the finding is "not jointly achievable by this mechanism family", reported qualitatively, and nothing is adopted. Ties and near-misses go to the smaller intervention. A chosen setting is rounded to two decimals. The rule uses point estimates because the owner asked for a practical decision, not exact precision; the validation stage supplies the interval.

**Independent validation of the chosen setting:** fresh treated leagues on seeds 950001-950176, with the control leagues that already exist for those seeds (a control league is a function of its seed and the shipped code). This uses a different setting from any earlier arm, and the seeds were not used to choose it, so it is independent of the selection. Analysed alone with the unchanged tested report (`stage2-independent-validation`), reading rules unchanged: "yes" only if an interval lies wholly inside a target, "no" only if wholly outside.

**Spatial confirmation (required before any recommendation):** (1) game-level: solve the chosen venue margins in the spatial engine and validate on fresh pairings (800 pairs per venue) with the existing tool, caps preserved, cap-share counters reported; (2) a modest spatial league sample (12 leagues, 8 years) of the treated arm, checked against the win-rate and exile targets with the same wholly-inside / wholly-outside rule, and reported as unable to resolve the title rate at that size (title confirmation then rests on the game-level margins matching the play-level proxy at every venue). If the cap binds so that the margins cannot be reached, the finding is reported and the caps are not raised.

**Reporting:** the five answers only. No statement of which objective is missed, in which direction, or by how much.

## Execution record, 2026-12-12 (qualitative)

The three uniform exploratory arms (s050, s150, s200; 48 leagues each) completed. The selection rule fixed above was applied to them unchanged, privately. **A uniform multiple of the reference satisfied the rule**, so the skew arm was not needed; it was stopped with its partial files kept. The selected setting is stored privately (strengths file digest prefix `39d67e5532e5efae`); it is not a setting used in any earlier arm and none of the validation seeds was used to choose it. Independent validation has started: treated leagues on seeds 950001-950176 (resumable, 2 workers), to be analysed alone with `--analysis stage2-independent-validation` against the control leagues that already exist for those seeds. The exploratory arms are exploratory calibration, not validation. Nothing is adopted. Owner-facing reporting stays at the five qualitative answers.

## Result of the independent validation and plan v3, 2026-12-12 (qualitative; written before the skew arm is analysed)

**Independent validation of the selected setting** (176 fresh treated leagues on seeds 950001-950176, analysed alone with the unchanged reading rules): mechanism effectiveness **inconclusive**; objectives **undetermined**; evidence **insufficient**; more testing **yes**; adoption **no**. Reported as in earlier analyses; no objective, direction or magnitude is stated.

**What the designer learned about the method (not about Sacramento's outcomes).** The selection rule of plan v2 assumed that each measure moves roughly linearly in the strength multiplier between arms. The validation shows that assumption was not good enough to rely on, so the selected setting must not be treated as calibrated. Disclosure: the designer has now seen the private detail of the validation seeds 950001-950176, so those seeds can no longer serve as an independent validation of anything chosen afterwards.

**Plan v3 (fixed now, before the skew arm is analysed).**

1. The skew arm of plan v2 (seeds 960001-960048, 8 years, treated arm only) is completed from its checkpoint; its partial files are kept and the remaining seeds are run. It was stopped early under the plan's own rule and is resumed because validation showed the uniform family may not be able to satisfy the objectives jointly.
2. After it completes, **no new setting is chosen by interpolation**. The candidate settings are the arms actually run (reference, s050, s150, s200, skew, and the validated-inconclusive setting). A candidate is "promising" only if its own point estimates (treated arm, league-clustered) fall inside all three objective bands. If none is, the result is "not jointly achievable within the families tried" and the next step is a decision for the owner (for example a different mechanism family, or relaxing one objective), not another blind search.
3. A promising candidate gets a **new** independent validation on fresh seeds (never previously analysed), treated leagues with matching controls, analysed alone with unchanged reading rules, before spatial confirmation.
4. Owner-facing reporting remains the five qualitative answers; nothing is adopted.

## Plan v3 outcome, 2026-12-12 (qualitative)

The venue-redistributed (skew) arm is complete (48 leagues, seeds 960001-960048). Plan v3 was applied exactly as written: candidates are only the arms actually run, and a candidate is "promising" only if its own point estimates sit inside all three objective bands. **No arm run is promising.** Result: *not jointly achievable within the families tried* (uniform multiples of the reference strengths, and one venue-redistributed variant).

This is an exploratory finding on 48-league arms, not an independent validation, and it names no objective, direction or magnitude. It does not say whether unmodified Sacramento meets the objectives. Per plan v3 the next step is a decision for the owner on the mechanism family, not another search by the designer. Nothing is adopted; spatial confirmation is not started because there is no validated setting to confirm. Seeds 950001-950176 and 960001-960048 are now spent for any later selection.

## Status: discontinued, 2026-12-12

The owner withdrew Sacramento's competitive advantage. This branch is preserved as historical reference only and must not be merged or imported into the production engine. No further runs, validation or spatial confirmation will be done.

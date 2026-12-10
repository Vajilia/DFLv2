# Institutional preparation advantage: investigation (experimental branch, nothing adopted)

Branch `experiment/institutional-preparation-2026-12-10`, from candidate 5 (`512dd1e`, unmodified). Opened 2026-12-10 on the owner's instruction. The engine, the candidate and the acceptance criteria are untouched. No adoption without the owner's final approval. Detailed Sacramento-specific results, when they exist, stay private outside the repository; owner-facing reports use the five-answer format only.

## 1. What the engine does today (read from the code, not assumed)

* **Home field** is `home_edge = 0.15` z (`data/engine/PARAMS.csv`), applied in `src/dfl/engine/game.py` to the *offense*: `+0.15` when the home club has the ball and `-0.15` when the away club does. A neutral venue sets it to zero (the Diamond Coronation is always neutral). There is no separate defensive bonus.
* **Coaching** enters the same number: `off_coach - def_coach`, each from the staff's scheme and management ratings (`squad.py`, each coach bonus limited to ±0.5, the head coach counting half), so the coaching term alone can reach ±1.5.
* **The edge is capped at ±1 z** (`spatial/sim.py`). Coaching, home field and any new term share that one cap. The second slot of the staff pair (`dc`) is passed but unused.
* **Spatial channels** (`data/engine/spatial/PHYSICS.csv`, spec §10 "Home field and coaching"): each z of edge raises the offense's blocking rating by `edge_eng = 0.8` (in the engagement leverage, `spatial/sim.py`) and removes `edge_perc = 0.6` of the quarterback's read error (`spatial/passplay.py`). This is the mechanism ChatGPT identified. It is real, it already carries home field and coaching, and it acts only on the offense.
* **Play-level engine** uses the same z in the run, pass-completion and interception formulas.

## 2. Measured league-wide home-field advantage (disposable synthetic clubs, league-wide, no club-specific result)

`tools/measure_home_field.py` plays each random pairing at one club's home and at a neutral venue with the same random seed; the neutral game is the paired control.

| Engine | Games | Home margin for equal clubs | Neutral control | Home win rate |
|---|---:|---:|---:|---:|
| Play-level | 30,000 pairs | **+1.52 points** (standard error 0.07) | 0.00 (0.09) | 53.3% |
| Spatial (default for confirmation) | in progress, resumable | pending | pending | pending |

**The engine does not currently produce a three-point home advantage; the play-level engine produces about one and a half.** The home edge acts mostly through rushing (home minus away rushing yards about +10 per game) and, more weakly, passing yards (about +3); the other statistics move little. The placeholder resolver (`src/dfl/resolver.py`) also uses 1.5 points, so 1.5 looks like the intended size.

## 3. The proposed targets, translated into the engine's terms

Net scoring margin against an otherwise equal opponent (owner's table): Sacramento home +4, away +2, neutral +2 (balanced average +3). A normal club, in the same convention, is +3 home, -3 away, 0 neutral. The engine's measured normal club is about **+1.5 home, -1.5 away, 0 neutral**. Sacramento's extra margin over a normal club would therefore have to be:

| Venue | If league home field stays at the engine's measured size | If league home field were raised to 3 |
|---|---:|---:|
| Home | +2.5 | +1 |
| Away | +3.5 | +5 |
| Neutral | +2 | +2 |

**Decision for the owner:** do the Sacramento targets stand as *net margins* (first column; league home field untouched), or as *increments over a three-point home advantage* (second column, which would also change every club's home-field advantage, a league-wide competitive-balance change)? Recommendation: first column, leave league home field alone, and treat the targets as net margins. Nothing changes until you decide.

## 4. Candidate mechanism (smallest and simplest)

A fixed, franchise-level **preparation edge** stored with the franchise's permanent identity data (three numbers: home, away, neutral). It is added to the offense's edge z when that franchise has the ball, through the channel that already exists, so it improves blocking and quarterback reads and adds nothing to the scoreboard. It reads no player, coach, general manager or owner, never changes with results, adds no random draws, and leaves salary cap and permanent player attributes alone. Home and away values differ because the value is chosen by venue.

Open technical questions, all to be tested before any version is proposed:

1. **Size.** If the effect is roughly linear (about 5 points of margin per z of one-sided offensive edge, extrapolated from the league-wide home result above; to be measured, and measured again in the spatial engine), the increments in section 3 call for an offense edge of about 0.4 to 0.7 z, much larger than home field's 0.15. That is the likeliest source of distortion (rushing yards, offensive-line and quarterback importance), and it may press against the ±1 cap when the club also has a strong offensive coach.
2. **Offense only.** The edge helps the club's offense and does nothing for its defense, so Sacramento's advantage would appear as more scoring rather than stingier defense. If that distorts statistics, the alternative is to use the unused `dc` slot (a defensive analogue in the same engagement formula), which needs a small engine change. Test offense-only first; it is the smaller change. How the advantage should *look* to a spectator is the owner's decision.
3. **The cap.** Test with the cap in place and with Sacramento's coaching ratings low, average and high, to see how often the cap removes part of the advantage.
4. **No dynamic adjustment.** Constants only; no feedback from results of any kind (owner's rule).

## 5. Experimental design (after the scouting study completes; nothing here runs on the viewing league's seed)

1. **Calibration at game level.** Paired seeds and identical starting conditions: the same two clubs, the same game seed, with and without the preparation edge, at home, away and neutral. Curve of margin against edge size, per venue, with weak, average and strong rosters (tertiles of club strength) and different opponent and coaching pairings. Play-level first for speed, then the spatial engine for the final confirmation.
2. **Distortion checks.** Compare offensive and defensive statistics, turnovers, sacks, injuries, positional importance (how much offensive-line and quarterback ratings matter) and league-wide balance (spread of win rates, other clubs' records) between arms.
3. **Long horizon.** The paired-league design used for scouting: many independent seeds, many seasons, league-level intervals (seasons within a league are correlated), analysed under the same owner targets (win rate 50-60%, title 5-9%, exile below league average), with fixed reading rules recorded before any result is examined.
4. **Separate, then together.** Scouting and preparation are tested separately; only then a small combined grid to measure their interaction.
5. **Reporting.** Owner-facing: effective, meets objectives, evidence reliable, further testing needed, recommend adoption, plus the three-way conclusion words. Margin curves, win rates, title and exile frequencies stay private.

## 6. Status

Code investigation and the league-wide play-level home-field measurement are done. Spatial home-field measurement is running at low priority and resumes with `python3 -I tools/hfa_spatial_batch.py <private dir> 10 100 <budget seconds>`. No engine change has been made on this branch. The scouting Stage 2 has priority and is not examined.

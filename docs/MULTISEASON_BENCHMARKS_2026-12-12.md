# Multiseason generation and storage benchmarks (disposable league, default spatial engine)

Tool: `tools/benchmark_seasons.py` (resumable; durable `league_store.py` path; per-year lines in a private `bench.jsonl`). League: seed 970001 (disposable; never the viewing league). Machine: 2 cores, otherwise idle during the runs. Archive on, default 22-player spatial engine.

## Result at 1, 3, 10 and 25 seasons (measured)

| Seasons | Wall time so far | Archive (games and traces) | League file |
|---|---|---|---|
| 1 | 8.0 min | 144 MB | 9 MB |
| 3 | 25 min | 430 MB | 17 MB |
| 10 | about 1.4 h | 1.44 GB | 51 MB |
| 25 | about 4.1 h | 3.62 GB | 149 MB |

* Time per season is steady at about 8.3 minutes (one core): 400 games, 4,000 games after 10 seasons, 471,665 recorded traces. Nothing in the first 10 seasons slows a season down.
* Peak memory 356 MB at 10 seasons (205 MB after 1).
* Traces are 85% of the archive (1.23 GB of 1.44 GB at 10 seasons). Game rows are about 5 KB each.
* A restart of the cloud environment killed the run during season 10; the resumed run finished the season, the league verified clean (`verify`: ok, no problems), and the resumed season is excluded from the timing means by the tool.

## Straight-line estimate for 100 seasons (an estimate, to be checked at 25; NOT yet authorized to run)

* Generation: about 14 hours on one core of this machine (about 7 hours if two seasons could run side by side, which a single league cannot).
* Archive: about 14.4 GB. League file: about 0.5 GB at the measured growth (it grows slightly faster than linearly: 4 to 5 MB a season now). Total private storage on the order of 15 GB; this machine has about 58 GB free. No purchase is indicated by these numbers.
* Narrative archive and public feeds are not included (not generated here); the feed and playback exports are separate measurements.

## Not yet measured

25-season milestone (running), narrative generation cost per season, public feed and playback export size per season, restore time from backup at 10 or more seasons, the 100-season run itself (needs the owner's authorization).

## 25-season milestone (2026-12-13)

* 25 seasons, 10,000 games, 3.62 GB archive (3.09 GB of it traces), league file 149 MB; `verify`: ok, no problems.
* **Season time:** about 8.3 minutes up to season 10, then about 10.4 minutes from season 11 on, and flat after that (604 to 659 s through season 25). The step happened exactly where the cloud environment restarted, with no growth afterwards, so it is most likely a slower host, not the league getting bigger. Not proven; a rerun of season 1 on the current host would settle it.
* **Memory** (peak so far): 249 MB at 3 seasons, 340 at 9, 481 at 15, 644 at 25: about 17 MB a season, so roughly 2 GB at 100 seasons (this machine has 64 GB).
* **League file growth is slightly super-linear:** 51 MB at 10, 80 at 15, 112 at 20, 149 at 25 (now about 7 MB a season). A straight line to 100 seasons gives about 0.6 GB; at the current growth rate the figure is closer to 1 to 1.5 GB. Either is small next to the archive.
* **Revised 100-season estimate:** generation about 17 hours at the current host speed (14 hours at the earlier speed); archive about 14.5 GB; league file 1 to 1.5 GB; memory about 2 GB. Still no purchase indicated (56 GB free). Not run; needs the owner's authorization.

## Backup, restore and public exports at 25 seasons (measured 2026-12-13; same disposable league)

* **Backup** (`league_store.py backup-all`, league and archive as a consistent pair, 3.8 GB): 7.5 minutes. **Restore** (`restore-all`): 15 minutes. The restored league's deep digest is identical to the original's (`ad07609...`, 1,175 events), and the digest takes under 4 seconds.
* **Public feed** (`export_public_feed.py`) at 25 seasons: 59 files, 1.1 MB, 1.5 seconds, 263 MB peak memory. Small and not growing meaningfully with the archive.
* **Playback files** (`export_playback.py`, 40 spatial games): 600 KB raw and 166 KB gzipped per game, 0.07 s per game. At 400 games a season that is about 240 MB raw (66 MB gzipped) a season: **24 GB raw or 6.6 GB gzipped for 100 seasons**, the largest public-side item. Playback files are immutable and cannot be re-made from the archive (see `docs/PUBLIC_PLAYBACK_FORMAT.md`), so they count as permanent.
* **Whole-project 100-season total (straight-line estimate):** archive about 14.5 GB + league 1 to 1.5 GB + playback 7 to 24 GB (gzipped or not) + feeds under 1 GB: about 25 to 40 GB, against 56 GB free here. Enough with room to spare if the 100 seasons live on this machine, but only one backup copy would fit beside them, so durable off-machine storage still matters. No purchase is proposed or made.
* Not measured: narrative generation cost per season (the narrative layer is validated on small samples only), live-recording copies the broadcast builder makes, and a full restore test at 100 seasons.

## Narrative generation cost (rough, from the synthetic league; NOT a measurement on the benchmark league)

The narrative layer has no feed from the benchmark league yet (the journal builder for real multiseason leagues is not part of this benchmark), so this uses the test league of `tests/synth_league.py`: 2 seasons of 8 weeks, 384 games, all 11 outlets. Generation took 15 seconds (0.04 s per game), produced 2,036 stories and a 6 MB archive. Scaled to a 400-game season that is about 16 seconds and about 3 MB a season, so **about 30 minutes and about 0.3 GB for 100 seasons**. Real box scores, longer seasons and richer memory will cost more; treat this as a lower bound and re-measure when a real-league journal exists.


## Resume record and harness note (2026-12-16)

* The 100-season run has been interrupted by environment restarts several times (the last recorded closed season is kept each time; `quick_check` was ok on both files after the latest restart). It resumes with `run100.sh` from the last closed season. Closed seasons are never redone; the partly done season is finished by the resumed call and is excluded from timing means.
* Season time is about 11 minutes (CPU time about 99% of wall time). At about season 39 the archive is about 5.5 GB.
* **Harness false positive.** `contaminated` is set when the one-minute load average at the start of a season exceeds 0.5, but that average still contains the previous season's own run (about 1.0), so most seasons were flagged although they ran alone. The harness is left as it is during the run so every season is produced by the same revision; clean seasons are identified by CPU time at least 0.9 of wall time. Fix after the run.
* Real-league narrative generation is now measured (35 seasons, 197 s, see `NARRATIVE_ENGINE.md`); the earlier "not measured" entry is superseded.

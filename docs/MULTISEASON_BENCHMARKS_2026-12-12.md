# Multiseason generation and storage benchmarks (disposable league, default spatial engine)

Tool: `tools/benchmark_seasons.py` (resumable; durable `league_store.py` path; per-year lines in a private `bench.jsonl`). League: seed 970001 (disposable; never the viewing league). Machine: 2 cores, otherwise idle during the runs. Archive on, default 22-player spatial engine.

## Result at 1, 3 and 10 seasons (measured)

| Seasons | Wall time so far | Archive (games and traces) | League file |
|---|---|---|---|
| 1 | 8.0 min | 144 MB | 9 MB |
| 3 | 25 min | 430 MB | 17 MB |
| 10 | about 1.4 h | 1.44 GB | 51 MB |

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

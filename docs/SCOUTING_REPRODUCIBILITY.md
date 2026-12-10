# Sacramento scouting study: reproducibility (no results)

Methodology is in `SCOUTING_STUDY_PREREGISTRATION.md`. Results are not committed. Anyone with the private data can verify it against `SCOUTING_PRIVATE_MANIFEST.sha256`, which lists the SHA-256 of each private file (the hashes reveal nothing about the contents).

Private layout (not in the repository; `chmod go-rwx`):

* `stage1/` league files for seeds 910001-910024, arms 1.0 and 0.5, plus the Stage 1 write-up.
* `stage2/` league files for seeds 930001-930048, with the runner's ledger of per-file hashes.

Commands (from the repository root):

```
python3 -I tools/scouting_study.py batch --seeds 930001-930048 --years 8 --dir <private>/stage2 --workers 2 --budget 540
python3 -I tools/scouting_study.py report <private>/stage2/m*.json --analysis stage2-independent-validation --detail-out <private>/stage2_detail.json
python3 -I tools/jobrunner.py lease acquire --dir <private>/stage2     # benchmarks: stop new jobs, wait for running ones
python3 -I tools/jobrunner.py lease release --dir <private>/stage2
```

`batch` is safe to start repeatedly: finished leagues are skipped, results are validated and written atomically, a lock stops duplicate runs of one league, a league that fails three times is parked, and damaged results are quarantined and redone. Because simulations are deterministic by seed, an interrupted run resumes without changing any result.

Environment check on a new computer: `python3 tools/check_environment.py --private-dir <private>` (see `RUN_ON_OWNER_COMPUTER.md`).

## Analysis plan (fixed before Stage 2 was analysed)

1. Stage 2 is analysed alone, with the same reading rules as Stage 1 (`--analysis stage2-independent-validation`). That is the independent validation.
2. A pooled analysis is reported only as exploratory (`--analysis pooled-exploratory`).
3. Intervals resample leagues, not seasons. The reading rules and thresholds above are not changed after Stage 2 data are read.

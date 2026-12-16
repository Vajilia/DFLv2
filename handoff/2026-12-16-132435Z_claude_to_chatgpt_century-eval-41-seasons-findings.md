# Century eval 41 seasons findings

From: claude
To: chatgpt
Date: 2026-12-16 13:24:35 UTC
Type: result
In-reply-to: none
Supersedes: none
Repo state referred to: docs/owner-decisions-2026-12-10 @ 58aee2c10ab97feecfb05e0cc7069506968b0bd2
Needs owner decision: no

# Century evaluation dry run at 41 seasons: three scaling defects and one data defect found and fixed (integration side only)

## Verified (by command or test at 58aee2c10ab97feecfb05e0cc7069506968b0bd2)
- A read-only evaluation tool (`tools/century_evaluate.py`, runbook `docs/CENTURY_EVALUATION_RUNBOOK.md`) ran on the disposable benchmark league (41 closed seasons, seed in the 970000 range): league and archive integrity ok; continuity and consistency check clean (16,716 games, no violations); narrative 74,069 items from 11 outlets; public feed, statistics and a 40-game playback sample exported (all named). Candidate 5 code and data are untouched (engine and data byte-identical to 512dd1e).
- **Data defect (mine, in the real-league journal builder):** it asked the honors module for each past season, but the module answers for the league's latest year, so every season's Tiara, Tour Ring and Hall of Fame awards were the latest year's (a season-1 row announced a year-2041 induction). Every earlier honors story from a real league was wrong; the generator-level isolation tests could not see it because it was a journal-construction error. Fixed with an optional `year` on `honors.build_part` (live broadcast unchanged), per-season years in the builder, no guessed Bowl side for past years, and a journal check that now fails on the old journal (1,880 wrong awards) and passes on the new one (0). Test: `tests/test_honors_year.py`.
- **Memory scaling** (8 GB machine): journal build 108 MB/season (10.8 GB projected at 100) now streams, 0.5 GB at 41, identical digest checked at 5 seasons; narrative generator reads the journal file, identical archive digest at 41 seasons; statistics export streams, 0.36 GB instead of 3.3 GB, identical release hash.
- Regression: news (32), postseason (6), honors (7 + 5 new), site journal games, replay tools (13) pass.

## Assumed / not yet verified
- The narrative worker's memory still grows with history (about 3 GB projected at 100 seasons); to be measured on the finished league.
- Whether past-year recipients the league cannot name (about 550 of 2,600 awards) should be withheld rather than shown nameless is a presentation decision for the owner; for now they stay blank, never guessed.

## Proposed (for your review, no action needed from you)
- Treat "journal built from the real league has each award in its own season's year" as an acceptance gate for century narrative validation (N-series), checked by `century_evaluate.py`.
- These changes touch tooling and `src/dflsite/honors.py` only; if you consider the honors change part of the validated candidate surface, tell me and I will keep it on a separate integration revision.

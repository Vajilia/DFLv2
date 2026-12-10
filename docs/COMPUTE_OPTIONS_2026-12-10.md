# Compute and execution options (for owner decision; nothing purchased)

Prepared 2026-12-10 after the owner's request to make long experiments reliable. Costs are rough estimates, not quotes; no provider has been priced and nothing has been bought.

## What was fixed with existing resources (no cost)

`tools/jobrunner.py`: checkpoint after every completed simulation (atomic write, validated, hashed in a ledger); damaged results quarantined and redone; locks prevent duplicate work; a job that fails three times is parked; no job starts unless it can finish inside the time budget; a **lease** pauses new jobs and waits for running ones, so timing benchmarks run on an otherwise idle machine. 7 tests. Stage 2 of the Sacramento study runs on it. Interrupted runs resume without changing any result (simulations are deterministic by seed).

## What is still limited

This workspace has 2 cores and its background processes stop soon after a reply ends, so unattended long runs do not survive. Private data is also kept here, which is not guaranteed durable beyond about 30 days.

| Option | Cost | Benefit | Drawback |
|---|---|---|---|
| A. Stay as is; keep jobs running while I work on other tasks | None | Stage 2 needs roughly 2-3 hours of both cores (measured 21 s per simulated year per core) | Stops when I am idle; resume is automatic but needs a new turn |
| B. Scheduled tasks that call `batch --budget 540` on a timer | No cash; uses account usage | Runs without you present | Not yet verified that files persist between scheduled runs; would test first |
| C. Your own computer via the desktop app (repository plus Python) | None | Private data durable on your machine; unattended runs while the computer is on | Needs the app connected and the computer awake |
| D. GitHub Actions | Free for public repositories | Easy | Logs and artifacts of a public repository are public, so unsuitable for private Sacramento data; shared runners give noisy timings |
| E. Small dedicated cloud machine (for example 8 vCPUs) | Roughly a few dollars in total for Stage 2 and the 1-25 season benchmarks, if billed hourly (unverified estimate); 100 seasons needs persistent storage, perhaps 15 GB by my estimate (0.35 MB per game x about 400 games per season x 100), roughly a dollar or two a month | Stage 2 in under an hour; clean, repeatable benchmarks; durable private storage | Spend needs your approval with a figure; the existing validation VM is restricted to validation |

## Recommendation

Do nothing new for now (A). Stage 2 finishes in a few hours of my active time at no cost. If you want durable private storage and unattended runs at no cost, option C is the best next step. Revisit E only before the 100-season benchmark, when I would bring you a priced quote.

# Running experiments on the owner's computer (Option C)

Approved 2026-12-10, subject to verifying compatibility, security and reliable execution. Nothing runs there until every check below passes and the owner has connected a folder.

## What is needed

* The Claude desktop app open on that computer with one dedicated folder added to this chat ("Add folder" in the + menu). Claude can then work only inside that folder.
* Python 3.11 or newer and git. No other packages for the Sacramento study (numpy only for the later 22-player engine). No internet is needed once the repository is cloned.

## Verification before any real run

1. Clone the repository branch into the dedicated folder and create a private results folder **outside** the clone (owner-only permissions).
2. Run `python3 tools/check_environment.py --private-dir <private folder>`. It confirms the Python version, folder permissions, free disk, core count, and that a one-year disposable league is byte-identical to the one recorded on the reference machine. `READY` means results from that computer match results from here.
3. Run the runner tests (`python3 -I tests/test_jobrunner.py`, `python3 -I tests/test_scouting_reporting.py`).
4. Interrupt a short batch on purpose (close the terminal mid-run), start it again, and confirm it resumes without repeating finished leagues.

## Security rules

* Work only inside the connected folder; no administrator rights; nothing installed system-wide.
* Private results stay outside the repository and are never committed. A folder synced to a cloud service (iCloud, OneDrive, Dropbox) is not a good private location unless the owner chooses it.
* No credentials, tokens or accounts are needed or stored. Nothing is uploaded; only code and spoiler-free summaries are pushed to GitHub, from the existing session.
* Claude deletes nothing on that computer without a separate permission prompt.
* The owner-facing five-answer format and the no-viewing-league rule apply unchanged.

## Reliability

* Keep the computer awake and plugged in during a run (macOS: `caffeinate -i`; Windows: set sleep to Never while plugged in).
* Use at most one worker fewer than the number of cores so the owner can keep using the computer; use the lease for timing benchmarks.
* If the computer sleeps or the app closes, `batch` resumes from the last completed league.

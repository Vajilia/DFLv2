# The public journal (`dfl-public-journal`, version 1)

Status: **module and adapter implemented and tested (`src/dflsite/journal.py`); the runner does not write it yet.**

An ordered, append-only record of public facts, each stamped with the publication step at which it may be shown. It exists because the public feed is built from the live league, so the public state of an earlier moment cannot be rebuilt later, and retired players leave the ledger with their names (`docs/LONG_TERM_ARCHITECTURE.md`).

* **Rows:** `n`, `step`, `kind` (`transaction`, `identity`, `award`; game finals and draft picks are added when recorded), `season`, `data`. Unknown keys and hidden-data words are refused.
* **Steps:** `S<season>-W<week>-<slot>`, slots `0pre 1satA 2satN 3sunM 4sunA 5sunE 6mon 7post`. Weeks 97 and 98 are the Ambassador Bowl's close and the year's close.
* **Append only:** a row whose step is earlier than the last is refused.
* **Horizon slice:** `slice_file(src, dest, horizon)` writes a new file that physically holds only rows up to the horizon. Consumers that must not see later data get the slice.
* **Stage 1 adapters:** `from_ledger_events` (public transaction kinds only, public fields only) and `from_honors_docs`. A player with no identity gets a null name, never a guess.
* **Stage 2 (after baseline validation):** the runner writes rows in the same transaction as each event, including draft picks and game finals; identity at first public appearance.

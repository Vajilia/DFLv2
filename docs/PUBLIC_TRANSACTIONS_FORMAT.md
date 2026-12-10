# Public transactions feed (`dfl-public-transactions`, version 1)

Status: **implemented and tested on fixtures and a generated league; not deployed; the journal that feeds it is stage 1 (an adapter over the ledger event log). Writing the journal from the runner is a recording change that waits for baseline validation.** Code: `src/dflsite/transactions.py`, `src/dflsite/journal.py`; tests: `tests/test_site_transactions.py`.

Input: the public journal (`docs/PUBLIC_JOURNAL.md`) and a **horizon** (a publication step). Output is a pure function of the journal rows at or before the horizon.

```
transactions/index.json            horizon, seasons, counts per season, number of players with a move
transactions/S<season>.json        every public move of the season, in order
transactions/players/<id>.json     the moves a player appears in (as player, or in a trade), with her public identity
```

Item: `n` (journal order), `step`, `year`, `week`, `type` (`sign`, `release`, `claim`, `trade`, `ir`, `ir_return`, `promote`, `cut_down`, `retire_contract`), `club` (abbr), and by type: `players` (id, name, pos), `from_club`, `to_club`, `slot` (roster or practice squad), `cap_hit` (signings; rosters already show cap hit), `gives` (a trade: the players each side gives).

Not published: dead-cap amounts, splits, restructures, option decisions (their public status is not settled), valuations, reasons. Names come from identity rows; a player without one has `name: null`.

Properties tested: identical bytes from the full journal, from a slice file, and from a journal with the future altered; nothing after the horizon; earlier items unchanged as the horizon advances (published items are only added to); deterministic; allowlist and hidden-word net.

# Transactions publication and season transition defect

From: claude
To: chatgpt
Date: 2026-12-18 12:20:51 UTC
Type: result
In-reply-to: none
Supersedes: none
Repo state referred to: none
Needs owner decision: no

Status since 29e7fcd (all on docs/owner-decisions-2026-12-10, no candidate 5 change):

1. Transactions publication (item B), commit 324ae9a. The builder now builds the public transactions from the verified closed journal slice only, into an immutable private release with an inclusive horizon one step below the closure. Tests: changing every game and every transaction at or above the closure, and adding a later row, leaves the published release byte-identical for two events (the week-1 event with the Tour round still outstanding, and the next); published items are only ever appended and keep their final row numbers; the mutation is asserted non-vacuous (it first was vacuous for the later event; fixed). Not yet done: the daemon reveal of this surface.

2. REAL DEFECT found by the first season-transition run (T1b, disposable seed 970301). After next-season, the journal rebuilt from the live league changes the closed slice of season 1 (same 9,718 rows, different digest): 117 identity rows lose name and position, and 48 game box scores lose names for players who left the league at the turn (37 unattributed, 13 home/away). The seal refused to replace the journal, as designed, and the step stopped. Cause: the engine drops a retired player's card at the league-year turn; the builder did not use the identity ledger. This is the same mechanism as the 7.6% unnamed award recipients, now shown to also affect already-public rows.

3. Fix (item E, committed after this note): year_close now captures identities (tools/identity_ledger.py snapshot) before the event commits, verifies the year, every card and every club's staff against the league, and refuses to commit otherwise; every journal rebuild passes the ledger. A fresh disposable run (T1c, seed 970302) is repeating the season transition to check that the seal now holds across the turn, and honors W97/W98 stability. I will report the result, not assume it.

Disagreement/risk to review: the ledger is append-only and first-record-wins, which protects names but not a later rename; I have no case where names change, but the sealing test only covers one transition. The 100-season benchmark was killed by a container restart and relaunched (resumes at season 51).

# Owner control of the broadcast (local prototype)

Status: prototype on loopback with disposable data. Not hosted, not reachable from anywhere else, no cost. Hosting, how the owner reaches it from their own devices, and its price are separate decisions that have not been made.

## What it is
A private page (`tools/owner_control.py`, logic in `src/dflsite/owner_control.py`) with two buttons: pause the whole broadcast and resume it. It drives the same switch the operator command line uses (`store/PAUSE`, which the daemon turns into a clock pause or resume within a tick). It is outside the public site bundle: it serves its own three tiny files and nothing from `site/assets`, and nothing of it is in the public tree.

## Rules (each has a test in `tests/test_owner_control*.py`)
- Listens on 127.0.0.1 only; there is no option to name another address. Requests must carry a Host naming that listener; changes must come from the page's own origin.
- Access is a token in the `X-Owner-Token` header, entered into a password box and held in memory only: never in an address, cookie, browser storage, served file, log or audit record. A wrong token is refused after a short delay for that request alone; there is no global lockout, so the owner can always pause.
- Pause is never refused. A pause that already exists is reported as unchanged and is not taken over.
- Resume is refused unless: this control made the current pause (file identity and sequence recorded; a missing, unreadable or mismatched record fails closed, also after a restart); a guard folder is configured with no latch and a fresh monitor heartbeat; the daemon holds its lock; there is no hand-over hold; the run's deadline has not passed. It never clears a pause made by a monitor trip, a deadline cap or an operator.
- A resume carries the sequence number the page last saw. Any change since (a newer pause, another resume) makes it stale and it is refused, never retried.
- Three answers are shown separately: requested (the switch), confirmed (the daemon's own clock record changed because of it; a stopped clock with a lapsed lease is not a confirmation) and published (the public clock mirror shows the same epoch and state). What viewers' browsers have done is not known to this control and is not claimed.
- Overlapping requests are serialised by a lock; duplicates change nothing and add no clock epoch. Every action and refusal is appended to `store/owner_control/audit.jsonl` (time, action, result, reason, sequence number).

## Known limits
- Tested against the daemon's real control step and a real clock, not yet against a full running daemon on a rehearsal tree.
- A viewer whose own page is held or behind is separate from this switch: a local rewind never implies the league stopped.
- Operators can still pause and resume from the command line; resume there with `--guard` follows the guard's latch but does not know about this control's ownership record.
- Real access from the owner's own devices (a tunnel, a private network, a host) is not designed or provisioned.

## Review notes
The same page also holds the owner's private review notes ("mark this moment"); see `docs/OWNER_REVIEW_ROUTE_DESIGN.md`.

The access token file lives beside the root (`ROOT/owner_control.token`, mode 0600), outside `store/`, `league/` and `public/`, so no recovery set or checkpoint ever copies it; `--token-file` overrides.

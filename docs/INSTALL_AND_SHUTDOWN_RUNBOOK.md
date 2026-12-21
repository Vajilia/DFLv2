# Install, pause, restart and shut down: short runbook (local rehearsal, 2026-12-21)

**What this is.** The order of operations for one private broadcast season, written from a local install rehearsal that ran the INSTALLED tools (unpacked from the package, outside the checkout) on a disposable season. Every step marked **[run]** was run in that rehearsal (`tools/local_install_check.py`, report in the handoff note). Steps marked **[not run]** were not, and why is stated. Nothing here has been run on a real host, with systemd, Caddy, a domain, a tunnel, an access layer or a provider.

**What it is not.** Not a decision to host. No account, order, payment, domain or message is part of it. The delivery channels for alerts are the owner's to choose; none exists.

Paths below: `CODE` = the unpacked `repo/` folder, `ROOT` = the private root (holds `store/`), `PUB` = the public folder (beside ROOT, never inside it), `GUARD` = the monitor's folder (its own folder, mode 700).

## 1. Install (once per package)

1. **[run]** Check the package against its digest file, unpack it, run `sha256sum -c SHA256SUMS --quiet` inside; `PACKAGE.json` names the commit (compare it with the commit you were told).
2. **[run]** Put `repo/` at `CODE` and extract `store.tar.gz` so that `ROOT/store` exists. Delete the extracted archive. Nothing in the package is a league, a clock, a credential or a test. (The identity ledger and the event journal are builder state; the package leaves them out.)
3. **[run]** `python3 -I CODE/tools/owner_control.py init --root ROOT` issues the owner token (a private file beside `store/`, never inside it).
4. **[run]** `python3 -I CODE/tools/rehearsal_check.py preflight --root ROOT --public PUB` must PASS every line.
5. **[not run]** The unit files, the Caddy block and the account that owns the folders (`deploy/rehearsal/install_rehearsal.sh` does these as root on a real host and was last exercised on a scratch directory in November). The unit sets `ReadOnlyPaths=` for the code, so no bytecode is written beside it.

## 2. Start, always paused

Order matters; each step is a command that exits 0 or stops the sequence.

1. **[run]** Monitor first: `rehearsal_check.py watch --root ROOT --public PUB --guard GUARD --log LOG --evidence EV`. Wait for `GUARD/heartbeat`.
2. **[run]** `broadcast_run.py pause --root ROOT` (creates `store/PAUSE`).
3. **[run]** `broadcast_run.py gate --root ROOT --public PUB --guard GUARD --evidence EV` (opens the run marker; if the last stop was never accounted for it makes a latch instead and the broadcast stays held).
4. **[run]** `broadcast_run.py run --root ROOT --public PUB --guard GUARD --deadline T --max-public-gb N`. It starts paused: the clock stands still, nothing from a game is public, the replay library is empty.
5. **[run]** Owner page: `owner_control.py serve --root ROOT --public PUB --guard GUARD --viewer-url URL --run LEAGUE:SEASON`. It listens on loopback only and refuses a request without the token.
6. **[run]** To begin: an operator runs `broadcast_run.py resume --root ROOT --guard GUARD`. The owner page can pause and resume what it paused itself; it cannot lift a pause an operator made (403) and by its design it also refuses while the monitor's heartbeat is stale or a latch exists (unit-tested; only the operator-pause refusal was exercised in the install rehearsal).

## 3. During the run

- The owner's Pause stops the clock at once; Resume needs the page to have read the latest state (a stale page is refused). **[run]**
- "Mark this moment" saves a note once (a repeat is a duplicate, not a second note); a note from another run is refused. Notes are private and survive a restart. **[run]**
- A latch (`GUARD/TRIPPED`) holds the broadcast. Do not delete it. Read it, then `rehearsal_check.py release --guard GUARD --reason "..." --evidence EV` (the file is moved, not deleted) and then `broadcast_run.py resume`. `resume` is refused while the latch exists. **[run]**

## 4. Restart

- **Clean stop.** Pause first if the viewer should not move on restart. Stop the daemon (SIGTERM). The unit's `ExecStopPost=` runs `broadcast_run.py incident ...` with `SERVICE_RESULT=success`, which closes the run marker without a latch. Then gate, run: it returns paused at the position it stopped at. **[run: the hook was run by hand with the unit's environment]**
- **Host loss** (the stop hook never ran): the run marker is still open, so the next `gate` makes a latch (`unaccounted_stop`) and the broadcast stays held until `release` and `resume`. **[run]**
- Out-of-memory stop: `incident` records it with evidence and a latch. **[not run here; run in the November memory drills]**

## 5. Copy out and restore

- The host serves read-only over loopback only: `export_readonly.py serve --folder DIR ...` or `--set SET`; the off-host job pulls into a new generation, verifies it against the manifest and promotes it by a pointer; nothing is overwritten. **[run, loopback]**
- **The package carries no league data**, so the installed tree can serve and run but cannot create or deep-verify a recovery set. Sets are made, deep-verified and restored by a machine with the full checkout (`recovery_set.py`, `guarded_restore.py`). **[run: the set was made on the build side; the restore was done by the full checkout; the installed daemon and monitor then ran the restored copy, paused]**
- A restored run is always paused, bound to a NEW monitor folder, and has no inherited credential: issue a new owner token with `owner_control.py init`.
- Over a network (verified HTTPS, two credentials bound to the origin): tested against a stand-in only. **[not run on a real host]**

## 6. Shut down (hosted case, by hand and on purpose)

1. Pause. Wait for the monitor to log a full cycle.
2. Take the final set on the machine that holds the league, pull it through the route, deep-verify it, restore it once to prove it comes back paused.
3. Only then follow the teardown plan (`tools/teardown_model.py`): the plan lists the project's resources, the source host goes first, a listing that cannot be read completely means "unknown" (nothing is deleted and cleanup is not declared complete), and every deletion is a separate approval. Nothing is deleted by guessed ownership.

## 7. Alerts (what exists)

`alerts/dfl_alert.py` records an incident before it tries to deliver it, retries with back-off and never recovers anything. It cannot see the host die; only an off-host dead-man's switch can (the poll pings it; its silence alerts). Exercised locally with real processes and two loopback sinks (`tools/alert_local_exercise.py`): a monitor failure gives one message, a down sink leaves the incident on disk and the retry delivers after the back-off, and a host that stops running is reported once on the off-host channel while the on-host channel is silent. A real service's timing and delivery are not tested; the owner names the channels and creates any account.

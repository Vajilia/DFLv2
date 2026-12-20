# Season checkpoint and isolated restore (private tooling, disposable data only)

`tools/season_checkpoint.py` takes a checkpoint of a season whose completion the daemon itself has recorded, and restores it somewhere else with proof. Nothing here is deployed, scheduled or run on the owner's league.

    season_checkpoint.py create  --root R --public P --out CP [--guard G] [--evidence DIR] [--config FILE]
    season_checkpoint.py verify  CP [--deep]
    season_checkpoint.py restore CP DEST        # DEST is new; nothing is started
    season_checkpoint.py check   DEST CP [--expect-pause]

**Create refuses** (and lists every reason, writing nothing): the daemon holds its lock; `store/season_completion.json` is not `complete`; the public `status.json` does not say `season_state: complete` with a successful export; a successor exists (`carry.json`, any plan under `store/seasons`, a hand-over hold); the monitor's `TRIPPED` latch is set; a credential-looking file is inside store, league or public. The league runner and builder are excluded by the recovery set itself. The owner token lives at `ROOT/owner_control.token`, outside all three folders.

**A checkpoint holds** `set/` (the recovery set: public, store incl. the owner's private notes and audit, league), `evidence/` (the monitor's files, with digests), `config/`, and `CHECKPOINT.json` (completion records' digests, clock record, notes count and digest, histories counts, league digest, git revision and tool digests, measured files/bytes/inodes, seconds).

**Restore** verifies every byte of the checkpoint first, then writes `DEST/root/{league,store}` and `DEST/public` as real copies (the daemon refuses a public folder inside the private root), proves them equal to the checkpoint by an independent walk (bytes, league digest, no hard or symbolic links, no credentials, no service or pid file, clock record, completion, no successor, histories and playback counts, notes digest), and only then creates an empty `root/store/PAUSE` and `RESTORE_RECORD.json`. A daemon started later stays paused; the owner page cannot lift a pause it did not make, so only an operator removes `PAUSE`. `check` is valid only BEFORE any service starts (a started daemon legitimately rewrites `status.json` and the audit file).

**Measured (disposable terminal season, pinned daemon 9a6f217, accelerated start 60 s before the end, real daemon, monitor and owner page):** 491,046 files / 2.15 GB / 492,635 inodes in the checkpoint (public 226,325 files, 930 MB; private store 264,712 files, 980 MB; league 5 files, 150 MB); create 189 s, deep verify 58 s, restore 407-433 s. The older "59,000 files" planning figure is not usable: it was a different scope.

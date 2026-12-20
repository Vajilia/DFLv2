"""Owner control of the whole broadcast: pause and resume, as the league owner's own private switch.

This is the logic only (no network). `tools/owner_control.py` puts a loopback-only page in front of it. Nothing here is part of the public site bundle.

It drives the SAME switch the operator's command line uses (the empty file store/PAUSE, which the daemon turns into a clock pause or resume within a tick). What it adds:

* Ownership. A pause made here is recorded (the file's identity and a sequence number). Resume is refused for any PAUSE this control did not make (a monitor trip, a
  deadline cap, an operator's own pause): it never clears an unrelated hold. If the record is missing, unreadable or does not match the file, ownership is uncertain
  and resume is refused (fail closed, also after a restart). Pause is never refused: there is no lockout that keeps the owner from stopping the broadcast.
* Supervision. Resume also needs a configured guard folder with no TRIPPED latch and a fresh monitor heartbeat, a daemon that really holds its lock, no hand-over
  hold and no passed deadline. Without a guard folder resume is refused.
* Staleness. Every state change bumps a sequence number the page reads. A resume carries the number the page last saw and is refused if anything newer has happened
  (a stale resume is never retried against a newer pause).
* Three separate answers, never merged: requested (the switch), confirmed (the daemon's own clock record changed because of it) and published (the public clock
  mirror shows the same). What a viewer's browser has done is not known here and is never claimed.
* Serialised. One lock around every change, so overlapping requests cannot interleave; a duplicate pause or resume changes nothing and bumps nothing.
"""
import errno
import fcntl
import json
import os
import time

from . import broadcast as B
from . import season as S

OWNER_DIR = "owner_control"
GUARD_STALE_S = 120.0


class Refused(Exception):
    def __init__(self, code, reason):
        Exception.__init__(self, reason)
        self.code, self.reason = code, reason


def _fsync_dir(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_json(path, obj):
    tmp = path + ".tmp%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    _fsync_dir(os.path.dirname(path))


class OwnerControl:
    def __init__(self, store, public, guard=None, guard_stale=GUARD_STALE_S, deadline=None, clock=time.time):
        self.store, self.public = os.path.abspath(store), os.path.abspath(public)
        self.guard, self.guard_stale, self.deadline, self.now = guard, guard_stale, deadline, clock
        self.dir = os.path.join(self.store, OWNER_DIR)
        os.makedirs(self.dir, exist_ok=True)
        self.pause_path = os.path.join(self.store, S.PAUSE)
        self.own_path = os.path.join(self.dir, "ownership.json")
        self.audit_path = os.path.join(self.dir, "audit.jsonl")
        self.lock_path = os.path.join(self.dir, "lock")
        self.clock = B.Clock(self.store, self.public)

    # ------------------------------------------------------------------------------------------------------------------ plumbing
    class _Locked:
        def __init__(self, path):
            self.fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)

        def __enter__(self):
            fcntl.flock(self.fd, fcntl.LOCK_EX)
            return self

        def __exit__(self, *a):
            os.close(self.fd)

    def _ownership(self):
        """The record of the pause this control made, or None if there is none or it cannot be trusted."""
        try:
            with open(self.own_path, encoding="utf-8") as f:
                rec = json.load(f)
        except (OSError, ValueError):
            return None
        return rec if isinstance(rec, dict) and isinstance(rec.get("seq"), int) else None

    def _seq(self):
        try:
            with open(os.path.join(self.dir, "seq"), encoding="utf-8") as f:
                return int(f.read().strip())
        except (OSError, ValueError):
            return 0

    def _bump(self):
        n = self._seq() + 1
        p = os.path.join(self.dir, "seq")
        tmp = p + ".tmp%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(str(n))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
        return n

    def _audit(self, action, result, reason, seq, now):
        with open(self.audit_path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": round(now, 3), "action": action, "result": result, "reason": reason, "seq": seq}, sort_keys=True) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def _pause_identity(self):
        try:
            st = os.stat(self.pause_path)
        except OSError:
            return None
        return {"ino": st.st_ino, "mtime_ns": st.st_mtime_ns}

    def _owns_pause(self):
        ident, rec = self._pause_identity(), self._ownership()
        return bool(ident and rec and rec.get("pause") == ident)

    def _daemon_alive(self):
        """The daemon holds an exclusive lock on store/daemon.lock for as long as it runs."""
        path = os.path.join(self.store, "daemon.lock")
        try:
            fd = os.open(path, os.O_RDWR)
        except OSError:
            return False
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            return e.errno in (errno.EAGAIN, errno.EACCES)
        else:
            fcntl.flock(fd, fcntl.LOCK_UN)
            return False
        finally:
            os.close(fd)

    def supervision(self, now):
        """(ok, reason): may the broadcast run? Used to refuse a resume."""
        if not self.guard:
            return False, "no guard folder is configured, so nothing would stop a faulty broadcast"
        tripped = os.path.join(self.guard, "TRIPPED")
        if os.path.exists(tripped):
            return False, "the monitor or the daemon tripped (a latch exists); an operator must review it first"
        try:
            age = now - os.path.getmtime(os.path.join(self.guard, "heartbeat"))
        except OSError:
            return False, "the monitor has written no heartbeat"
        if age > self.guard_stale:
            return False, "the monitor's heartbeat is %d s old" % age
        if not self._daemon_alive():
            return False, "the broadcast daemon is not running"
        if os.path.exists(os.path.join(self.store, S.HOLD)):
            return False, "a hand-over hold is in place"
        if self.deadline is not None and now >= self.deadline:
            return False, "the run's deadline has passed"
        return True, ""

    # ------------------------------------------------------------------------------------------------------------------ what the owner sees
    def _log_tail(self):
        try:
            with open(self.clock.log, "rb") as f:
                f.seek(0, os.SEEK_END)
                n = f.tell()
                f.seek(max(0, n - 4096))
                lines = f.read().splitlines()
            return json.loads(lines[-1]) if lines else None
        except (OSError, ValueError):
            return None

    def status(self, now=None):
        now = self.now() if now is None else now
        st = self.clock.state()
        pub = None
        try:
            pub = B.get(self.clock.mirror)
        except (OSError, ValueError):
            pass
        file_on = os.path.exists(self.pause_path)
        owned = self._owns_pause()
        last = self._log_tail() or {}
        want = "pause" if file_on else "run"
        # confirmed: the daemon's own record says so, and the record was written because of a switch (a pause or resume entry), never inferred from a stopped clock
        if st is None:
            confirmed = "unknown"
        elif want == "pause":
            confirmed = "paused" if st["state"] == "paused" and last.get("why") == "pause" and last.get("epoch") == st["epoch"] else "not yet"
        else:
            confirmed = "running" if st["state"] == "running" and last.get("why") == "resume" and last.get("epoch") == st["epoch"] and st["lease_until"] > now else "not yet"
        published = "unknown"
        if pub is not None and st is not None:
            published = "yes" if pub.get("epoch") == st["epoch"] and pub.get("state") == st["state"] else "not yet"
        sup_ok, sup_why = self.supervision(now)
        can, why = False, ""
        if want == "pause":
            if not owned:
                why = "this pause was not made here (or its record cannot be matched), so only an operator can lift it"
            elif not sup_ok:
                why = sup_why
            else:
                can = True
        review = None                                       # what only an OPERATOR can resolve; this control has no action that clears any of it
        if self.guard and os.path.exists(os.path.join(self.guard, "TRIPPED")):
            review = "the monitor or the daemon tripped and a latch is set"
        elif want == "pause" and not owned:
            review = "the pause in place was not made by this page"
        elif os.path.exists(os.path.join(self.store, S.HOLD)):
            review = "a hand-over hold is in place"
        return {"operator_review_required": review is not None, "operator_review_reason": review, "seq": self._seq(), "requested": want, "pause_owned_here": owned, "confirmed": confirmed, "published": published,
                "clock_state": st and st["state"], "epoch": st and st["epoch"], "position": st and round(B.position(st, now), 1),
                "can_resume": can, "cannot_resume_because": why, "supervision": {"ok": sup_ok, "reason": sup_why},
                "note": "Viewers' pages follow the published clock within a few seconds; this control cannot see them."}

    # ------------------------------------------------------------------------------------------------------------------ the two actions
    def pause(self, now=None):
        now = self.now() if now is None else now
        with self._Locked(self.lock_path):
            if os.path.exists(self.pause_path):
                self._audit("pause", "unchanged", "already paused" + ("" if self._owns_pause() else " by something else"), self._seq(), now)
                return dict(self.status(now), result="unchanged")
            fd = os.open(self.pause_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            os.close(fd)
            ident = self._pause_identity()
            seq = self._bump()
            _write_json(self.own_path, {"seq": seq, "pause": ident, "at": now})
            self._audit("pause", "paused", "", seq, now)
            return dict(self.status(now), result="requested")

    def resume(self, after_seq, now=None):
        now = self.now() if now is None else now
        with self._Locked(self.lock_path):
            seq = self._seq()
            try:
                if not isinstance(after_seq, int) or after_seq != seq:
                    raise Refused(409, "stale: something changed after this page last looked (it was %s, it is now %d); read the status and decide again" % (after_seq, seq))
                if not os.path.exists(self.pause_path):
                    raise Refused(409, "the broadcast is not paused")
                if not self._owns_pause():
                    raise Refused(403, "this pause was not made here (or its record cannot be matched), so only an operator can lift it")
                ok, why = self.supervision(now)
                if not ok:
                    raise Refused(423, why)
                os.unlink(self.pause_path)
                _fsync_dir(self.store)
                nseq = self._bump()
                try:
                    os.unlink(self.own_path)
                except OSError:
                    pass
                self._audit("resume", "resumed", "", nseq, now)
            except Refused as r:
                self._audit("resume", "refused", r.reason, seq, now)
                raise
            return dict(self.status(now), result="requested")

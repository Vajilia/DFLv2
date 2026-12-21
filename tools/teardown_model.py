#!/usr/bin/env python3
"""LOCAL MODEL of the off-host teardown job (docs/OWNER_DECISION_SHEET_ACCESS.md). It talks only to fakes: no provider, no network, no account. It exists to decide, and test, what the job may do.

The job is a scheduled program that lives OFF the playback host and holds the provider credential the host never has. Each wake-up calls `step(...)`. The rules it enforces:

  * Nothing is ever deleted unless an independently restorable copy of the FINAL state exists. A copy pulled an hour early misses what changed since, so the sequence is: export periodically while the
    season runs; at the quiesce time ask the host to stop writing (pause and flush); pull the FINAL DELTA; verify every file's checksum against the quiesced host; only then delete.
  * A failed export, a failed verification or a copy older than the quiesce keeps the server running, alerts (through a channel independent of this job), and retries. Cost accrues; the model says how much.
  * Deleting without a final verified copy happens ONLY under an emergency policy the owner approved beforehand, naming a hard deadline, the recovery point that will be kept, the possible loss and the
    extra cost accepted. Without that approval the job never deletes the only recoverable copy, however late it is.
  * After a delete the job lists the project's servers, addresses, volumes, snapshots and firewalls and treats any left over as a failure (alert, retry delete), never as success.
  * A scheduler that stops running is caught by `watchdog`, a separate program on a separate channel, which alerts when the job's heartbeat is stale or the deadline has passed with a server still there.
"""
import hashlib

HOUR = 3600.0


def sha(b):
    return hashlib.sha256(b).hexdigest()


class Plan:
    def __init__(self, deadline, quiesce_lead=2 * HOUR, export_every=6 * HOUR, hourly_cost=0.0, emergency=None, watchdog_stale=3 * HOUR, max_recovery_age=12 * HOUR):
        self.deadline, self.quiesce_lead, self.export_every, self.hourly_cost, self.watchdog_stale = deadline, quiesce_lead, export_every, hourly_cost, watchdog_stale
        self.max_recovery_age = max_recovery_age   # the oldest verified off-host recovery point the owner accepts
        self.emergency = emergency        # None, or {"hard_deadline", "recovery_point", "possible_loss", "extra_cost", "approved_by_owner": True}

    @property
    def quiesce_at(self):
        return self.deadline - self.quiesce_lead


class State:
    def __init__(self):
        self.copy = {}                    # file name -> sha256 held off the host
        self.copy_as_of = None            # the host's own time stamp of the newest state the copy holds
        self.last_export = None
        self.verified_as_of = None        # host time of the newest state held off the host AND deep-verified there (an unverified copy does not count)
        self.first_seen = None
        self.quiesced_at = None
        self.verified_final = False
        self.deleted_at = None
        self.alerts = []                  # (time, text): sent through the independent channel
        self.log = []
        self.heartbeat = None
        self.done = False


def alert(st, now, text):
    st.alerts.append((now, text))


def cost_since(plan, now):
    return round(max(0.0, now - plan.deadline) / HOUR * plan.hourly_cost, 4)


def export(st, host, now, final=False):
    try:
        snap = host.export()               # {"files": {name: bytes}, "as_of": t}
    except Exception as e:  # noqa: BLE001 - any failure is a failed export, never a success
        st.log.append((now, "export failed: %s" % type(e).__name__))
        return False
    st.copy = {k: sha(v) for k, v in snap["files"].items()}
    st.copy_as_of = snap["as_of"]
    st.last_export = now
    if snap.get("verified") is True:
        st.verified_as_of = snap["as_of"]
    else:
        st.log.append((now, "the export arrived but its verification did not pass: the recovery point does not advance"))
    st.log.append((now, "export ok (%s)" % ("final delta" if final else "periodic")))
    return True


def verified(st, host):
    """Every file the QUIESCED host holds is in the copy with the same checksum, and the copy holds nothing the host lacks."""
    try:
        m = host.manifest()
    except Exception:  # noqa: BLE001
        return False
    return st.copy == m


def delete_all(st, provider, now):
    for r in provider.list():
        try:
            provider.delete(r["id"])
        except Exception as e:  # noqa: BLE001
            st.log.append((now, "delete %s failed: %s" % (r["id"], type(e).__name__)))
    left = provider.list()
    if left:
        alert(st, now, "ORPHANS or failed deletion after teardown: %s" % ", ".join("%s:%s" % (r["kind"], r["id"]) for r in left))
        return False
    return True


def step(plan, st, host, provider, now):
    """One wake-up. Safe to call again at any time (every action is repeatable)."""
    st.heartbeat = now
    if st.first_seen is None:
        st.first_seen = now
    if st.done:
        left = provider.list()                                   # a finished job still checks, so a resource that appears later is noticed
        if left:
            alert(st, now, "resource present after teardown: %s" % ", ".join("%s:%s" % (r["kind"], r["id"]) for r in left))
        return st
    if not provider.list() and st.deleted_at is None:
        st.deleted_at = now
        st.done = True
        return st
    if st.quiesced_at is None and now >= plan.quiesce_at:
        try:
            host.quiesce()
            st.quiesced_at = now
            st.log.append((now, "host quiesced"))
        except Exception as e:  # noqa: BLE001
            st.log.append((now, "quiesce failed: %s" % type(e).__name__))
            alert(st, now, "cannot quiesce the host before teardown: %s" % type(e).__name__)
    if st.quiesced_at is None:
        if st.last_export is None or now - st.last_export >= plan.export_every:
            if not export(st, host, now):
                alert(st, now, "periodic export failed")
        return st
    if not st.verified_final:
        if export(st, host, now, final=True) and verified(st, host):
            st.verified_final = True
            st.log.append((now, "final copy verified against the quiesced host"))
        else:
            alert(st, now, "final export or verification failed: the server stays up; extra cost so far %.4f" % cost_since(plan, now))
    if st.verified_final and now >= plan.deadline:
        if delete_all(st, provider, now):
            st.deleted_at, st.done = now, True
            st.log.append((now, "deleted; project empty"))
        return st
    e = plan.emergency
    if not st.verified_final and e and e.get("approved_by_owner") is True and now >= e["hard_deadline"]:
        alert(st, now, "EMERGENCY POLICY: deleting at the owner's approved hard deadline; recovery point kept: %s; possible loss: %s" % (e["recovery_point"], e["possible_loss"]))
        if delete_all(st, provider, now):
            st.deleted_at, st.done = now, True
            st.log.append((now, "emergency delete under the owner's approved policy; recovery point %s" % e["recovery_point"]))
    elif not st.verified_final and now >= plan.deadline:
        alert(st, now, "past the deadline with no verified final copy and no approved emergency policy: NOT deleting; extra cost so far %.4f" % cost_since(plan, now))
    return st


def watchdog(plan, st, provider, now):
    """A separate program on a separate channel. -> list of alerts (empty when all is well)."""
    out = []
    if not st.done and (st.heartbeat is None or now - st.heartbeat > plan.watchdog_stale):
        out.append("the teardown job has not run for %s: it may be disabled or its credential expired" % ("ever" if st.heartbeat is None else "%.1f h" % ((now - st.heartbeat) / HOUR)))
    if not st.done:
        ref = st.verified_as_of if st.verified_as_of is not None else st.first_seen
        if ref is not None and now - ref > plan.max_recovery_age:
            out.append("the newest verified off-host recovery point is %s old (limit %.1f h): %s" % (
                "%.1f h" % ((now - st.verified_as_of) / HOUR) if st.verified_as_of is not None else "absent, none verified since the job began %.1f h ago" % ((now - st.first_seen) / HOUR),
                plan.max_recovery_age / HOUR, "exports are failing, unverified or not running"))
    if now > plan.deadline and provider.list():
        out.append("past the deadline and the project still holds %d resource(s); extra cost so far %.4f" % (len(provider.list()), cost_since(plan, now)))
    return out

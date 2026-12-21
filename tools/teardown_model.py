#!/usr/bin/env python3
"""LOCAL MODEL of the off-host teardown job (docs/OWNER_DECISION_SHEET_ACCESS.md). It talks only to fakes: no provider, no network, no account. It exists to decide, and test, what the job may do.

The job is a scheduled program that lives OFF the playback host and holds the provider credential the host never has. Each wake-up calls `step(...)`. The rules it enforces:

  * Nothing is ever deleted unless an independently restorable copy of the FINAL state exists. A copy pulled an hour early misses what changed since, so the sequence is: export periodically while the
    season runs; at the quiesce time ask the host to stop writing (pause and flush); pull the FINAL DELTA; verify every file's checksum against the quiesced host; only then delete.
  * The copy counts only if it passed DEEP verification and the independent store, read again at the moment of deletion, still equals the verified final generation; only recorded disposable
    resources are ever deleted (others are reported and kept); owner playback needs a verified independent starting copy (playback_gate).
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
    def __init__(self, deadline, quiesce_lead=2 * HOUR, export_every=6 * HOUR, hourly_cost=0.0, emergency=None, watchdog_stale=3 * HOUR, max_recovery_age=12 * HOUR, resources=None, project=None, source=None):
        self.deadline, self.quiesce_lead, self.export_every, self.hourly_cost, self.watchdog_stale = deadline, quiesce_lead, export_every, hourly_cost, watchdog_stale
        self.project = project
        self.source = source              # the (project, kind, id) of the SOURCE HOST itself (one of the recorded resources); the source check is bypassed only when it is positively absent from a successful listing
        self.resources = set(resources) if resources else set()   # (project, kind, id) triples recorded when the disposable resources were created: the ONLY things this job may delete
        self.max_recovery_age = max_recovery_age   # the oldest verified off-host recovery point the owner accepts
        self.emergency = emergency        # None, or {"hard_deadline", "recovery_point", "possible_loss", "extra_cost", "approved_by_owner": True}

    @property
    def quiesce_at(self):
        return self.deadline - self.quiesce_lead


class State:
    def __init__(self, store=None):
        self.store = store                # the independent copy (the owner's own storage): put(files), manifest()
        self.final_manifest = None        # the manifest of the final generation that was verified
        self.recorded_gone = False
        self.partial_teardown = False     # a deletion was started and at least one recorded resource is CONFIRMED gone
        self.playback_started = False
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
    """Pull a generation and put it in the independent store ONLY if it passed deep verification (snap["verified"] is True; absent or False is a failure). An unverified arrival changes nothing:
    the prior verified generation stays in the store and the recovery point does not advance."""
    try:
        snap = host.export()               # {"files": {name: bytes}, "as_of": t, "verified": bool}
    except Exception as e:  # noqa: BLE001 - any failure is a failed export, never a success
        st.log.append((now, "export failed: %s" % type(e).__name__))
        return False
    if snap.get("verified") is not True:
        st.log.append((now, "the exported copy did not pass deep verification: it is not stored; the prior verified generation is kept"))
        alert(st, now, "export arrived but deep verification failed or was not reported: the copy is not accepted and the recovery point does not advance")
        return False
    try:
        st.store.put(snap["files"])
    except Exception as e:  # noqa: BLE001
        st.log.append((now, "storing the verified copy failed: %s" % type(e).__name__))
        return False
    st.copy = {k: sha(v) for k, v in snap["files"].items()}
    st.copy_as_of = snap["as_of"]
    st.verified_as_of = snap["as_of"]
    st.last_export = now
    st.log.append((now, "export ok and deep-verified (%s)" % ("final delta" if final else "periodic")))
    return True


def confirm_copy(st, expect):
    """-> (ok, why). The independent store, read NOW, holds exactly the manifest `expect`. Anything that cannot be read is not confirmation."""
    try:
        got = st.store.manifest()
    except Exception as e:  # noqa: BLE001
        return False, "cannot read the independent copy (%s)" % type(e).__name__
    return (got == expect and bool(expect)), ("the independent copy differs from the verified generation or is missing" if got != expect or not expect else "")


def verified(st, host):
    """The deep-verified generation in the independent store equals the QUIESCED host's files exactly (same generation, nothing more, nothing less)."""
    try:
        m = host.manifest()
    except Exception:  # noqa: BLE001
        return False
    return bool(m) and st.copy == m and confirm_copy(st, m)[0]


def playback_gate(st):
    """Owner playback may start only with a verified independent starting copy that is still there."""
    if st.verified_as_of is None:
        return False, "no verified independent copy exists yet"
    ok, why = confirm_copy(st, st.copy)
    return (True, "") if ok else (False, why)


def key(r):
    return (r.get("project"), r["kind"], r["id"])


def source_unchanged(st, host):
    """-> (ok, why). Before a FIRST deletion: the host's durable write freeze is still in place AND its files equal the verified final generation. Uncertainty is a no."""
    try:
        if host.frozen() is not True:
            return False, "the write freeze is no longer in place (the host restarted or resumed writing)"
        m = host.manifest()
    except Exception as e:  # noqa: BLE001
        return False, "the freeze and the source manifest cannot be confirmed (%s)" % type(e).__name__
    if m != st.final_manifest:
        return False, "the source changed after the final copy was verified"
    return True, ""


def listing(plan, provider):
    """-> (complete, resources) from the project-scoped listing. Anything short of a COMPLETE listing of the plan's own project is (False, []): unknown. This is the only way the model reads the provider."""
    if not plan.project:
        return False, []
    try:
        ls = provider.list_project(plan.project)
        if not isinstance(ls, dict) or ls.get("project") != plan.project or ls.get("complete") is not True:
            return False, []
        return True, list(ls["resources"])
    except Exception:  # noqa: BLE001
        return False, []


def source_removed(plan, provider):
    """True only on POSITIVE confirmation that the specific source host is gone. Required, all of it: the plan names the source; the provider adapter offers a PROJECT-SCOPED listing
    (`list_project(project)` -> {"project", "complete", "resources"}); that listing is for the plan's own project and says it is COMPLETE (no page, filter, region or permission left out); and the
    source is not in it. A missing method, a failed call, another project's listing, an incomplete listing or a source still listed is NOT confirmation: unknown holds."""
    if plan.source is None:
        return False
    ok, res = listing(plan, provider)
    return ok and plan.source not in {key(r) for r in res}


def delete_all(st, provider, plan, now):
    """Delete ONLY resources whose (project, kind, id) was recorded; the project must also be the plan's. -> True (project empty), "unexpected" (recorded ones gone, something else remains and
    is kept), False (a recorded one remains). Sets st.partial_teardown when some recorded resource is confirmed gone while another remains."""
    if not plan.resources or not plan.project:
        alert(st, now, "no recorded resources or project in the plan: nothing may be deleted")
        return False
    ok, res = listing(plan, provider)
    if not ok:
        alert(st, now, "the project cannot be listed completely: nothing is deleted and cleanup is NOT declared complete (unknown)")
        return False
    before = [r for r in res if key(r) in plan.resources and r.get("project") == plan.project]
    before.sort(key=lambda r: key(r) != plan.source)                 # the source host FIRST, then the cleanup of what hangs off it
    for r in before:
        if key(r) != plan.source and plan.source is not None and not source_removed(plan, provider):
            alert(st, now, "the source host is still present: its attached resources are not touched until it is confirmed gone")
            break
        try:
            provider.delete(r["project"], r["kind"], r["id"])
        except Exception as e:  # noqa: BLE001
            st.log.append((now, "delete %s failed: %s" % (key(r), type(e).__name__)))
    ok, left = listing(plan, provider)
    if not ok:
        alert(st, now, "after the deletion the project cannot be listed completely: cleanup is NOT declared complete (unknown); the job checks again")
        return False
    mine = [r for r in left if key(r) in plan.resources and r.get("project") == plan.project]
    other = [r for r in left if r not in mine]
    if mine and len(mine) < len(before):
        st.partial_teardown = True                                  # confirmed by the listing, not assumed
    if mine:
        alert(st, now, "ORPHANS or failed deletion after teardown: %s" % ", ".join("%s/%s:%s" % key(r) for r in mine))
        return False
    if other:
        alert(st, now, "unexpected resources not in the recorded plan (project, kind, id) were found and KEPT: %s" % ", ".join("%s/%s:%s" % key(r) for r in other))
        return "unexpected"
    return True


def step(plan, st, host, provider, now):
    """One wake-up. Safe to call again at any time (every action is repeatable)."""
    st.heartbeat = now
    if st.first_seen is None:
        st.first_seen = now
    if st.done:
        ok, left = listing(plan, provider)                       # a finished job still checks, so a resource that appears later is noticed
        if not ok:
            alert(st, now, "cannot confirm that the project is still clean: the listing is incomplete or failed")
        elif left:
            alert(st, now, "resource present after teardown: %s" % ", ".join("%s:%s" % (r["kind"], r["id"]) for r in left))
        return st
    if st.recorded_gone:
        ok, left = listing(plan, provider)
        if not ok:
            alert(st, now, "cannot confirm that only unexpected resources remain: the listing is incomplete or failed; cleanup is NOT declared complete")
        elif left:
            alert(st, now, "unexpected resources remain and are kept: %s" % ", ".join("%s:%s" % (r["kind"], r["id"]) for r in left))
        else:
            st.done = True
        return st
    ok, left = listing(plan, provider)
    if ok and not left and st.deleted_at is None:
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
            st.final_manifest = dict(st.copy)
            st.log.append((now, "final copy verified against the quiesced host"))
        else:
            alert(st, now, "final export or verification failed: the server stays up; extra cost so far %.4f" % cost_since(plan, now))
    if st.verified_final and now >= plan.deadline:
        ok, why = confirm_copy(st, st.final_manifest)
        if not ok:                                                  # fail closed: read the independent copy again at the moment of deletion
            st.verified_final = False
            alert(st, now, "not deleting: the independent copy cannot be confirmed (%s); the server stays up and the final copy is pulled and verified again" % why)
            return st
        if not source_removed(plan, provider):                      # while the source host exists (a first deletion, or a retry with the server still alive) it must be frozen and unchanged; only a POSITIVELY confirmed removal of that specific host (with the verified independent generation still confirmed above) skips this
            ok, why = source_unchanged(st, host)
            if not ok:
                st.verified_final, st.quiesced_at = False, None     # keep the source; freeze again, pull the new final delta, verify again
                alert(st, now, "not deleting: %s; the source is kept and will be frozen and verified again" % why)
                return st
        res = delete_all(st, provider, plan, now)
        if res is True:
            st.deleted_at, st.done = now, True
            st.log.append((now, "deleted; project empty"))
        elif res == "unexpected":
            st.deleted_at, st.recorded_gone = now, True
            st.log.append((now, "recorded resources deleted; unexpected resources kept"))
        return st
    e = plan.emergency
    if not st.verified_final and e and e.get("approved_by_owner") is True and now >= e["hard_deadline"]:
        alert(st, now, "EMERGENCY POLICY: deleting at the owner's approved hard deadline; recovery point kept: %s; possible loss: %s" % (e["recovery_point"], e["possible_loss"]))
        res = delete_all(st, provider, plan, now)
        if res is True:
            st.deleted_at, st.done = now, True
            st.log.append((now, "emergency delete under the owner's approved policy; recovery point %s" % e["recovery_point"]))
        elif res == "unexpected":
            st.deleted_at, st.recorded_gone = now, True
    elif not st.verified_final and now >= plan.deadline:
        alert(st, now, "past the deadline with no verified final copy and no approved emergency policy: NOT deleting; extra cost so far %.4f" % cost_since(plan, now))
    return st


def watchdog(plan, st, provider, now):
    """A separate program on a separate channel. -> list of alerts (empty when all is well)."""
    out = []
    if not st.done and (st.heartbeat is None or now - st.heartbeat > plan.watchdog_stale):
        out.append("the teardown job has not run for %s: it may be disabled or its credential expired" % ("ever" if st.heartbeat is None else "%.1f h" % ((now - st.heartbeat) / HOUR)))
    if st.playback_started and st.verified_as_of is None:
        out.append("playback is running with no verified independent copy at all")
    if not st.done:
        ref = st.verified_as_of if st.verified_as_of is not None else st.first_seen
        if ref is not None and now - ref > plan.max_recovery_age:
            out.append("the newest verified off-host recovery point is %s old (limit %.1f h): %s" % (
                "%.1f h" % ((now - st.verified_as_of) / HOUR) if st.verified_as_of is not None else "absent, none verified since the job began %.1f h ago" % ((now - st.first_seen) / HOUR),
                plan.max_recovery_age / HOUR, "exports are failing, unverified or not running"))
    if now > plan.deadline:
        ok, left = listing(plan, provider)
        if not ok:
            out.append("past the deadline and the project cannot be listed completely: cleanup is unconfirmed; extra cost so far %.4f" % cost_since(plan, now))
        elif left:
            out.append("past the deadline and the project still holds %d resource(s); extra cost so far %.4f" % (len(left), cost_since(plan, now)))
    return out

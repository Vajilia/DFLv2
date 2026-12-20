"""The owner's pause/resume logic against a real clock and the daemon's own control rule, on disposable data."""
import fcntl
import json
import os
import tempfile
import threading
import time
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from dflsite import broadcast as B, owner_control as OC, season as S


class FakeDaemon:
    """The daemon's own control step (S.SeasonBroadcaster._control) over a real Clock: only the object around it is a stand-in."""
    def __init__(self, store, public):
        self.clock = B.Clock(store, public)
        self.state_dir, self.lease = store, 90
        self.lockfd = None

    def start(self, now):
        self.clock.start(now, 0.0, 90)
        self.lockfd = os.open(os.path.join(self.state_dir, "daemon.lock"), os.O_RDWR | os.O_CREAT, 0o644)
        fcntl.flock(self.lockfd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def tick(self, now):
        S.SeasonBroadcaster._control(self, now)
        self.clock.heartbeat(now, 90)

    def die(self):
        if self.lockfd is not None:
            os.close(self.lockfd)
            self.lockfd = None


class OwnerControlTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store, self.public, self.guard = [os.path.join(self.tmp.name, x) for x in ("store", "public", "guard")]
        for d in (self.store, os.path.join(self.public, "broadcast"), self.guard):
            os.makedirs(d)
        self.t = 1_000_000.0
        self.daemon = FakeDaemon(self.store, self.public)
        self.daemon.start(self.t)
        self.beat()
        self.oc = OC.OwnerControl(self.store, self.public, guard=self.guard, clock=lambda: self.t)

    def tearDown(self):
        self.daemon.die()
        self.tmp.cleanup()

    def beat(self):
        p = os.path.join(self.guard, "heartbeat")
        open(p, "a").close()
        os.utime(p, (self.t, self.t))

    def step(self, dt=1.0, beat=True):
        self.t += dt
        if beat:
            self.beat()
        self.daemon.tick(self.t)

    def latch(self):
        with open(os.path.join(self.guard, "TRIPPED"), "w") as f:
            f.write("{}")

    def epoch(self):
        return self.daemon.clock.state()["epoch"]

    def test_a_pause_is_requested_then_confirmed_then_published_and_a_duplicate_changes_nothing(self):
        r = self.oc.pause()
        self.assertEqual((r["result"], r["requested"], r["confirmed"]), ("requested", "pause", "not yet"), 'the daemon has not yet acted: requested is not confirmed')
        e0 = self.epoch()
        self.step()
        s = self.oc.status()
        self.assertEqual((s["confirmed"], s["published"], s["clock_state"]), ("paused", "yes", "paused"))
        self.assertEqual(self.epoch(), e0 + 1)
        seq = s["seq"]
        again = self.oc.pause()
        self.assertEqual(again["result"], "unchanged")
        self.step()
        self.assertEqual((self.epoch(), self.oc.status()["seq"]), (e0 + 1, seq), 'a duplicate pause bumps nothing and the clock gets no extra epoch')

    def test_resume_needs_the_current_sequence_a_guard_a_live_daemon_and_changes_the_clock_only_through_the_daemon(self):
        self.oc.pause(); self.step()
        s = self.oc.status()
        with self.assertRaises(OC.Refused) as e:
            self.oc.resume(s["seq"] - 1)
        self.assertEqual(e.exception.code, 409)
        self.assertTrue(os.path.exists(os.path.join(self.store, "PAUSE")))
        r = self.oc.resume(s["seq"])
        self.assertEqual(r["requested"], "run")
        self.assertEqual(r["confirmed"], "not yet", 'removing the switch is a request, not a running clock')
        self.step()
        s2 = self.oc.status()
        self.assertEqual((s2["confirmed"], s2["published"], s2["clock_state"]), ("running", "yes", "running"))
        with self.assertRaises(OC.Refused):
            self.oc.resume(s2["seq"])               # not paused any more

    def test_a_stale_resume_is_never_applied_after_a_newer_pause(self):
        self.oc.pause(); self.step()
        seen = self.oc.status()["seq"]
        self.oc.resume(seen); self.step()
        self.oc.pause(); self.step()
        for old in (seen, seen + 1):
            with self.assertRaises(OC.Refused) as e:
                self.oc.resume(old)
            self.assertEqual(e.exception.code, 409)
        self.assertTrue(os.path.exists(os.path.join(self.store, "PAUSE")))

    def test_an_unrelated_pause_is_never_lifted_and_never_claimed(self):
        open(os.path.join(self.store, "PAUSE"), "a").close()            # the monitor, a deadline cap or an operator
        self.step()
        s = self.oc.status()
        self.assertFalse(s["can_resume"]); self.assertFalse(s["pause_owned_here"])
        with self.assertRaises(OC.Refused) as e:
            self.oc.resume(s["seq"])
        self.assertEqual(e.exception.code, 403)
        self.assertEqual(self.oc.pause()["result"], "unchanged")
        self.assertFalse(self.oc.status()["pause_owned_here"], 'asking for a pause that already exists does not take it over')
        self.assertTrue(os.path.exists(os.path.join(self.store, "PAUSE")))

    def test_uncertain_ownership_fails_closed_including_after_a_restart(self):
        self.oc.pause(); self.step()
        again = OC.OwnerControl(self.store, self.public, guard=self.guard, clock=lambda: self.t)           # a restarted control still knows its own pause
        self.assertTrue(again.status()["can_resume"])
        os.unlink(os.path.join(self.store, OC.OWNER_DIR, "ownership.json"))
        self.assertFalse(again.status()["can_resume"])
        with self.assertRaises(OC.Refused):
            again.resume(again.status()["seq"])
        self.assertEqual(again.pause()["result"], "unchanged")
        # replaced by someone else's file with the same name: a different identity
        self.oc2 = OC.OwnerControl(self.store, self.public, guard=self.guard, clock=lambda: self.t)
        os.unlink(os.path.join(self.store, "PAUSE")); self.step()
        self.oc2.pause(); self.step()
        os.unlink(os.path.join(self.store, "PAUSE")); open(os.path.join(self.store, "PAUSE"), "a").close()
        with self.assertRaises(OC.Refused):
            self.oc2.resume(self.oc2.status()["seq"])

    def test_each_missing_supervision_refuses_the_resume_and_keeps_the_pause(self):
        def refused(why_has, beat=True):
            self.oc.pause(); self.step(beat=beat)
            s = self.oc.status()
            with self.assertRaises(OC.Refused) as e:
                self.oc.resume(s["seq"])
            self.assertEqual(e.exception.code, 423); self.assertIn(why_has, e.exception.reason)
            self.assertTrue(os.path.exists(os.path.join(self.store, "PAUSE")))
        self.latch()
        refused("latch")
        os.unlink(os.path.join(self.guard, "TRIPPED"))
        self.t += 500                                                             # the monitor went silent
        refused("heartbeat", beat=False)
        self.beat()
        with open(os.path.join(self.store, S.HOLD), "w") as f:
            f.write("{}")
        refused("hold")
        os.unlink(os.path.join(self.store, S.HOLD))
        self.oc.deadline = self.t - 1
        refused("deadline")
        self.oc.deadline = None
        self.daemon.die()
        refused("daemon")
        noguard = OC.OwnerControl(self.store, self.public, clock=lambda: self.t)
        with self.assertRaises(OC.Refused) as e:
            noguard.resume(noguard.status()["seq"])
        self.assertIn("no guard", e.exception.reason)

    def test_operator_review_is_stated_plainly_for_a_latch_a_foreign_pause_and_a_hold_and_never_for_the_owners_own_pause(self):
        self.step()
        self.assertFalse(self.oc.status()["operator_review_required"])
        self.oc.pause(); self.step()
        s = self.oc.status()
        self.assertTrue(s["pause_owned_here"])
        self.assertFalse(s["operator_review_required"])                  # the owner's own pause is the owner's to lift
        self.latch(); self.step()
        s = self.oc.status()
        self.assertTrue(s["operator_review_required"])
        self.assertIn("latch", s["operator_review_reason"])
        os.unlink(os.path.join(self.guard, "TRIPPED"))
        with open(os.path.join(self.store, S.HOLD), "w") as f:
            f.write("{}")
        self.assertIn("hold", self.oc.status()["operator_review_reason"])
        os.unlink(os.path.join(self.store, S.HOLD))
        # there is no action on this control that clears any of it: the two actions are pause and resume, and a resume is refused while the review is required
        self.latch()
        with self.assertRaises(OC.Refused):
            self.oc.resume(self.oc.status()["seq"])
        self.assertEqual(sorted(n for n in dir(self.oc) if not n.startswith("_") and callable(getattr(self.oc, n)) and n in ("pause", "resume", "release", "clear", "ack", "accept", "reset")), ["pause", "resume"])

    def test_a_foreign_pause_needs_operator_review(self):
        open(os.path.join(self.store, "PAUSE"), "a").close()
        self.step()
        s = self.oc.status()
        self.assertTrue(s["operator_review_required"])
        self.assertIn("not made by this page", s["operator_review_reason"])

    def test_pause_is_never_refused_even_when_everything_else_is_wrong(self):
        self.latch()
        self.daemon.die()
        self.t += 10_000
        r = OC.OwnerControl(self.store, self.public, guard=None, clock=lambda: self.t).pause()
        self.assertEqual(r["result"], "requested")
        self.assertTrue(os.path.exists(os.path.join(self.store, "PAUSE")))

    def test_a_stopped_clock_with_a_lapsed_lease_is_not_an_acknowledgement(self):
        self.oc.pause()
        self.daemon.die()                                                         # the daemon never saw the request; its lease lapses
        self.t += 1000
        s = self.oc.status()
        self.assertEqual((s["requested"], s["confirmed"]), ("pause", "not yet"))
        self.assertEqual(s["clock_state"], "running", 'the stationary clock is still marked running: nothing paused it')

    def test_a_trip_during_resume_leaves_a_pause_that_is_not_the_owners(self):
        self.oc.pause(); self.step()
        self.oc.resume(self.oc.status()["seq"])
        open(os.path.join(self.store, "PAUSE"), "a").close()                      # the daemon's guard re-creates the hold at once
        self.step()
        s = self.oc.status()
        self.assertEqual((s["requested"], s["pause_owned_here"], s["can_resume"]), ("pause", False, False))
        with self.assertRaises(OC.Refused):
            self.oc.resume(s["seq"])

    def test_overlapping_requests_are_serialised_and_leave_one_consistent_state(self):
        self.oc.pause(); self.step()
        seq = self.oc.status()["seq"]
        results, lock = [], threading.Lock()
        def go(kind):
            c = OC.OwnerControl(self.store, self.public, guard=self.guard, clock=lambda: self.t)
            try:
                r = c.resume(seq) if kind == "resume" else c.pause()
                out = (kind, r["result"])
            except OC.Refused as e:
                out = (kind, "refused %d" % e.code)
            with lock:
                results.append(out)
        threads = [threading.Thread(target=go, args=("resume" if i % 2 else "pause",)) for i in range(12)]
        [t.start() for t in threads]; [t.join() for t in threads]
        self.assertEqual(sum(1 for k, r in results if k == "resume" and r == "requested"), 1, 'the same page state resumes at most once')
        with open(os.path.join(self.store, OC.OWNER_DIR, "audit.jsonl")) as f:
            audit = [json.loads(l) for l in f]
        changes = [a for a in audit if a["result"] in ("paused", "resumed")]
        self.assertEqual(self.oc._seq(), len(changes), 'one sequence number per real change')
        self.step()
        s = self.oc.status()
        self.assertEqual(s["requested"] == "pause", os.path.exists(os.path.join(self.store, "PAUSE")))
        self.assertIn(s["confirmed"], ("paused", "running"))

    def test_the_audit_record_holds_actions_and_reasons_and_nothing_secret(self):
        self.oc.pause(); self.step()
        with self.assertRaises(OC.Refused):
            self.oc.resume(0)
        with open(os.path.join(self.store, OC.OWNER_DIR, "audit.jsonl")) as f:
            text = f.read()
        self.assertIn('"action": "pause"', text); self.assertIn('"result": "refused"', text)
        for word in ("token", "secret", "password"):
            self.assertNotIn(word, text.lower())


if __name__ == "__main__":
    unittest.main()

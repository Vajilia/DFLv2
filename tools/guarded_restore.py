#!/usr/bin/env python3
"""GUARDED RESTORE of a recovery set (a midseason or any other backup of the broadcast) into a NEW, isolated place. One command, nothing started.

  guarded_restore.py restore --set SET --dest NEW --guard MONITOR_FOLDER --review-reason TEXT [--scratch DIR] [--allow-ram]

What it does, in this order, and what it refuses:
  1. Refuses unless a person has reviewed it: --review-reason must say why (it is recorded). The new monitor folder (--guard) must exist, be outside NEW, and hold no trip latch (TRIPPED) and no
     run marker (RUN_OPEN): a restore never clears a latch and never borrows a monitor folder that is holding one. The folder must be one the restored run will actually be watched through.
  2. Preflights allocated bytes AND inodes for the restore (tools/backup_space.py) and refuses before copying.
  3. Deep-verifies the set. A set that does not verify is never restored.
  4. Restores into NEW.restoring (league and store under root/, the public folder beside root, never inside it: the daemon refuses a public folder inside the root), puts store/PAUSE in place, and
     writes store/guard_binding.json naming the NEW monitor folder and the NEW roots. A recovery set does not carry that file, so without this a first launch with no guard, or another guard, would
     start the restored run unwatched: the daemon (tools/broadcast_run.py, binding_conflict) now refuses it with exit 78 unless an operator passes --rebind-reason.
  5. Credentials are never inherited: no token file is created or copied, the tree is scanned and a credential-looking file refuses the restore. The owner issues a fresh token with
     `owner_control.py init --root NEW/root`. The owner page cannot lift the restored pause (it did not make it); only an operator can resume.
     --host-only: the league backup is still verified (deep) but not restored: NEW/root holds the store only, the league is never transferred to a host.
  6. Renames NEW.restoring to NEW as the last step and writes NEW/RESTORE_RECORD.json. A restore that is interrupted leaves NEW.restoring (kept as evidence, never cleaned up by this tool, and
     the next restore refuses until it is quarantined); NEW itself exists only when everything above succeeded.
Nothing is started: no daemon, no monitor, no owner page.

Then, by hand and in this order: start the monitor on NEW/root and NEW/public with --guard; run `broadcast_run.py gate`; start the daemon with the SAME --guard (it starts paused); start the owner
page after `owner_control.py init`. To resume, an operator uses `broadcast_run.py resume --guard`.
"""
import argparse
import json
import os
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import backup_space as BS  # noqa: E402
import recovery_set as RS  # noqa: E402
import season_checkpoint as CP  # noqa: E402  (SECRET and walk only)

PAUSE = "PAUSE"


def _fail(stage, problems, **extra):
    return dict({"ok": False, "stage": stage, "problems": list(problems)}, **extra)


def guard_problems(guard, dest):
    g = os.path.abspath(guard) if guard else None
    if not g or not os.path.isdir(g):
        return ["--guard must be an existing monitor folder (the restored run is never launched unwatched): %s" % guard]
    out = []
    if os.path.realpath(g).startswith(os.path.realpath(dest) + os.sep) or os.path.realpath(g) == os.path.realpath(dest):
        out.append("the monitor folder must be outside the restored tree")
    for name, what in (("TRIPPED", "a trip latch"), ("RUN_OPEN", "an open run marker")):
        if os.path.exists(os.path.join(g, name)):
            out.append("%s holds %s (%s): a restore never clears one and never reuses a folder that has one; use a fresh monitor folder" % (g, what, name))
    return out


def restore(setdir, dest, guard, reason, scratch=None, allow_ram=False, free=None, free_inodes=None, host_only=False):
    setdir, dest = os.path.abspath(setdir), os.path.abspath(dest)
    if not reason or not str(reason).strip():
        return _fail("review", ["--review-reason is required: a person reviewed this restore and says why"])
    probs = guard_problems(guard, dest)
    if probs:
        return _fail("guard", probs)
    if os.path.exists(dest):
        return _fail("destination", ["%s exists: a restore goes to a new place" % dest])
    for suffix in (".restoring", ".rs", ".arranging"):
        if os.path.exists(dest + suffix):
            return _fail("destination", ["%s exists (an earlier restore did not finish): it is kept as evidence; quarantine it first" % (dest + suffix)])
    parent = os.path.dirname(dest)
    os.makedirs(parent, exist_ok=True)
    # one full tree is restored beside the staging copy only briefly; counting both is the safe side
    pf_kwargs = {}
    if free:
        pf_kwargs["free"] = free
    if free_inodes:
        pf_kwargs["free_inodes"] = free_inodes
    pre = BS.preflight_copies([setdir], parent, copies=1, allow_ram=allow_ram, **pf_kwargs)
    if not pre["ok"]:
        return _fail("preflight", pre["problems"])
    v = RS.verify(setdir, deep=True)
    if not v["ok"]:
        return _fail("verify set", v["problems"])
    stage = dest + ".rs"
    r = RS.restore(setdir, stage, host_only=host_only)
    if not r.get("ok"):
        return _fail("restore", r.get("problems", [str(r)]))
    arr = dest + ".arranging"
    os.makedirs(os.path.join(arr, "root"))
    if not host_only:
        shutil.move(os.path.join(stage, "league"), os.path.join(arr, "root", "league"))
    shutil.move(os.path.join(stage, "store"), os.path.join(arr, "root", "store"))
    shutil.move(os.path.join(stage, "public"), os.path.join(arr, "public"))
    os.rmdir(stage)
    store = os.path.join(arr, "root", "store")
    secrets = [rel for top in (arr,) for rel, _ in CP.walk(top) if CP.SECRET.search(rel)]
    if secrets:
        return _fail("credentials", ["a credential-looking file is inside the restored tree (%s): the restore is kept at %s and not used" % (secrets[0], arr)])
    final_root, final_public = os.path.join(dest, "root"), os.path.join(dest, "public")
    open(os.path.join(store, PAUSE), "a").close()                                  # before the tree has its final name: nothing can start on it unpaused
    rec = {"guard": os.path.realpath(guard), "root": os.path.realpath(parent) + os.sep + os.path.basename(dest) + os.sep + "root",
           "public": os.path.realpath(parent) + os.sep + os.path.basename(dest) + os.sep + "public", "bound_at": time.time(), "pid": None,
           "restored_from": os.path.basename(setdir), "reason": str(reason).strip()}
    tmp = os.path.join(store, ".guard_binding.json.tmp")
    with open(tmp, "w") as f:
        json.dump(rec, f, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, os.path.join(store, "guard_binding.json"))
    record = {"format": "dfl-guarded-restore", "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "set": setdir, "set_descriptor_sha256": CP.sha(os.path.join(setdir, RS.DESCRIPTOR)),
              "guard": rec["guard"], "review_reason": rec["reason"], "paused": True, "credentials": "none inherited; run owner_control.py init for a fresh token",
              "deep_verified": True, "host_only": bool(host_only), "league": "not restored here (host only)" if host_only else "restored beside the store", "preflight": {"inodes": pre.get("inodes"), "filesystems": pre.get("filesystems")}}
    with open(os.path.join(arr, "RESTORE_RECORD.json"), "w") as f:
        json.dump(record, f, indent=1, sort_keys=True, default=str)
        f.flush()
        os.fsync(f.fileno())
    os.rename(arr, dest)                                                           # the last step: DEST exists only when everything above succeeded
    return {"ok": True, "dest": dest, "root": final_root, "public": final_public, "guard": rec["guard"], "paused": True,
            "next": "start the monitor on root/public with --guard; run gate; start the daemon with the same --guard; owner_control.py init for a fresh token"}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("restore")
    c.add_argument("--set", required=True)
    c.add_argument("--dest", required=True)
    c.add_argument("--guard", required=True)
    c.add_argument("--review-reason", required=True)
    c.add_argument("--allow-ram", action="store_true")
    c.add_argument("--host-only", action="store_true", help="for a host: restore store and public folder only, no league (the set is still deep-verified, league backup included)")
    a = ap.parse_args(argv)
    res = restore(a.set, a.dest, a.guard, a.review_reason, allow_ram=a.allow_ram, host_only=a.host_only)
    print(json.dumps(res, sort_keys=True, default=str))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())

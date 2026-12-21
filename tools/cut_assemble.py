#!/usr/bin/env python3
"""OFF-HOST ASSEMBLY of a recovery set for the RUNNING installation: the retained baseline (package + league) plus a host's cut (tools/host_cut.py) = one recovery set of the same run.
Runs on a machine with the full checkout and the league; never on the host, and never reads the host's files: its only inputs are the baseline folder, the package file and the cut folder
that the read-only export route delivered.

  cut_assemble.py baseline --package PKG.tar --league-root BUILD_ROOT --out BASE
      once, from the build side, before the build root is let go: BASE/PACKAGE.json, BASE/league/ (a verified league backup), BASE/BASELINE.json (package digest and identity, league identity and
      events, the digest of the manifest of the package's store, read from the tar without unpacking it)
  cut_assemble.py assemble --baseline BASE --package PKG.tar --cut CUT --work WORK --out SET [--no-preflight]
      binds the cut to the baseline (package id, commit, plan, builds, league id, canary, the install-time store manifest), rebuilds the store (package + the cut's delta) and requires its manifest to be
      EXACTLY the digest the host recorded at the cut, restores the public folder from its verified backup, restores the league, re-derives the owner's notes, the public release and the clock
      record and compares them with what the host said, and only then runs `recovery_set.py create` (the normal pre-flight included) and `verify --deep`. SET is a NEW folder.
  A refused assembly names the reason and leaves SET absent; the working folders it made are removed (they carry its MANIFEST.txt), the inputs are never touched.
"""
import argparse
import gzip
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import host_cut as HC  # noqa: E402
import public_backup as PBK  # noqa: E402
import recovery_set as RS  # noqa: E402

CUT_MEMBERS = ("public", "store_delta", "store_delta.json", "store_manifest.json.gz", "guard", "evidence")


class Refused(Exception):
    pass


def tar_store_manifest(package_tar):
    """-> (manifest {rel: [size, sha256]}, PACKAGE.json bytes) of the package's store.tar.gz, read in a stream (nothing is unpacked)."""
    man, pj = {}, None
    with tarfile.open(package_tar) as outer:
        names = outer.getnames()
        sname = next((n for n in names if n.endswith("/store.tar.gz")), None)
        jname = next((n for n in names if n.endswith("/PACKAGE.json")), None)
        if not sname or not jname:
            raise Refused("the package has no store.tar.gz or no PACKAGE.json")
        pj = outer.extractfile(jname).read()
        with tarfile.open(fileobj=outer.extractfile(sname), mode="r|gz") as inner:
            for m in inner:
                if m.isdir():
                    continue
                if not m.isreg():
                    raise Refused("the package's store holds an entry that is not a plain file: %s" % m.name)
                h = HC.hashlib.sha256()
                f = inner.extractfile(m)
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
                rel = os.path.normpath(m.name).replace(os.sep, "/")
                if not rel.startswith("store/"):
                    raise Refused("the package's store holds a file outside store/: %s" % m.name)
                man[rel[len("store/"):]] = [m.size, h.hexdigest()]
    return man, pj


def unpack_store(package_tar, dest):
    with tarfile.open(package_tar) as outer:
        sname = next(n for n in outer.getnames() if n.endswith("/store.tar.gz"))
        with tarfile.open(fileobj=outer.extractfile(sname), mode="r|gz") as inner:
            inner.extractall(dest, filter="data")


def baseline(package_tar, league_root, out):
    out = os.path.abspath(out)
    if os.path.exists(out):
        raise Refused("%s exists: a baseline is never overwritten" % out)
    package_tar = os.path.abspath(package_tar)
    man, pjb = tar_store_manifest(package_tar)
    pj = json.loads(pjb)
    os.makedirs(out)
    with open(os.path.join(out, "PACKAGE.json"), "wb") as f:
        f.write(pjb)
    lg = os.path.join(os.path.abspath(league_root), "league")
    inc = []
    for n in RS.CTL_FILES:
        if os.path.exists(os.path.join(lg, "ctl", n)):
            inc += ["--include", os.path.join(lg, "ctl", n)]
    RS.py([os.path.join(HERE, "league_backup.py"), "create", os.path.join(lg, "league.db"), os.path.join(out, "league")] + inc + ["--note", "baseline league of " + str(pj.get("id"))])
    RS.py([os.path.join(HERE, "league_backup.py"), "verify", os.path.join(out, "league"), "--deep"])
    mf = HC.jload(os.path.join(out, "league", "BACKUP_MANIFEST.json"))
    sj = pj["store"]
    problems = []
    if mf.get("league_id") != sj.get("league_id"):
        problems.append("the league's id is not the package's league id")
    if int(mf["journal_head"]["seq"]) != int(sj["events"]):
        problems.append("the league has %s events, the package's store %s" % (mf["journal_head"]["seq"], sj["events"]))
    if man.get("plan.json", [0, None])[1] != sj.get("plan_sha256") or man.get("builds.json", [0, None])[1] != sj.get("builds_sha256"):
        problems.append("the package's store does not match its own PACKAGE.json (plan or builds digest)")
    if problems:
        shutil.rmtree(out)                                      # the folder just made by this call
        raise Refused("; ".join(problems))
    doc = {"format": "dfl-cut-baseline", "format_version": 1, "package": {"file": os.path.basename(package_tar), "bytes": os.path.getsize(package_tar), "sha256": HC.sha_file(package_tar),
                                                                           "id": pj.get("id"), "commit": pj.get("commit"), "package_json_sha256": HC.sha_file(os.path.join(out, "PACKAGE.json"))},
           "store": {"files": len(man), "manifest_sha256": HC.manifest_digest(man), "plan_sha256": sj["plan_sha256"], "builds_sha256": sj["builds_sha256"], "events": sj["events"]},
           "league": {"league_id": mf["league_id"], "events": mf["journal_head"]["seq"], "manifest_sha256": HC.sha_file(os.path.join(out, "league", "BACKUP_MANIFEST.json"))},
           "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    HC.write_json(os.path.join(out, "BASELINE.json"), doc)
    return {"ok": True, "baseline": out, **doc}


def need(cond, msg):
    if not cond:
        raise Refused(msg)


def assemble(base, package_tar, cutdir, work, out, preflight=True):
    base, package_tar, cutdir, work, out = (os.path.abspath(x) for x in (base, package_tar, cutdir, work, out))
    if os.path.exists(out) or os.path.exists(out + ".partial"):
        raise Refused("%s (or its .partial) exists: a set is never overwritten" % out)
    if os.path.exists(work):
        raise Refused("%s exists: the working folder must be new" % work)
    facts = {}
    os.makedirs(work)
    with open(os.path.join(work, "MANIFEST.txt"), "w") as f:
        f.write("made by tools/cut_assemble.py; this folder belongs to that run\n")
    try:
        # ---- the baseline and what it says about the package
        bl = HC.jload(os.path.join(base, "BASELINE.json"))
        need(bl.get("format") == "dfl-cut-baseline", "not a baseline folder")
        need(HC.sha_file(package_tar) == bl["package"]["sha256"], "the package file is not the baseline's package (digest differs)")
        need(HC.sha_file(os.path.join(base, "PACKAGE.json")) == bl["package"]["package_json_sha256"], "the baseline's PACKAGE.json was altered")
        need(HC.sha_file(os.path.join(base, "league", "BACKUP_MANIFEST.json")) == bl["league"]["manifest_sha256"], "the baseline's league backup manifest was altered")
        # ---- the cut, by itself
        v = HC.verify(cutdir, os.path.join(base, "PACKAGE.json"))
        need(v["ok"], "the cut is not valid: " + "; ".join(v["problems"]))
        cd = v["desc"]
        run = cd["run"]
        pj = HC.jload(os.path.join(base, "PACKAGE.json"))
        for k, want in (("package_id", bl["package"]["id"]), ("commit", bl["package"]["commit"]), ("plan_sha256", bl["store"]["plan_sha256"]), ("builds_sha256", bl["store"]["builds_sha256"]),
                        ("league_id", bl["league"]["league_id"])):
            need(run.get(k) == want, "MIXED RUN: the cut's %s (%s) is not the baseline's (%s)" % (k, run.get(k), want))
        need(cd["store"]["baseline_manifest_sha256"] == bl["store"]["manifest_sha256"], "MIXED RUN: the host's install-time store manifest is not the package's store (digest differs)")
        facts["binding"] = {"package_id": run["package_id"], "commit": run["commit"], "plan_sha256": run["plan_sha256"], "league_id": run["league_id"], "cut_taken_at": cd["taken_at"]}
        # ---- unpack the cut (names are checked first; plain files and folders only)
        cx = os.path.join(work, "cut")
        with tarfile.open(os.path.join(cutdir, "cut.tar")) as tf:
            for m in tf.getmembers():
                need(m.isfile() or m.isdir(), "the cut holds an entry that is not a plain file or folder: %s" % m.name)
                need(m.name.split("/")[0] in CUT_MEMBERS, "the cut holds an unexpected part: %s" % m.name)
            tf.extractall(cx, filter="data")
        for needed in ("public", "store_delta.json", "store_manifest.json.gz"):
            need(os.path.exists(os.path.join(cx, needed)), "MISSING STATE: the cut has no %s" % needed)
        pv = PBK.verify(os.path.join(cx, "public"))
        need(pv["ok"], "the public backup in the cut does not verify: %s" % "; ".join(pv["problems"][:3]))
        need(pv["manifest_digest"] == cd["components"]["public"]["manifest_digest"], "MIXED RUN: the public backup is not the one CUT.json recorded")
        delta = HC.jload(os.path.join(cx, "store_delta.json"))
        # ---- the store: package + delta, and it must be the host's store, byte for byte
        root = os.path.join(work, "root")
        pubdir = os.path.join(work, "public")
        os.makedirs(root)
        unpack_store(package_tar, root)
        store = os.path.join(root, "store")
        base_m = HC.manifest(store)
        need(HC.manifest_digest(base_m) == bl["store"]["manifest_sha256"], "the package's store, unpacked, is not the baseline's (digest differs)")
        for rel in delta["deleted"]:
            os.unlink(os.path.join(store, rel))
        for rel, (size, sha) in delta["changed"].items():
            src = os.path.join(cx, "store_delta", rel)
            need(os.path.isfile(src), "MISSING STATE: the cut lacks the changed file %s" % rel)
            need([os.path.getsize(src), HC.sha_file(src)] == [size, sha], "the cut's copy of %s is not the file its manifest recorded" % rel)
            dst = os.path.join(store, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
        m_now = HC.manifest(store)
        need(HC.manifest_digest(m_now) == cd["store"]["manifest_sha256"], "the rebuilt store is NOT the host's store at the cut (manifest digest differs): refused")
        with gzip.open(os.path.join(cx, "store_manifest.json.gz")) as g:
            need(HC.sha_bytes(g.read()) == HC.sha_bytes(HC.canon(m_now)), "the manifest the cut carried is not the rebuilt store's")
        facts["store"] = {"files": len(m_now), "from_package": len(m_now) - len(delta["changed"]), "from_cut": len(delta["changed"]), "deleted": len(delta["deleted"]), "manifest_sha256": cd["store"]["manifest_sha256"]}
        # ---- what the rebuilt store itself says must be what the host said
        nf = HC.notes_facts(store)
        need(nf == cd["state"]["owner_notes"], "the owner's notes are not what the host recorded (count, last sequence or digests differ)")
        need(nf["contiguous"], "the owner's note sequence is not contiguous")
        r = PBK.restore(os.path.join(cx, "public"), pubdir)
        need(r["ok"], "the public folder did not restore: %s" % "; ".join(r.get("problems", [])[:3]))
        need(HC.latest_release(pubdir) == cd["state"]["public_latest_release"], "the restored public release is not the host's (%s vs %s)" % (HC.latest_release(pubdir), cd["state"]["public_latest_release"]))
        problem = RS.restore_league(os.path.join(base, "league"), os.path.join(root, "league"))
        need(problem is None, "the league did not restore: %s" % problem)
        facts["state"] = {"public_latest_release": cd["state"]["public_latest_release"], "owner_notes": nf, "position": cd["freeze"]["position_before"], "guard_tripped_at_cut": cd["state"]["guard_tripped"],
                          "guard_run_open_at_cut": cd["state"]["guard_run_open"]}
        # ---- the set: the normal create (pre-flight included), then the deep verification
        args = [os.path.join(HERE, "recovery_set.py"), "create", "--root", root, "--public", pubdir, "--out", out, "--note", "same-run set: baseline %s + cut taken %s" % (bl["package"]["id"], cd["taken_at"])]
        if not preflight:
            args.append("--no-preflight")
        p = subprocess.run([sys.executable, "-I", "-B"] + args, capture_output=True, text=True)
        need(p.returncode == 0, "recovery_set create refused: %s" % (p.stdout + p.stderr)[-500:])
        cj_ = json.loads(p.stdout)
        facts["create"] = {"preflight_run": preflight, "seconds": cj_.get("seconds"), "public_events": (cj_.get("public") or {}).get("public_events"), "built_events": (cj_.get("store") or {}).get("built_events"), "league_events": (cj_.get("league") or {}).get("events")}
        p = subprocess.run([sys.executable, "-I", "-B", os.path.join(HERE, "recovery_set.py"), "verify", out, "--deep"], capture_output=True, text=True)
        need(p.returncode == 0, "the set did not verify deeply: %s" % (p.stdout + p.stderr)[-500:])
        facts["deep_verify"] = True
        binding = {"format": "dfl-same-run-binding", "baseline": bl, "cut": {"taken_at": cd["taken_at"], "tar_sha256": cd["tar"]["sha256"], "freeze": cd["freeze"], "store": cd["store"], "state": cd["state"]},
                   "set": out, "facts": facts}
        HC.write_json(out + ".binding.json", binding)
        return {"ok": True, "set": out, "binding": out + ".binding.json", **facts}
    finally:
        if os.path.exists(os.path.join(work, "MANIFEST.txt")):
            shutil.rmtree(work)                                                           # the folder this call made


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("baseline")
    b.add_argument("--package", required=True)
    b.add_argument("--league-root", required=True)
    b.add_argument("--out", required=True)
    s = sub.add_parser("assemble")
    s.add_argument("--baseline", required=True)
    s.add_argument("--package", required=True)
    s.add_argument("--cut", required=True)
    s.add_argument("--work", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--no-preflight", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "baseline":
            res = baseline(a.package, a.league_root, a.out)
        else:
            res = assemble(a.baseline, a.package, a.cut, a.work, a.out, not a.no_preflight)
    except (Refused, HC.Refused, PBK.Failed, RS.Failed) as e:
        res = {"ok": False, "problems": [str(e)]}
    print(json.dumps(res, sort_keys=True))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""HOST CUT: the mutable state of a running rehearsal installation, as one coherent cut for the off-host job. Runs on the host from the installed tree; needs no league data.

  host_cut.py baseline --root SRV --out FILE                      once, at install, BEFORE the first start: the digest of every file of the freshly extracted store
  host_cut.py cut --root SRV --public PUB --guard G --evidence EV --package-json PACKAGE.json --baseline FILE --out CUT [--note T]
  host_cut.py verify CUT [--package-json F]                       what can be recomputed from the cut alone (the off-host job runs it first)

THE SPLIT. What never changes after install (plan, builds, feed, games, honors, playback, stats, stories, transactions: the package's store) is retained OFF the host, in the package, bound by
digest. What the running installation changes is small: the clock and its log, the owner's notes and their lock, the guard binding, the hand-over files and the public folder. A cut therefore carries
  * the DELTA of the store against the install-time manifest (files added or changed, and the names of files removed), each with its digest, and
  * the digest of the WHOLE store's manifest at the cut: the off-host job rebuilds the store from the package plus the delta and must reproduce that digest exactly,
  * the public folder as a verified backup (tools/public_backup.py; hidden files and the reference closure included),
  * the monitor folder's and the evidence folder's files, as they were.
Nothing in the cut can be a file the package already holds, so it stays small, and a store that was changed behind the installation's back (a file that is neither the package's nor a recorded change)
cannot be mistaken for the package's.

THE FREEZE is the OPERATOR'S pause (`broadcast_run.py pause`), made first and undone afterwards (`broadcast_run.py resume --guard`) by the person running the procedure. This tool never pauses or
resumes. It refuses unless the store holds PAUSE and the clock is not running, and it records the position before and after and every store or public file whose size or time changed while it ran:
a cut whose position moved, or whose files moved under the copy, is refused (a partial cut is kept as OUT.partial, never served).

The owner token is not in the store or the cut (it lives beside the store; a restore issues a new one). The parts are packed into ONE file, cut.tar, which the read-only export route serves as an
ordinary visible file (it refuses hidden files; the public backup has some). CUT.json is written last and binds the cut to its run by identity and digests.
"""
import argparse
import gzip
import hashlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import public_backup as PBK  # noqa: E402

FORMAT = "dfl-host-cut"
NOTES = os.path.join("owner_control", "review", "notes.jsonl")


class Refused(Exception):
    pass


def sha_file(p):
    return PBK.sha_file(p)


def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def jload(p):
    with open(p, "rb") as f:
        return json.loads(f.read())


def canon(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def child(tool, args, timeout=300):
    return subprocess.run([sys.executable, "-I", "-B", os.path.join(HERE, tool)] + [str(a) for a in args], capture_output=True, text=True, timeout=timeout)


def status(root):
    p = child("broadcast_run.py", ["status", "--root", root], 90)
    try:
        return json.loads(p.stdout)
    except ValueError:
        raise Refused("the broadcast status could not be read: %s" % (p.stderr or p.stdout)[-200:])


def manifest(folder):
    """-> {rel: [size, sha256]} of every regular file under FOLDER. A symbolic link, a device or any other kind of entry is refused: nothing but plain files can be bound by digest."""
    out = {}
    folder = os.path.abspath(folder)
    for d, dn, names in os.walk(folder, followlinks=False):
        for n in list(dn):
            if os.path.islink(os.path.join(d, n)):
                raise Refused("%s is a symbolic link: the store holds only plain files" % os.path.join(d, n))
        for n in names:
            p = os.path.join(d, n)
            st = os.lstat(p)
            if not stat.S_ISREG(st.st_mode):
                raise Refused("%s is not a plain file" % p)
            out[os.path.relpath(p, folder).replace(os.sep, "/")] = [st.st_size, sha_file(p)]
    return out


def manifest_digest(m):
    return sha_bytes(canon(m))


def notes_facts(store, path=None):
    """The owner-note chain's facts. PATH: read this file (the copy a cut holds) instead of the live one."""
    p = path or os.path.join(store, NOTES)
    if not os.path.exists(p):
        return {"count": 0, "last_seq": 0, "tip_sha256": None, "file_sha256": None, "contiguous": True}
    with open(p, "rb") as f:
        raw = f.read()
    lines = [l for l in raw.split(b"\n") if l.strip()]
    seqs = []
    for l in lines:
        try:
            seqs.append(int(json.loads(l)["seq"]))
        except (ValueError, KeyError, TypeError):
            raise Refused("an owner note line is unreadable: the note chain cannot be bound")
    return {"count": len(lines), "last_seq": seqs[-1] if seqs else 0, "tip_sha256": sha_bytes(lines[-1]) if lines else None, "file_sha256": sha_bytes(raw), "contiguous": seqs == list(range(1, len(seqs) + 1))}


def run_identity(store, package_json):
    pj = jload(package_json)
    builds = jload(os.path.join(store, "builds.json"))
    canary = os.path.join(store, "CANARY.txt")
    return {"package_id": pj.get("id"), "commit": pj.get("commit"), "package_json_sha256": sha_file(package_json), "plan_sha256": sha_file(os.path.join(store, "plan.json")),
            "builds_sha256": sha_file(os.path.join(store, "builds.json")), "league_id": builds.get("league_id"), "canary_sha256": sha_file(canary) if os.path.exists(canary) else None}


def latest_release(public):
    p = os.path.join(public, "latest.json")
    return jload(p).get("release") if os.path.exists(p) else None


def write_json(path, obj):
    with open(path + ".tmp", "w") as f:
        json.dump(obj, f, indent=1, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(path + ".tmp", path)


def baseline(root, out):
    store = os.path.join(os.path.abspath(root), "store")
    if os.path.exists(os.path.join(store, "clock.json")) or os.path.exists(os.path.join(store, "PAUSE")):
        raise Refused("the store has a clock or a pause file: the baseline is taken before the first start")
    m = manifest(store)
    write_json(out, {"format": "dfl-store-baseline", "format_version": 1, "files": len(m), "manifest_sha256": manifest_digest(m), "manifest": m})
    return {"ok": True, "baseline": out, "files": len(m), "manifest_sha256": manifest_digest(m)}


def cut(root, public, guard, evidence, package_json, baseline_file, out, note=None, fsync=True):
    root, public, guard, evidence, out = (os.path.abspath(x) for x in (root, public, guard, evidence, out))
    store = os.path.join(root, "store")
    if os.path.exists(out) or os.path.exists(out + ".partial"):
        raise Refused("%s (or its .partial) exists: a cut is never overwritten" % out)
    if not os.path.exists(os.path.join(store, "PAUSE")):
        raise Refused("the store is not paused: the freeze is the operator's pause (broadcast_run.py pause); nothing was copied")
    st0 = status(root)
    clk0 = st0.get("clock") or {}
    if clk0.get("state") == "running" or not st0.get("paused_file"):
        raise Refused("the clock is not held (state %r): nothing was copied" % clk0.get("state"))
    base = jload(baseline_file)
    if base.get("format") != "dfl-store-baseline" or manifest_digest(base["manifest"]) != base.get("manifest_sha256"):
        raise Refused("the baseline file is not a store baseline, or it was altered")
    pos0 = st0.get("position_now")
    t0 = time.time()
    part = out + ".partial"
    work = os.path.join(part, "work")
    os.makedirs(work)
    m1 = manifest(store)
    pub = PBK.create(public, os.path.join(work, "public"), "public", fsync=fsync)
    delta = {rel: v for rel, v in m1.items() if base["manifest"].get(rel) != v}
    deleted = sorted(rel for rel in base["manifest"] if rel not in m1)
    for rel in delta:                                                                   # the changed files, copied once, each re-checked against the digest taken just before
        src = os.path.join(store, rel)
        dst = os.path.join(work, "store_delta", rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(src, dst)
        if [os.path.getsize(dst), sha_file(dst)] != delta[rel]:
            raise Refused("%s changed while it was copied: the freeze did not hold; the partial cut is kept as %s" % (rel, part))
    # What the cut says about the owner notes and the public release describes the bytes IT HOLDS (the copies made under the pause), never the live files read later: the owner page is
    # not stopped by the operator's pause, so a note can be saved while the rest of the cut is still being written.
    held_notes = os.path.join(work, "store_delta", NOTES)
    if os.path.exists(held_notes):
        notes_held = notes_facts(store, held_notes)
    elif NOTES in m1:                                                                   # unchanged from the baseline: the live file is the captured one only if its digest says so
        notes_held = notes_facts(store)
        if notes_held["file_sha256"] != m1[NOTES][1]:
            raise Refused("the owner notes changed after they were hashed: the freeze did not hold; the partial cut is kept as %s" % part)
    else:
        notes_held = notes_facts(store)
    for name, src in (("guard", guard), ("evidence", evidence)):
        dst = os.path.join(work, name)
        os.makedirs(dst)
        for d, dn, names in os.walk(src, followlinks=False):
            dn[:] = [x for x in dn if not os.path.islink(os.path.join(d, x))]
            for n in names:
                p = os.path.join(d, n)
                if os.path.islink(p) or not os.path.isfile(p):
                    continue
                q = os.path.join(dst, os.path.relpath(p, src))
                os.makedirs(os.path.dirname(q), exist_ok=True)
                shutil.copyfile(p, q)
    m2 = manifest(store)
    st1 = status(root)
    pos1 = st1.get("position_now")
    if m2 != m1:
        moved = sorted(rel for rel in set(m1) | set(m2) if m1.get(rel) != m2.get(rel))
        raise Refused("store files changed under the cut (%s ...): the freeze did not hold; the partial cut is kept as %s" % (", ".join(moved[:3]), part))
    if pos0 is None or pos1 is None or abs(pos1 - pos0) > 0.05 or (st1.get("clock") or {}).get("state") == "running":
        raise Refused("the position moved while the cut was taken (%s to %s): the freeze did not hold; the partial cut is kept as %s" % (pos0, pos1, part))
    ident = run_identity(store, package_json)
    release_held = latest_release(os.path.join(work, "public", PBK.FILES))
    mz = io.BytesIO()
    with gzip.GzipFile(fileobj=mz, mode="wb", mtime=0, compresslevel=6) as g:
        g.write(canon(m1))
    with open(os.path.join(work, "store_manifest.json.gz"), "wb") as f:
        f.write(mz.getvalue())
    write_json(os.path.join(work, "store_delta.json"), {"changed": {rel: v for rel, v in sorted(delta.items())}, "deleted": deleted})
    tar = os.path.join(part, "cut.tar")
    with tarfile.open(tar, "w", format=tarfile.PAX_FORMAT) as tf:
        for name in sorted(os.listdir(work)):
            if name.startswith("."):                                                    # the name lock the public backup keeps beside its output (.public.lock): bookkeeping, not state
                continue
            tf.add(os.path.join(work, name), arcname=name, recursive=True)
    shutil.rmtree(work)                                                                 # the working folder this tool just made
    desc = {"format": FORMAT, "format_version": 2, "note": note, "taken_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "run": ident,
            "freeze": {"pause_file_mtime": os.stat(os.path.join(store, "PAUSE")).st_mtime, "position_before": pos0, "position_after": pos1, "clock_state_before": clk0.get("state"),
                       "clock_state_after": (st1.get("clock") or {}).get("state"), "seconds_copying": round(time.time() - t0, 2)},
            "state": {"public_latest_release": release_held, "owner_notes": notes_held, "guard_tripped": os.path.exists(os.path.join(guard, "TRIPPED")),
                      "guard_run_open": os.path.exists(os.path.join(guard, "RUN_OPEN")), "clock_sha256": (m1.get("clock.json") or [None, None])[1]},
            "store": {"files": len(m1), "manifest_sha256": manifest_digest(m1), "baseline_manifest_sha256": base["manifest_sha256"], "changed": len(delta), "deleted": deleted[:20],
                      "changed_names": sorted(delta)[:60]},
            "components": {"public": {"manifest_digest": pub["manifest_digest"], "quiescent": pub["quiescent"]}},
            "tar": {"name": "cut.tar", "bytes": os.path.getsize(tar), "sha256": sha_file(tar)}}
    live = notes_facts(store)
    if live["file_sha256"] != notes_held["file_sha256"]:                                # saved after the capture: not in this cut (a note after the cut, as any later one), and said so
        desc["state"]["owner_notes_after_capture"] = {"count": live["count"], "last_seq": live["last_seq"]}
    write_json(os.path.join(part, "CUT.json"), desc)
    os.replace(part, out)
    PBK.fsync_dir(os.path.dirname(out))
    return {"ok": True, "cut": out, **{k: desc[k] for k in ("run", "freeze", "state", "store", "tar")}}


def verify(cutdir, package_json=None):
    """Everything that can be recomputed from the cut alone."""
    cutdir = os.path.abspath(cutdir)
    problems = []
    dp = os.path.join(cutdir, "CUT.json")
    if cutdir.endswith((".partial", ".staging", ".rejected")) or not os.path.isfile(dp):
        return {"ok": False, "problems": ["no CUT.json: an unfinished or missing cut is not valid"]}
    try:
        d = jload(dp)
    except ValueError:
        return {"ok": False, "problems": ["CUT.json is not readable JSON"]}
    if d.get("format") != FORMAT or d.get("format_version") != 2:
        problems.append("not a host cut of this format")
        return {"ok": False, "problems": problems}
    tp = os.path.join(cutdir, d.get("tar", {}).get("name", "cut.tar"))
    if not os.path.isfile(tp):
        problems.append("cut.tar is missing")
    elif os.path.getsize(tp) != d["tar"]["bytes"] or sha_file(tp) != d["tar"]["sha256"]:
        problems.append("cut.tar is not the file CUT.json recorded")
    if package_json and d["run"].get("package_json_sha256") != sha_file(package_json):
        problems.append("the cut is not from the package the baseline names (PACKAGE.json digest differs)")
    fz = d.get("freeze", {})
    if fz.get("position_before") is None or abs((fz.get("position_after") or 0) - fz["position_before"]) > 0.05:
        problems.append("the freeze did not hold (the position moved while the cut was taken)")
    if not d.get("state", {}).get("owner_notes", {}).get("contiguous", False):
        problems.append("the owner's note sequence is not contiguous")
    return {"ok": not problems, "problems": problems, "cut": cutdir, "desc": d}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("baseline")
    b.add_argument("--root", required=True)
    b.add_argument("--out", required=True)
    c = sub.add_parser("cut")
    for k in ("root", "public", "guard", "evidence", "package-json", "baseline", "out"):
        c.add_argument("--" + k, required=True)
    c.add_argument("--note")
    v = sub.add_parser("verify")
    v.add_argument("cut")
    v.add_argument("--package-json")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "baseline":
            res = baseline(a.root, a.out)
        elif a.cmd == "cut":
            res = cut(a.root, a.public, a.guard, a.evidence, a.package_json, a.baseline, a.out, a.note)
        else:
            res = verify(a.cut, a.package_json)
            res.pop("desc", None)
    except (Refused, PBK.Failed) as e:
        res = {"ok": False, "problems": [str(e)]}
    print(json.dumps(res, sort_keys=True))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())

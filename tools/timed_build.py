#!/usr/bin/env python3
"""The R1 builder run under ONE monotonic deadline (docs/OPERATOR_CHECKLIST_R1_2026-12-22.md). Standard library only; Linux (reads /proc).

  timed_build.py check-env [--python PY] [--require-python 3.12] [--min-numpy 1.26]
        Runs the ISOLATED interpreter that will build (`PY -I`) and prints its version, its path and NumPy's version; exit 1 unless they are what the build needs.
  timed_build.py run --root R --seed N --events K --report FILE --log FILE [--deadline-s 5400] [--warn-s 3600] [--min-free-gb 4] [--min-free-inodes 200000] [--python PY]
        `broadcast_build.py init` and then `step` as ONE job: one deadline for both (never one allowance per command), a warning once at --warn-s, the step is never started after an
        init that failed or after the deadline, every child process group is stopped on failure, deadline, signal or low disk, and the exit status is nonzero unless both phases finished cleanly.
        While it runs it samples every --sample-s seconds: the memory of the whole process tree, the system's minimum available memory, the maximum swap in use, the minimum free disk and
        free inodes, and kernel out-of-memory kills (cgroup counter, when readable). The report holds OPERATIONAL NUMBERS ONLY (no seed, no path of the league, no output of the builder):
        phase times, peaks, minima, outcome. The builder's own output goes to --log (mode 0600), which stays private.
Exit status: 0 complete; 1 a phase failed; 2 deadline; 3 low disk or inodes; 4 interrupted by a signal; 5 environment check failed."""
import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILDER = os.path.join(ROOT, "tools", "broadcast_build.py")
FORMAT = "dfl-timed-build-report"
PAGE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
EXIT = {"complete": 0, "failed": 1, "deadline": 2, "disk": 3, "interrupted": 4, "env": 5}
ENV_PROBE = ("import json, sys\n"
             "out = {'executable': sys.executable, 'version': list(sys.version_info[:3]), 'flags_isolated': bool(sys.flags.isolated)}\n"
             "try:\n"
             "    import numpy\n"
             "    out['numpy'] = numpy.__version__\n"
             "    out['numpy_file'] = numpy.__file__\n"
             "except Exception as e:\n"
             "    out['numpy_error'] = type(e).__name__ + ': ' + str(e)[:120]\n"
             "print(json.dumps(out))\n")


def version_tuple(text):
    parts = []
    for p in str(text).split(".")[:3]:
        digits = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts + [0] * (3 - len(parts)))


# ---------------------------------------------------------------------------------------------------------------------------------- /proc
def proc_table():
    """{pid: (ppid, pgid, rss_bytes, state)} for every process that can be read."""
    t = {}
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            with open("/proc/%s/stat" % name) as f:
                rest = f.read().rsplit(")", 1)[1].split()
            t[int(name)] = (int(rest[1]), int(rest[2]), int(rest[21]) * PAGE, rest[0])
        except (OSError, IndexError, ValueError):
            continue
    return t


def tree_pids(table, root_pid):
    seen, todo = {root_pid}, [root_pid]
    while todo:
        p = todo.pop()
        for pid, (ppid, _g, _r, _s) in table.items():
            if ppid == p and pid not in seen:
                seen.add(pid)
                todo.append(pid)
    return seen


def tree_rss(root_pid):
    table = proc_table()
    return sum(table[p][2] for p in tree_pids(table, root_pid) if p in table)


def group_members(pgid):
    """The live members of a process group (a zombie waiting to be reaped has stopped and is not counted)."""
    return sorted(pid for pid, (_pp, g, _r, st) in proc_table().items() if g == pgid and st != "Z")


def meminfo():
    out = {}
    with open("/proc/meminfo") as f:
        for ln in f:
            k, _, v = ln.partition(":")
            out[k] = int(v.split()[0]) * 1024
    return out


def oom_kills():
    """The kernel's out-of-memory kill count for this cgroup, or None when it cannot be read."""
    try:
        with open("/proc/self/cgroup") as f:
            rel = next(ln.strip().split("::", 1)[1] for ln in f if ln.startswith("0::"))
        with open("/sys/fs/cgroup%s/memory.events" % rel) as f:
            for ln in f:
                k, _, v = ln.partition(" ")
                if k == "oom_kill":
                    return int(v)
    except (OSError, StopIteration, ValueError, IndexError):
        pass
    return None


def stop_group(pgid, grace_s=10.0, sleep=time.sleep):
    """TERM the whole process group, wait up to grace_s, then KILL what is left. -> number of processes that survived the KILL (0 when clean)."""
    for sig, wait in ((signal.SIGTERM, grace_s), (signal.SIGKILL, 5.0)):
        try:
            os.killpg(pgid, sig)
        except ProcessLookupError:
            return 0
        end = time.monotonic() + wait
        while time.monotonic() < end:
            if not group_members(pgid):
                return 0
            sleep(0.1)
    return len(group_members(pgid))


# ---------------------------------------------------------------------------------------------------------------------------------- the environment check
def check_env(python, require_python, min_numpy, report=None):
    """Runs `python -I` (the isolated interpreter the builder uses). -> (ok, facts, [messages])."""
    msgs = []
    try:
        p = subprocess.run([python, "-I", "-c", ENV_PROBE], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, {}, ["cannot run %s -I: %s" % (python, e)]
    if p.returncode != 0:
        return False, {}, ["the isolated interpreter failed: %s" % (p.stderr or p.stdout)[-200:]]
    facts = json.loads(p.stdout.strip().splitlines()[-1])
    ok = True
    ver = tuple(facts["version"])
    if require_python and ver[:2] != version_tuple(require_python)[:2]:
        ok = False
        msgs.append("Python %d.%d.%d, need %s" % (ver + (require_python,)))
    if not facts.get("flags_isolated"):
        ok = False
        msgs.append("the interpreter did not run in isolated mode")
    if "numpy" not in facts:
        ok = False
        msgs.append("NumPy cannot be imported by the isolated interpreter (%s)" % facts.get("numpy_error"))
    elif version_tuple(facts["numpy"]) < version_tuple(min_numpy):
        ok = False
        msgs.append("NumPy %s is older than %s" % (facts["numpy"], min_numpy))
    return ok, facts, msgs


# ---------------------------------------------------------------------------------------------------------------------------------- the run
class Sampler:
    def __init__(self, path):
        self.path = path
        self.peak_rss = 0
        self.min_avail = None
        self.max_swap = 0
        self.min_disk = None
        self.min_inodes = None
        self.n = 0

    def take(self, pid):
        self.n += 1
        if pid is not None:
            self.peak_rss = max(self.peak_rss, tree_rss(pid))
        mi = meminfo()
        av = mi.get("MemAvailable")
        if av is not None:
            self.min_avail = av if self.min_avail is None else min(self.min_avail, av)
        self.max_swap = max(self.max_swap, mi.get("SwapTotal", 0) - mi.get("SwapFree", 0))
        free = shutil.disk_usage(self.path).free
        inodes = os.statvfs(self.path).f_favail
        self.min_disk = free if self.min_disk is None else min(self.min_disk, free)
        self.min_inodes = inodes if self.min_inodes is None else min(self.min_inodes, inodes)
        return free, inodes

    def numbers(self):
        mb = lambda b: None if b is None else round(b / 1e6, 1)
        return {"samples": self.n, "peak_process_tree_rss_mb": mb(self.peak_rss), "min_mem_available_mb": mb(self.min_avail), "max_swap_used_mb": mb(self.max_swap),
                "min_disk_free_mb": mb(self.min_disk), "min_inodes_free": self.min_inodes}


def write_private(path, text):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)


def run_phases(phases, work_path, log_path, report_path, deadline_s=5400.0, warn_s=3600.0, min_free_bytes=4e9, min_inodes=200000, sample_s=5.0, poll_s=0.5,
               facts=None, clock=time.monotonic, say=print):
    """phases: [(name, argv)]. ONE deadline for all of them. -> exit status. The report is written in every outcome."""
    t0 = clock()
    rep = {"format": FORMAT, "deadline_s": deadline_s, "warn_s": warn_s, "min_free_gb": min_free_bytes / 1e9, "min_free_inodes": min_inodes, "environment": facts or {}, "phases": [],
           "warned_at_s": None, "outcome": None, "leftover_processes": 0}
    sampler, interrupted, oom0 = Sampler(work_path), [], oom_kills()
    old = {}

    def handler(signum, _frame):
        interrupted.append(signum)

    for s in (signal.SIGTERM, signal.SIGINT):
        old[s] = signal.signal(s, handler)
    outcome = "complete"
    log = os.fdopen(os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "ab")
    try:
        for name, argv in phases:
            if outcome != "complete":
                rep["phases"].append({"name": name, "started": False, "why": "not started: " + outcome})
                continue
            if clock() - t0 >= deadline_s:
                outcome = "deadline"
                rep["phases"].append({"name": name, "started": False, "why": "not started: the deadline had passed"})
                continue
            free, inodes = sampler.take(None)
            if free < min_free_bytes or inodes < min_inodes:
                outcome = "disk"
                rep["phases"].append({"name": name, "started": False, "why": "not started: free disk or inodes under the floor"})
                continue
            say("%s: started at %.0f s" % (name, clock() - t0))
            ph = {"name": name, "started": True, "started_s": round(clock() - t0, 1)}
            p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            pgid, last_sample, why = p.pid, 0.0, None
            while p.poll() is None:
                now = clock() - t0
                if interrupted:
                    why = "interrupted"
                elif now >= deadline_s:
                    why = "deadline"
                elif now - last_sample >= sample_s or last_sample == 0.0:
                    free, inodes = sampler.take(p.pid)
                    last_sample = now or 1e-9
                    if free < min_free_bytes or inodes < min_inodes:
                        why = "disk"
                if rep["warned_at_s"] is None and now >= warn_s:
                    rep["warned_at_s"] = round(now, 1)
                    say("WARNING: %.0f s have passed; the build is behind schedule (the deadline is %.0f s)" % (now, deadline_s))
                if why:
                    break
                time.sleep(poll_s)
            if why:
                outcome = why
                rep["leftover_processes"] += stop_group(pgid)
                p.wait()
                ph["stopped"] = why
            else:
                rc = p.returncode
                ph["rc"] = rc
                if rc != 0:
                    outcome = "failed"
                if group_members(pgid):                      # a finished command must leave nothing running
                    rep["leftover_processes"] += stop_group(pgid)
            sampler.take(None)
            ph["ended_s"] = round(clock() - t0, 1)
            ph["wall_s"] = round(ph["ended_s"] - ph["started_s"], 1)
            rep["phases"].append(ph)
            say("%s: %s after %.0f s" % (name, "finished rc=%s" % ph.get("rc") if "rc" in ph else "STOPPED (%s)" % ph["stopped"], ph["wall_s"]))
    finally:
        log.close()
        for s, h in old.items():
            signal.signal(s, h)
    oom1 = oom_kills()
    rep["outcome"] = outcome
    rep["total_wall_s"] = round(clock() - t0, 1)
    rep["oom_kills_during"] = None if oom0 is None or oom1 is None else oom1 - oom0
    rep.update(sampler.numbers())
    write_private(report_path, json.dumps(rep, indent=1, sort_keys=True) + "\n")
    if rep["leftover_processes"]:
        say("WARNING: %d process(es) could not be stopped" % rep["leftover_processes"])
    return EXIT[outcome]


def cmd_check_env(a):
    ok, facts, msgs = check_env(a.python, a.require_python, a.min_numpy)
    print(json.dumps({"python": facts.get("version"), "numpy": facts.get("numpy"), "isolated": facts.get("flags_isolated"), "ok": ok, "problems": msgs}, sort_keys=True))
    return 0 if ok else EXIT["env"]


def cmd_run(a):
    ok, facts, msgs = check_env(a.python, a.require_python, a.min_numpy)
    if not ok:
        print("environment check failed: " + "; ".join(msgs), file=sys.stderr)
        return EXIT["env"]
    root = os.path.abspath(a.root)
    os.makedirs(root, exist_ok=True)
    py = [a.python, "-I", "-B", a.builder]
    phases = [("init", py + ["init", "--root", root, "--seed", str(a.seed)]), ("step", py + ["step", "--root", root, "--events", str(a.events)])]
    return run_phases(phases, root, a.log, a.report, a.deadline_s, a.warn_s, a.min_free_gb * 1e9, a.min_free_inodes, a.sample_s, facts={k: facts[k] for k in ("version", "numpy")})


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("check-env", "run"):
        p = sub.add_parser(name)
        p.add_argument("--python", default=sys.executable)
        p.add_argument("--require-python", default="3.12")
        p.add_argument("--min-numpy", default="1.26")
        if name == "run":
            p.add_argument("--root", required=True)
            p.add_argument("--seed", type=int, required=True)
            p.add_argument("--events", type=int, required=True)
            p.add_argument("--report", required=True)
            p.add_argument("--log", required=True)
            p.add_argument("--builder", default=BUILDER)
            p.add_argument("--deadline-s", type=float, default=5400.0)
            p.add_argument("--warn-s", type=float, default=3600.0)
            p.add_argument("--min-free-gb", type=float, default=4.0)
            p.add_argument("--min-free-inodes", type=int, default=200000)
            p.add_argument("--sample-s", type=float, default=5.0)
    a = ap.parse_args(argv)
    return cmd_check_env(a) if a.cmd == "check-env" else cmd_run(a)


if __name__ == "__main__":
    sys.exit(main())

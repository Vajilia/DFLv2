#!/usr/bin/env python3
"""Runs the spatial-engine experiments in the owner's priority order, one stage at a time, each stage using both cores through the resumable runner.
Safe to start again at any time: finished chunks are skipped and every stage is idempotent. Prints only stage names and counts, never results.

  nohup python3 -I tools/spatial_queue.py /home/claude/private > /home/claude/private/queue.status 2>&1 &

Order (owner, 2026-12-10): 1 spatial home-field measurement; 2 balanced preparation spatial calibration (dose-response, then validation at the solved strengths);
3 remaining scouting Stage 2. Long-horizon league tests and benchmarks follow, after the calibration is judged satisfactory by the owner-facing review."""
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = sys.argv[1]
EXP = "/home/claude/exp"
PY = [sys.executable, "-I"]


def run(args, cwd=ROOT):
    r = subprocess.run(PY + args, cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        print("STAGE FAILED:", args[0], r.stderr[-300:], flush=True)
        sys.exit(1)
    return r.stdout


def batch(args, cwd=ROOT, name=""):
    out = run(args, cwd)
    try:
        res = json.loads(out.strip().splitlines()[-1])
    except Exception:
        res = {}
    print(name, res, flush=True)
    if res.get("pending") or res.get("parked"):
        print("stage incomplete; stopping so it can be resumed", flush=True)
        sys.exit(2)


def wait_idle(pattern):
    while subprocess.run(["pgrep", "-f", pattern], capture_output=True).returncode == 0:
        time.sleep(20)


def main():
    wait_idle("hfa_spatial_batch.py")
    batch(["tools/hfa_spatial_batch.py", f"{P}/hfa_spatial", "10", "100", "14400", "2"], name="1 spatial home field")
    combo = json.loads(run(["tools/measure_home_field.py", "--combine"] + sorted(os.path.join(f"{P}/hfa_spatial", f) for f in os.listdir(f"{P}/hfa_spatial") if f.startswith("c") and f.endswith(".json"))))
    hfa = combo["paired_home_minus_neutral"][0]
    open(f"{P}/hfa_spatial_value.txt", "w").write(str(hfa))                 # private; league-wide, not Sacramento-specific
    cal = f"{P}/prep_spatial_cal"
    os.makedirs(cal, exist_ok=True)
    common = ["--engine", "spatial", "--mechs", "bal", "--tiers", "realistic"]
    batch(["tools/prep_calibration.py", "batch", "--dir", cal, "--grid", "0.4,0.8,1.2", "--chunks", "8", "--pairs", "50", "--workers", "2", "--budget", "14400"] + common, name="2a balanced dose-response")
    run(["tools/prep_calibration.py", "analyze", cal, "--out", f"{P}/prep_spatial_cal_analysis.json", "--engine", "spatial"])
    run(["tools/prep_calibration.py", "solve", f"{P}/prep_spatial_cal_analysis.json", "--out", f"{P}/prep_spatial_solved.json", "--hfa", str(hfa)])
    val = f"{P}/prep_spatial_val"
    os.makedirs(val, exist_ok=True)
    batch(["tools/prep_calibration.py", "validate-batch", "--dir", val, "--solved", f"{P}/prep_spatial_solved.json", "--chunks", "16", "--pairs", "50", "--workers", "2", "--budget", "14400"] + common, name="2b balanced validation")
    run(["tools/prep_calibration.py", "validate-analyze", val, "--out", f"{P}/prep_spatial_val_analysis.json"])
    print("2 balanced spatial calibration: analysis written (private)", flush=True)
    batch(["tools/scouting_study.py", "batch", "--seeds", "930001-930048", "--years", "8", "--dir", f"{P}/sacramento/stage2", "--workers", "2", "--budget", "14400"], cwd=EXP, name="3 scouting stage 2")
    print("queue finished", flush=True)


if __name__ == "__main__":
    main()

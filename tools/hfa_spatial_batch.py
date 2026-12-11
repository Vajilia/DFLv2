#!/usr/bin/env python3
"""Spatial-engine home-field measurement in resumable chunks (uses tools/jobrunner.py). 10 chunks x 100 paired games; run repeatedly until done, then combine."""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import json
import jobrunner as JR
wd = sys.argv[1]
chunks, per = int(sys.argv[2]), int(sys.argv[3])
jobs = [JR.Job("c%02d" % i, [sys.executable, "-I", os.path.join(ROOT, "tools", "measure_home_field.py"), "--engine", "spatial", "--games", str(per), "--seed", "5", "--pair-seed", str(100 + i), "--out", "{out}"], "c%02d.json" % i) for i in range(chunks)]
ok = lambda j, p: len(json.load(open(p))["res"]) == per
print(json.dumps(JR.run_jobs(jobs, wd, ok, workers=int(sys.argv[5]) if len(sys.argv) > 5 else 1, budget=int(sys.argv[4]) if len(sys.argv) > 4 else 540)))

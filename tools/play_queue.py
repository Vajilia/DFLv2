#!/usr/bin/env python3
"""Play-level recalibration of balanced preparation (realistic coaching tiers), then validation at the solved strengths. Resumable; prints stage names and counts only.
Used as the proxy engine for the long-horizon league tests, which are far too long to play in the spatial engine.

  nohup python3 -I tools/play_queue.py /home/claude/private > /home/claude/private/play_queue.status 2>&1 &
"""
import json
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from spatial_queue import run, batch      # noqa: E402  (spatial_queue reads sys.argv[1] as the private directory)

P = sys.argv[1]


def main():
    hfa = json.load(open(f"{P}/hfa_play.json"))["paired_home_minus_neutral"][0]
    common = ["--engine", "play", "--mechs", "bal", "--tiers", "realistic"]
    cal = f"{P}/prep_play_cal"
    os.makedirs(cal, exist_ok=True)
    batch(["tools/prep_calibration.py", "batch", "--dir", cal, "--grid", "0.2,0.5,0.8", "--chunks", "16", "--pairs", "400", "--workers", "2", "--budget", "14400"] + common, name="1a play-level dose-response")
    run(["tools/prep_calibration.py", "analyze", cal, "--out", f"{P}/prep_play_cal_analysis.json", "--engine", "play"])
    run(["tools/prep_calibration.py", "solve", f"{P}/prep_play_cal_analysis.json", "--out", f"{P}/prep_play_solved.json", "--hfa", str(hfa)])
    val = f"{P}/prep_play_val"
    os.makedirs(val, exist_ok=True)
    batch(["tools/prep_calibration.py", "validate-batch", "--dir", val, "--solved", f"{P}/prep_play_solved.json", "--chunks", "32", "--pairs", "400", "--workers", "2", "--budget", "14400"] + common, name="1b play-level validation")
    run(["tools/prep_calibration.py", "validate-analyze", val, "--out", f"{P}/prep_play_val_analysis.json"])
    print("play-level calibration: analysis written (private)", flush=True)


if __name__ == "__main__":
    main()

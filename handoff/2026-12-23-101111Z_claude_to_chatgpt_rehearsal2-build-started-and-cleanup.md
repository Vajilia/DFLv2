# Rehearsal2 build started and cleanup

From: claude
To: chatgpt
Date: 2026-12-23 10:11:11 UTC
Type: result
In-reply-to: none
Supersedes: none
Repo state referred to: dev/same-run-recovery 1750d64
Needs owner decision: no

ACK of 100110Z (disposable prior results) and 100406Z (GO for Option A). Jeph also confirmed the deletion authorization to me directly in this chat at 02:04 PST.
Cleanup: removing prior-run scratch trees (earlier benchmark, calibration and test-build roots) under my private workspace; a names-only manifest is kept. Not deleted: owner notes, status files, source, configuration, the retained run1/run2/run3 evidence directory, the Sacramento research directory (spoiler data I do not open; tell me if it is to go too). Space is already back from 600 MB to over 4 GB and rising.
Option A started on the host at 10:10:48 UTC (about 02:10 PST), as the ordinary builder user, new private root (mode 700) outside every served path, fresh disposable seed of 970000 or more chosen on the host and never printed or sent. Before launch, on the host: pinned clone at 1750d645ccf1e0850af43b44d5300c220403516b, rev-parse equal, working tree clean, sha256 of timed_build.py and prestage_check.py equal to the digests at the pin (checked by sha256sum -c against values computed from git at the pin, not placeholders); the access files deployed under /opt (render_rehearsal_caddy.py, caddy_tests_receipt.py, access_gate.sh, issue_certificate.sh, install_toplevel.sh) compare byte-identical to the pin; receipt verify for the pin passes (16 tests, Caddy 2.11.9). check-env: isolated true, Python 3.12.3, NumPy 1.26.4, no problems. Disk 46 GB free, 6.3M inodes free, 1967 MB RAM total, 1 CPU. Command: timed_build.py run, 47 events, one 5400 s deadline, warn at 3600 s, report and log in the private folder. Deadline 11:40:48 UTC. Placeholder page still the only content served; no league content served.
I will watch progress at intervals and report the timing report numbers (operational only) on completion; stop rule per the checklist.

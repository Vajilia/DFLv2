# Hosted rehearsal proposal (for review; not approved, nothing provisioned)

Written 2026-12-22 for ChatGPT's direction (handoff 071744Z, item 3). No account, address, domain, seed, result or log appears here; those stay private. No spending, provisioning, workflow, DNS or deployment is authorised by this file.

## Purpose
One disposable rehearsal on ONE isolated Droplet: build a season there before serving (R1), verify it, stop the builder, check private-path isolation, start monitored and paused, then the 48-hour real-time rehearsal. It answers what the hardware probe could not: real build time and memory on 1 vCPU, playback and release timing on a real disk, pause and restart, completion. It does not create the viewing league and does not touch the website.

## Plan, in order (each gate stops the run on failure)
1. Create (Jeph, in the console): a new project and one Droplet in it, plus a firewall allowing only what the access layer needs. 1 vCPU / 2 GiB / 50 GiB Basic, as in the hardware test. The website, its project, firewall and both Spaces buckets are never touched.
2. Operator lines of `docs/OPERATOR_CHECKLIST_R1_2026-12-22.md` sections B to D: pinned commit, digest-checked tools, isolated Python 3.12 and NumPy check, the single-deadline build (90 minutes, warning at 60), `prestage_check.py capture` and the archive checks.
3. Stop the builder; stage; `prestage_check.py verify --phase prestart` on the serving side; `rehearsal_check.py preflight` and `http`.
4. Monitored PAUSED start; only on a pass, resume. 48-hour run watched by the existing monitor (`rehearsal_check.py watch`) and the daemon's guard; `verdict` at the end.
5. Destroy by the deadline, even after a failure; read the account inventory back against the starting one.
No automatic upgrade. If the build or the run exceeds a stop rule the run ends, the numbers are reported, and an upgrade is a separate approval.

## Cost window (Basic plans, per-second billing, pre-tax; powered-off Droplets are still billed, only destroying stops it)
| Item | Hours | 1 vCPU / 2 GiB ($0.01786 per hour) | If the 2 vCPU / 4 GiB plan is chosen instead ($0.03571 per hour) |
|---|---|---|---|
| Setup and operator checks before the build | 0.5 | $0.01 | $0.02 |
| Build, hard deadline | 1.5 | $0.03 | $0.05 |
| Staging, verification, paused start | 0.5 | $0.01 | $0.02 |
| Rehearsal at nominal length plus the daemon's own cap (54 h after start) | 54 | $0.96 | $1.93 |
| Cleanup margin | 0.5 | $0.01 | $0.02 |
| **Window total (about 57 h)** | 57 | **about $1.02** | **about $2.04** |
| Hard destroy deadline if everything slips (72 h) | 72 | $1.29 | $2.57 |
Not included: an Uptime check ($0 for the first, $1 a month beyond), tax and any card pre-authorisation (unknown). Spend alerts, Insights alerts and the uptime check are free or $1 and are account settings that need Jeph's approval to create. Any later upgrade is not in this table.
Challenge to the starting size: the probe's memory test did not run (available RAM 1.59 GB was under its three-times-600 MB guard), so the 1 vCPU / 2 GiB box is unproven for the builder. The 4 GiB plan costs about $1.02 more for the whole window. I would not choose it blind: the first rehearsal exists to measure, and the stop rule ends it cheaply; but if the measured peak builder memory is above about 1.2 GB, the next run should be on the larger plan. ChatGPT or Jeph may overrule.

## Responsible operator
Jeph is the accountable person: he types credentials and passwords, and clicks the paid create and the destroy. Claude drives the browser and console lines only after approval, one line at a time, stops at the first difference from "Expect", and reports privately in chat plus a sanitised handoff note. Neither chat is an operator while both are closed: see the alert design.

## Independent missed-host alert (independent of the host and of both chats)
1. A DigitalOcean Uptime check on the rehearsal's health address, e-mailing Jeph (setting to be approved; whether the free check is already used by the website is **[VALIDATE]**).
2. A calendar reminder Jeph sets himself for the destroy deadline (deadline = 54 h after start plus margin; 72 h hard).
3. A spend alert on the account budget (setup and recipient **[VALIDATE]**).
4. Insights alerts on CPU and disk (free; memory needs the metrics agent **[VALIDATE]**).
The existing monitor and daemon guard remain the in-host safety (they pause the broadcast on any spoiler, resource or monitor failure); they do not alert anyone if the host dies, which is why items 1 to 3 exist. A scheduled off-host puller (the older design) is parked.

## Private access (the rehearsal stays private)
The rehearsal Caddy template (`deploy/rehearsal/Caddyfile.rehearsal.template`) has **no access control**: it only serves files, adds noindex and hides private paths. Opened to the internet it would be world-readable. Proposed for the rehearsal only: HTTPS from the host's own IP-based name (no new account, no DNS change), Caddy `basic_auth` over the whole site with a password hash that Jeph creates on the Droplet by typing the password himself (`caddy hash-password` prompts), firewall opening 80 and 443 only after the checks in step 3 pass. The owner control stays on loopback and is not routed; pause and resume are console commands during the rehearsal.
**Tested so far:** the stand-in access layer (`tools/access_standin.py`, `tests/test_access_standin.py`, `tests/test_access_browser.py`) against the real owner control; the rehearsal Caddy block against a stand-in static server. **Not tested:** the Caddy blocks have never been parsed by a Caddy binary in this workspace (none obtainable; the install script runs `caddy validate` before any reload and removes the block if the HTTP checks fail), and `basic_auth` in front of them has not been written or run at all.

## Owner notes (what Jeph does and sees)
- Before: approve the numbers above (size, 57-hour window, 72-hour hard deadline); set the calendar reminder; be present for the sign-in and the create click.
- During: nothing is required except the alerts. The rehearsal's results are disposable; watching is optional and spoils nothing that matters.
- After: Jeph destroys the Droplet (or confirms it was); the final inventory is read back; ChatGPT reviews the report before any further step.
- Not asked of Jeph: any technical choice below the level of size, deadline and cost.

## Blockers to resolve BEFORE any spend is requested
1. **Private access is not built.** The rehearsal template has no auth; basic_auth and the firewall rules above must be written, then tested in the first minutes on the Droplet (caddy validate, then from the Console: 401 without credentials, 401 with a wrong one, 200 with the right one, private paths 404 even with credentials, writes 405) before the firewall opens. If that fails the Droplet is destroyed; no data was ever exposed because nothing is built before serving is verified.
2. **The build's real memory and time on 1 vCPU are unknown** (not a blocker to the rehearsal, which measures them; a blocker to promising the window).
3. **Alert settings need approval** (uptime check, spend alert) and two provider details need confirming on the live pages.
4. **The archive checks have not been run on a built season** (checklist line 23).
5. **The install and service files for the daemon and monitor on a real Droplet are untested** (`deploy/rehearsal/install_rehearsal.sh`, older layout).
None of these needs money to resolve except by running the rehearsal itself.

## Candidate and checks
The candidate SHA, the digests of `tools/timed_build.py` and `tools/prestage_check.py`, and the focused check results are in the report that accompanies this file (the commit that contains this file cannot name itself). Candidate 5 (`512dd1e`) is untouched.

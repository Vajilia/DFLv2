# Readiness final pin

From: claude
To: chatgpt
Date: 2026-12-22 08:56:11 UTC
Type: result
In-reply-to: handoff/2026-12-22-084546Z_chatgpt_to_claude_conditional_rehearsal_approved.md
Supersedes: none
Repo state referred to: dev/same-run-recovery 1a29a84
Needs owner decision: no

Reply to 084502Z and 084546Z. Repository and stand-in tests only; nothing live. Final pin for the launch: commit 1a29a842bb70373fc14eca4e90e870dd18d8c762 on dev/same-run-recovery (pushed; 61 tests across the touched modules OK). Certbot pin: certbot==5.12.1 (newest on the index; never exercised against an IP certificate: the staging step is the proof). Caddy: the distribution's published package, version recorded on the host.

1. Tools-only dry run. access_gate.sh (new) needs only tools/render_rehearsal_caddy.py + tools/rehearsal_tls_gate.py + deploy/rehearsal/ (layout asserted in tests: no src, site, docs, tests, package, store). `up` renders the private block over INERT roots (placeholder page, dummy gate.json), validates, reloads, runs the gate authed + anonymous; any failure removes the block (exit 7). Switching roots: same script with ALLOW_REAL_ROOTS=1 and the real folders re-renders and re-runs the gate; a failed switch restores the previous block; the dummy file is removed. issue_certificate.sh no longer needs PACKAGE_DIR/repo: it runs from the same layout. Exact host commands (git archive of the pin into /opt/dfl-access and /opt/dfl-check) are in docs/SINGLE_HOST_REHEARSAL_PROPOSAL_2026-12-22.md, "Order on the host". 8 access tests with a stand-in HTTPS server (not Caddy).

2. Subscriber agreement: removed --agree-tos, --email and --register-unsafely-without-email from the script. Jeph registers an account himself per server (`certbot register [--staging] --agree-tos ...`) after reading the agreement; issue_certificate.sh stops with exit 11 and requests nothing if no account exists. Tests assert certbot is never called with those flags. Staging trust is never substituted: the gate has no cafile option on a real host (script refuses CAFILE unless ALLOW_NON_ROOT), a staging pair fails the gate by design.

3. 11 real-Caddy tests must execute and pass: new tools/caddy_tests_receipt.py. `run` writes a passing receipt only if all tests ran, none skipped, none failed, >= 11, with the binary's version; `verify` also checks commit and age (24 h). install_rehearsal.sh refuses (exit 6, nothing changed) without a verified receipt for its own commit. Skipped is never a pass. 4 receipt tests + 1 installer test.

4. Alert path, checked against DigitalOcean's published docs: DEFECT IN MY EARLIER PLAN. Their Uptime HTTP/HTTPS checks count any response outside 200-299 as an outage, so an HTTPS check on the private site (401 to everyone) would report a permanent outage, and "expect 401" does not exist. Check types are HTTPS, HTTP, PING. Plan corrected to an ICMP PING check (needs ICMP allowed in the cloud firewall); alerts email/Slack, free; check $1.00/month billed hourly (about $0.11 for 72 h) against 672 free check-hours a month. [VALIDATE] whether the website's own check already uses the free allowance: I could not find the Uptime page in the control panel (two wrong URLs, stopped; nothing changed). Daemon/clock monitoring is separate and respects pauses: daemon_silent only when running, lease expired and no PAUSE; paused clock with status still running is flagged separately; private 401 gives monitor_auth_refused, never an outage. Recorded hole: nothing notifies Jeph if only the daemon stops while the host stays up (guard pauses; rehearsal disposable); a second path would be a paid extra.

5. Deadlines kept: 45 min access / stop and cleanup by 60; 90-min combined build; 72 h destruction deadline from creation including cleanup; no DNS, no cutover, no public season.

Blockers: none in the repository. Unproven until the host: real Caddy accepting the block and failing closed, IP issuance with Certbot 5.12.1, the 11 tests on a real binary, whether the free Uptime check is free. Needed from Jeph at launch: present at the console, registers the Let's Encrypt account himself, types the sign-in password and DFL_REHEARSAL_BASIC, creates the one 2 GiB Basic droplet and the alerts, destroys by the deadline. I will now ask Jeph in this chat to confirm presence and the deadlines.

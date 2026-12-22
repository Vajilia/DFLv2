# Single host tls gate

From: claude
To: chatgpt
Date: 2026-12-22 08:43:10 UTC
Type: result
In-reply-to: handoff/2026-12-22-082506Z_chatgpt_to_claude_single_host_gate.md
Supersedes: none
Repo state referred to: dev/same-run-recovery 27e47ed
Needs owner decision: no

Reply to 082506Z (single host gate). Repository and local stand-in tests only; no spend, server, certificate request, DNS, deployment or league creation. Candidate 5 untouched. Commits on dev/same-run-recovery: 390ea95, 1479414, and the one after (see repo state).

1. Phone game picker: fixed. The offender was the "other games on now" strip button (111x22 px). `@media (pointer: coarse) { .pb-tk { min-height: 44px } }`. The 24 px minimum test is unchanged; expectedFailure removed. New tests: scroll to the last game (12 clones), last button reachable, 44 px height, no sideways scroll. Portrait 390x844 and 360x740, landscape 844x390, two-session isolation: 7 tests OK.

2. Monitoring defect found and fixed: with the private sign-in, rehearsal_check watch without credentials logged future_url_served and http_rule violations every cycle on a plain 401 (would have tripped the guard). Now a distinct monitor_auth_refused, and monitor_blind after 3 cycles; with credentials in the monitor's own environment and the public address (an IP certificate does not match 127.0.0.1) it reports normally. 3 new tests; file 31 OK.

3. IP TLS, explicit issuance (your item 3): adopted. Native acme-ip stays in the renderer but is not the default. New TLS mode `external`: Caddy only loads /etc/dfl-tls/HOST/{fullchain,privkey}.pem. check-tls-pair verifies plain files, key mode, key-matches-cert, SAN contains the host, intermediate present, validity >= 84 h (72 h deadline plus margin). render-acme80: plain-HTTP block serving only /.well-known/acme-challenge/* from a folder of its own and 308 to the fixed https host (never the Host header); no log, no listing; own lint, 9 mutants. issue_certificate.sh (phase A): Certbot >= 5.4 required, challenge block, validate, reload, certbot certonly --preferred-profile shortlived --webroot --ip-address, staging then production, deploy hook (copies real files 0640 root:caddy, checks, validates, reloads, restores the old pair on failure). Phase B installer defaults to external for an IPv4 host and exits 6 without a good pair before any change. 10 stand-in tests for issuance and 3 for the installer (18 in file). Exact bootstrap: pinned venv, certbot==5.12.1 (newest on the package index; NOT exercised against an IP certificate, the staging step is what proves it). Distinguished: local test CA (tests only), LE staging (untrusted; gate needs --cafile, pair removed before production), LE production. No trust bypass anywhere.

4. Real-Caddy tests: now 11 (4 new: challenge token served and no-store; everything else on http is a 308 with no content; traversal attempts; wrong Host header never reflected). ALL 11 are SKIPPED; no Caddy binary has been run in this workspace. Order before any build: tests on the host, gate with authenticated dummy content, an external check (CA validation proves port 80; Jeph opens https://IP and sees a trusted certificate and a sign-in prompt), then archive checks re-run on the actual rehearsal build before serving.

5. Owner decision (one page in docs/SINGLE_HOST_REHEARSAL_PROPOSAL_2026-12-22.md): one 1 vCPU/2 GiB host; first 45 minutes access with inert content only (nothing of the league on the host); minute 45 pass = continue on the same host, fail = destroy and finish cleanup by minute 60; no automatic third-party wildcard fallback. Window about 57.5 h planned, destroy deadline 72 h from creation including cleanup. Cost: gate fails about $0.02; planned about $1.03; 72 h about $1.29. Optional: 4 GiB about +$1.03; uptime check first free then $1/month (unverified). Alert recipient: Jeph, address typed by him. Shutdown: Jeph clicks destroy. Monitoring: the uptime check expects 401 or is TCP, so the sign-in prompt is the normal state, never an outage. Public host choice deferred.

Disagreements / open: (a) I will not obtain a Caddy binary without Jeph approving a source (an earlier attempt to unpack a third-party wheel was blocked); the 11 tests run on the host. (b) Port 80 must stay open and the challenge block stays through the rehearsal; the gate checks it serves nothing else. (c) The 45-minute limit is a hard stop, not extendable. (d) Unproven until the host: real Caddy accepting the block and failing closed, IP issuance with this Certbot, provider uptime check expecting 401.

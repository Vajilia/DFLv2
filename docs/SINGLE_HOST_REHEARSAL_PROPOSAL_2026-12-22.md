# One conditional rehearsal on one isolated host: access gate first, same host after (2026-12-22)

Status: a proposal and a repository change. **Nothing was bought, created, requested or deployed.** No certificate was requested, no DNS changed, no server provisioned, no league created. Candidate 5 is untouched.

## 1. The decision in one page (for Jeph)

| | |
|---|---|
| What | One isolated 1 vCPU / 2 GiB host (the account's Basic plan), reached by its public IPv4 address, behind a sign-in. One host, one bill. **No separate gate-only rental.** |
| First 45 minutes | **Access only, inert content only.** Install Caddy and Certbot, get the HTTPS certificate, put one dummy file behind the sign-in, run the gate. No league data, no package, no viewer, no feed exists on the host. |
| Minute 45 | Gate passed: continue on the same host under the approved window. Gate not passed: stop, destroy, finish cleanup by minute 60. |
| If access fails | The rehearsal is **not** moved to a third-party wildcard name automatically. Any other hostname route (a name under the project domain, or a wildcard-IP service) is a new decision for Jeph. |
| Time budget | Planned window **about 57.5 hours** (45 min access + 0.5 h operator checks + build, hard deadline 90 min + staging + 48 h run with a 54 h daemon cap + cleanup). **Destroy deadline 72 hours from creation, cleanup included.** |
| Cost | Gate fails: about **$0.02** (1 hour). Planned: about **$1.03**. Everything slips to 72 h: about **$1.29**. (2 GiB, $0.01786 per hour, per second, before tax; a powered-off host is still billed; only destroying stops it.) |
| Optional costs | 4 GiB plan: about $1.03 more for the window (not recommended blind: the first run measures). Uptime check: first free, $1 a month beyond (provider terms not verifiable from the workspace). Nothing else. |
| Alert recipient | **Jeph**, at an address he types into the provider's alert form himself (spend alert, CPU/disk alerts, one uptime check). Claude does not know or store it. |
| Shutdown | **Jeph clicks destroy**, at the latest 72 h after creation. The daemon stops itself at its 54 h cap and the sign-in-protected site keeps nothing public after that, but the host and its bill continue until it is destroyed. Neither chat can destroy it. |
| What I need from Jeph | A yes or no to the above. No action and no spending until then. |

## 2. What was built in the repository (all tested without a certificate authority and without a real Caddy)

| Piece | Where | Proven here | **Not** proven here (first gate on the host) |
|---|---|---|---|
| Private site block: one sign-in file imported first, 404-only error page so the 401 challenge survives, no log, no proxy, no listing | `deploy/rehearsal/Caddyfile.rehearsal.template`, `tools/render_rehearsal_caddy.py` (render, lint with 18 mutants) | renders, lints, refuses unsafe inputs | that real Caddy validates it and a missing credentials file fails closed |
| TLS mode `external`: Caddy loads only a pair at `/etc/dfl-tls/HOST/{fullchain,privkey}.pem`; the pair is checked first (`check-tls-pair`: plain files, key not world-readable, key matches, names the host, valid at least 84 more hours, intermediate present) | renderer + installer | each defect named; a link, a short life, a wrong address are refused | that the pair Certbot issues passes on the host |
| Plain-HTTP block (`render-acme80`): serves only `/.well-known/acme-challenge/*` from a folder of its own, redirects everything else with 308 to the **fixed** HTTPS host (never the Host header), no log, no listing; own lint with 9 mutants | `deploy/rehearsal/Caddyfile.rehearsal-acme80.template` | rendering, lint | traversal and redirect behaviour on real Caddy (tests 08 to 11, skipped) |
| Phase A script: Certbot 5.4+ check, challenge block, reload, Certbot (staging or production), deploy hook, pair check | `deploy/rehearsal/issue_certificate.sh` | 10 stand-in tests: order, version refusals, rollbacks, no key material printed | that Let's Encrypt issues an IP certificate for this Certbot |
| Deploy hook: copies the pair as real files (0640, root:caddy), checks it, validates Caddy's configuration, reloads (never restarts), puts the old pair back on any failure | `deploy/rehearsal/certbot_deploy_hook.sh` | covered by the same tests | |
| Phase B installer defaults to `external` for an IPv4 host and refuses (exit 6) without a good pair, before any change | `deploy/rehearsal/install_rehearsal.sh` | 3 new tests (18 in the file) | |
| The gate: certificate with the system's trust (no bypass option), 401 and challenge header on 15 paths x 6 methods, plain HTTP only redirects, authenticated dummy file, wrong credentials refused, `--min-cert-hours` | `tools/rehearsal_tls_gate.py` | 9 tests against a labelled stand-in server | the same against real Caddy |
| Real-Caddy tests | `tests/test_caddy_integration.py` | **11 tests, all SKIPPED** (no Caddy binary here; none was obtained) | run them on the host before the build |
| Monitor with a private sign-in | `tools/rehearsal_check.py` | see section 5 | |

## 3. Certificates: exactly what is used, and what each kind proves

| Kind | Used for | Trusted by browsers and the gate? |
|---|---|---|
| **Local test CA** (openssl, throwaway, `localhost` only) | the automated tests only | only through an explicit file the test passes in; never for a real host |
| **Let's Encrypt staging** (`CERT_MODE=staging`) | proves the issuance path (port 80 reachable, Certbot, hook) on the real host | **No.** The gate must be given the staging root with `--cafile`; there is no skip option. A staging pair is **removed** before the real one is requested |
| **Let's Encrypt production** (`CERT_MODE=production`) | the real rehearsal | Yes, with the system's trust |

Facts used (from Let's Encrypt's published announcement, retrieved earlier today): IP-address certificates are valid for the short-lived profile (about 160 hours, long enough for the 72-hour deadline without renewal); Certbot 5.4 or newer supports a webroot challenge with `--ip-address`; IPv6 is not covered; certificates for addresses appear in public Certificate Transparency logs. Caddy's own IP issuance is **not** used, because it is unverified for any particular Caddy version; Caddy only loads the pair.

### Certbot bootstrap (exact; typed by the operator on the host, one line at a time, each with an expected result)

```
apt-get update && apt-get install -y python3-venv
python3 -m venv /opt/certbot
/opt/certbot/bin/pip install --upgrade pip
/opt/certbot/bin/pip install 'certbot==5.12.1'
/opt/certbot/bin/certbot --version            # expect: certbot 5.12.1  (anything below 5.4 stops the run)
ln -s /opt/certbot/bin/certbot /usr/local/bin/certbot
```

`5.12.1` is the newest release on the package index today. It has **not** been exercised against an IP certificate; that is what the staging step is for. If a later release is chosen, the exact version used is written into the rehearsal record. The script refuses anything below 5.4 and never installs software itself.

### Order on the host (nothing before step 1 exists on the host)

1. Firewall: SSH from the owner, ports 80 and 443 from anywhere (the CA cannot be allow-listed). Install Caddy (from the distribution's published repository, version recorded) and Certbot as above.
2. `HOST=<ip> CERT_MODE=staging sh issue_certificate.sh PKG` then, if it passes, delete the staging pair and run it again with `CERT_MODE=production`. (Phase A holds no viewer, feed, credentials or league data; its folder serves challenge files only.)
3. The owner makes the sign-in file with `caddy hash-password` (types the password; Claude never types or sees it).
4. `sh install_rehearsal.sh PKG` (phase B): refuses without a good pair; installs the private block; runs the gate with the dummy file.
5. Run the 11 real-Caddy tests on the host (`DFL_CADDY=$(which caddy) python3 -m unittest tests.test_caddy_integration`; they use their own test certificate on `localhost`, never the real pair).
6. External checks, from outside the host: the CA's successful validation proves port 80; the owner opens `https://<ip>` in his own browser: a **trusted** certificate with no warning, a sign-in prompt, and (after typing the password himself) the dummy file only.
7. **Minute 45 decision.** Pass: continue (operator checklist B to D). Fail: destroy.

Required before **any** build: steps 4, 5 and 6 pass. Archive checks (`verify_archive_records.py --deep`, `verify_archive_independent.py --deep`, `verify_playback_against_archive.py`) are **re-run on the actual rehearsal build before anything is served**, not inferred from the retained fixture.

## 4. What stays unproven until the host

* Real Caddy validating the private block, failing closed without the credentials file, keeping the 401 challenge, and not auto-redirecting the plain-HTTP block's host (the gate checks the redirect directly).
* Let's Encrypt issuing an IP certificate with the pinned Certbot, and the exact profile name accepted.
* The provider's uptime check being able to expect a 401 (otherwise it is a TCP check on 443; neither carries the viewers' credentials).

## 5. Monitoring and the private sign-in

Finding, fixed and tested (`tests/test_rehearsal_check.py`, `PrivateSiteMonitor`, 3 tests; whole file 31): without credentials, the monitor's probes of the private site would have logged "future URL served" and HTTP-rule violations every cycle on a plain 401, and tripped the guard. Now:

* With `DFL_REHEARSAL_BASIC` in the monitor's own root-only environment file and the site reached by its **public address** (an IP certificate does not match `127.0.0.1`), the checks run normally and report no violations.
* Without or with wrong credentials the monitor reports one distinct fault, `monitor_auth_refused`, and after three cycles `monitor_blind`: the monitor is blind, which is neither a leak nor an outage, and the daemon's health still comes from its heartbeat.
* The external uptime check expects 401 (or is TCP). A permanent sign-in prompt is therefore the **normal** state and cannot be reported as an outage.

## 6. Disagreements and open points

* ChatGPT's item 3 wanted explicit issuance unless native issuance is verified; agreed, adopted. Native `acme-ip` remains in the renderer but is not the default and will not be used unless verified on a real Caddy for a pinned version.
* The 45-minute window is tight if the provider's host is slow to accept port 80; the fixed rule is stop at minute 45, not extend.
* A caution on the two-phase design: the challenge block on port 80 stays in place through the rehearsal (it is what redirects HTTP to HTTPS); the gate checks that it serves nothing else.
* A real Caddy binary has not been run anywhere in this work. The question of whether a Caddy binary from a source Jeph approves may be unpacked and run in the workspace is still open; I will not obtain one without it.

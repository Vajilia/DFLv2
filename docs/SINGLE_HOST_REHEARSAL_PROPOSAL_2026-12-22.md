# One conditional rehearsal on one isolated host: access gate first, same host after (2026-12-22)

Status: **approved in scope by Jeph (relayed by ChatGPT, 08:45 UTC); launch still needs Jeph present at the console.** Repository and stand-in tests only so far.

Original status line: a proposal and a repository change. **Nothing was bought, created, requested or deployed.** No certificate was requested, no DNS changed, no server provisioned, no league created. Candidate 5 is untouched.

## 1. The decision in one page (for Jeph)

| | |
|---|---|
| What | One isolated 1 vCPU / 2 GiB host (the account's Basic plan), reached by its public IPv4 address, behind a sign-in. One host, one bill. **No separate gate-only rental.** |
| First 45 minutes | **Access only, inert content only.** Install Caddy and Certbot, get the HTTPS certificate, put one dummy file behind the sign-in, run the gate. No league data, no package, no viewer, no feed exists on the host. |
| Minute 45 | Gate passed: continue on the same host under the approved window. Gate not passed: stop, destroy, finish cleanup by minute 60. |
| If access fails | The rehearsal is **not** moved to a third-party wildcard name automatically. Any other hostname route (a name under the project domain, or a wildcard-IP service) is a new decision for Jeph. |
| Time budget | Planned window **about 57.5 hours** (45 min access + 0.5 h operator checks + build, hard deadline 90 min + staging + 48 h run with a 54 h daemon cap + cleanup). **Destroy deadline 72 hours from creation, cleanup included.** |
| Cost | Gate fails: about **$0.02** (1 hour). Planned: about **$1.03**. Everything slips to 72 h: about **$1.29**. (2 GiB, $0.01786 per hour, per second, before tax; a powered-off host is still billed; only destroying stops it.) |
| Optional costs | None are needed. 4 GiB plan: about $1.03 more (not recommended: the first run measures). One Uptime **PING** check: $1.00 a month billed hourly, so about $0.11 for 72 hours; the account gets 672 free check-hours a month, so $0 if the website's own check has not used them (**[VALIDATE]**: I could not find the Uptime page in the control panel from here; Jeph looks at it). Alerts cost nothing. |
| Alert recipient | **Jeph**, at an address he types into the provider's alert form himself (a spend alert, CPU and disk alerts, one Uptime ping check). Claude does not know or store it. |
| Shutdown | **Jeph clicks destroy**, at the latest 72 h after creation. The daemon stops itself at its 54 h cap and the sign-in-protected site keeps nothing public after that, but the host and its bill continue until it is destroyed. Neither chat can destroy it. |
| What I need from Jeph | A yes or no to the above. No action and no spending until then. |

## 2. What was built in the repository (all tested without a certificate authority and without a real Caddy)

| Piece | Where | Proven here | **Not** proven here (first gate on the host) |
|---|---|---|---|
| Private site block: one sign-in file imported first, 404-only error page so the 401 challenge survives, no log, no proxy, no listing | `deploy/rehearsal/Caddyfile.rehearsal.template`, `tools/render_rehearsal_caddy.py` (render, lint with 18 mutants) | renders, lints, refuses unsafe inputs | that real Caddy validates it and a missing credentials file fails closed |
| TLS mode `external`: Caddy loads only a pair at `/etc/dfl-tls/HOST/{fullchain,privkey}.pem`; the pair is checked first (`check-tls-pair`: plain files, key not world-readable, key matches, names the host, valid at least 84 more hours, intermediate present) | renderer + installer | each defect named; a link, a short life, a wrong address are refused | that the pair Certbot issues passes on the host |
| Plain-HTTP block (`render-acme80`): serves only `/.well-known/acme-challenge/*` from a folder of its own, redirects everything else with 308 to the **fixed** HTTPS host (never the Host header), no log, no listing; own lint with 9 mutants | `deploy/rehearsal/Caddyfile.rehearsal-acme80.template` | rendering, lint | traversal, redirect and unknown-host behaviour on real Caddy (tests 08 to 14 plus the controls, skipped) |
| Phase A script: Certbot 5.4+ check, challenge block, reload, Certbot (staging or production), deploy hook, pair check | `deploy/rehearsal/issue_certificate.sh` | 10 stand-in tests: order, version refusals, rollbacks, no key material printed | that Let's Encrypt issues an IP certificate for this Certbot |
| Deploy hook: copies the pair as real files (0640, root:caddy), checks it, validates Caddy's configuration, reloads (never restarts), puts the old pair back on any failure | `deploy/rehearsal/certbot_deploy_hook.sh` | covered by the same tests | |
| Phase B installer defaults to `external` for an IPv4 host and refuses (exit 6) without a good pair, before any change | `deploy/rehearsal/install_rehearsal.sh` | 3 new tests (18 in the file) | |
| The gate: certificate with the system's trust (no bypass option), 401 and challenge header on 15 paths x 6 methods, plain HTTP only redirects, authenticated dummy file, wrong credentials refused, `--min-cert-hours` | `tools/rehearsal_tls_gate.py` | 9 tests against a labelled stand-in server | the same against real Caddy |
| Access phase from a tools-only layout (`access_gate.sh up`/`down`, switching roots re-runs the gate) | `deploy/rehearsal/access_gate.sh` | 8 tests: clean layout (two tools, no src/site/store/package), inert roots, open server and untrusted certificate fail, wrong credentials fail, refusals change nothing, root switch rolls back | on real Caddy |
| Receipt that the real tests ran | `tools/caddy_tests_receipt.py`, enforced by `install_rehearsal.sh` | 4 + 1 installer test: skipped, failed, too few, other commit, old receipt all refused | the run itself |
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

### Order on the host (nothing before step 1 exists on the host; every step is Jeph's hands or a line he pastes)

Pin: the commit named in the final report. The host never receives the league, a store, a package or the viewer build until after the minute-45 decision.

1. Firewall (DigitalOcean Cloud Firewall): SSH from the owner, **ICMP and ports 80 and 443 from anywhere** (the CA cannot be allow-listed). Install Caddy and Certbot as above; record both versions. **Caddy must be 2.8 or newer** (the sign-in block uses `basic_auth`, which Ubuntu 24.04's packaged Caddy 2.6.2 rejects; found on the real host 2026-12-22, where all 11 real-Caddy tests failed on 2.6.2). Use the Caddy project's own signed apt repository (Jeph approved that source for this rehearsal; it is a source other than the Ubuntu archive, so it is named here on purpose). Ubuntu's default `/etc/caddy/Caddyfile` has no `conf.d` import and serves a default page on port 80, which would clash with our blocks: run `deploy/rehearsal/install_toplevel.sh`: it replaces it (only if it holds nothing but the packaged default page or an import line, never a file with a site of its own) with the rehearsal top-level file, which is one global block holding the single switch `auto_https disable_redirects` plus `import /etc/caddy/conf.d/*.caddy`; it keeps the original, creates `/etc/caddy/conf.d`, validates, reloads and puts the original back on any failure. The switch is there because real Caddy 2.11.9 otherwise answered an unknown Host with a redirect to that Host header (test_11, found on the real host 2026-12-22); the plain-HTTP file now also carries a catch-all `http://` block that answers a bare 421 with no Location. The switch is global, so it belongs to this isolated host only and is never applied to the existing website. `issue_certificate.sh`, `access_gate.sh` and `install_rehearsal.sh` stop with exit 6 if the top-level file is not exactly that. The real-Caddy suite is now 16 tests (14 need Caddy, 2 are negative controls; the receipt floor is 16) and none of the option-A checks has run on a real Caddy yet.
2. Tools-only layout (the repository is public; nothing else is fetched):
   ```
   apt-get install -y git
   git clone --no-checkout https://github.com/Vajilia/DFLv2.git /opt/dfl-src
   mkdir -p /opt/dfl-access /opt/dfl-check
   git -C /opt/dfl-src archive <PIN> tools/render_rehearsal_caddy.py tools/rehearsal_tls_gate.py tools/caddy_tests_receipt.py deploy/rehearsal | tar -x -C /opt/dfl-access
   git -C /opt/dfl-src archive <PIN> tools tests site deploy src | tar -x -C /opt/dfl-check      # for the 11 real-Caddy tests only: `src/` is code only (the tests import dflsite through rehearsal_check); no store, no league, no data
   ```
3. **Jeph accepts the Let's Encrypt subscriber agreement himself** (https://letsencrypt.org/repository/), once per server, by hand: `certbot register --staging --agree-tos [--email ADDRESS | --register-unsafely-without-email]`, then the same without `--staging`. No script in this repository passes `--agree-tos`, registers an account or chooses an e-mail address; `issue_certificate.sh` stops with exit 11 if the account is missing.
4. `HOST=<ip> CERT_MODE=staging sh /opt/dfl-access/deploy/rehearsal/issue_certificate.sh`, then delete the staging pair (`certbot delete --cert-name <ip>-staging; rm -rf /etc/dfl-tls/<ip>`) and run again with `CERT_MODE=production`. A staging pair is never served and never trusted: the gate has no option for it.
5. Jeph makes the sign-in file with `caddy hash-password` (password typed by him) and the 11 real-Caddy tests run: `python3 -I /opt/dfl-check/tools/caddy_tests_receipt.py run --caddy $(command -v caddy) --out /etc/dflv2/caddy_tests_receipt.json`. The receipt is written as passing **only** if all 11 ran, none skipped, none failed; `install_rehearsal.sh` refuses without a passing receipt for its commit (`verify`).
6. Access phase: `read -rs DFL_REHEARSAL_BASIC; export DFL_REHEARSAL_BASIC` (user:password, typed by Jeph), then `sh /opt/dfl-access/deploy/rehearsal/access_gate.sh up` with `HOST=<ip>`. It serves inert roots only (one placeholder page and the dummy `gate.json`), then runs the gate: trusted certificate matching the address, anonymous callers refused on 15 paths x 6 methods, HTTP only redirects, authenticated dummy file, wrong credentials refused. Failure removes the block again (exit 7).
7. External checks: the CA's successful validation proves port 80; Jeph opens `https://<ip>` in his own browser: no certificate warning, a sign-in prompt, the dummy file only after he types the password.
8. **Minute 45 decision.** All of steps 4 to 7 passed: continue. Otherwise destroy and finish cleanup by minute 60.
9. Switching roots (after the receipt, still before any build): `ALLOW_REAL_ROOTS=1 FEED_ROOT=... SITE_ROOT=... sh access_gate.sh up` renders the block for the real folders and runs the gate again, anonymous and authenticated; the dummy file is removed afterwards. `install_rehearsal.sh` repeats the same proof as its last step with the real server.

Required before **any** build: steps 4, 5 and 6 pass. Archive checks (`verify_archive_records.py --deep`, `verify_archive_independent.py --deep`, `verify_playback_against_archive.py`) are **re-run on the actual rehearsal build before anything is served**, not inferred from the retained fixture.

## 4. What stays unproven until the host

* Real Caddy validating the private block, failing closed without the credentials file, keeping the 401 challenge, and not auto-redirecting the plain-HTTP block's host (the gate checks the redirect directly).
* Let's Encrypt issuing an IP certificate with the pinned Certbot, and the exact profile name accepted.
* Whether the free Uptime check is already used (Jeph reads the Uptime page); the ping check itself is documented.

## 5. Alerts and monitoring, checked against the provider's published semantics

* **Correction to my earlier plan.** DigitalOcean's Uptime documentation says an HTTP or HTTPS check counts any response outside 200 to 299 as an outage. A private site answers 401 to everyone without the password, so an HTTPS check would report a **permanent outage**, and an HTTPS check is also the only kind with certificate-expiry alerts. Therefore the external check is an **ICMP PING check** (the types are HTTPS, HTTP and PING; ping needs ICMP allowed in the firewall, step 1). A ping proves the host is reachable, not that Caddy answers; Caddy and the daemon are covered by the monitor below. The viewers' password never goes to the provider.
* Alerts: one Uptime alert (downtime) by e-mail to Jeph; a spend alert; CPU and disk Insights alerts. Uptime alerts cost nothing and go to e-mail or Slack only. Created by Jeph, nothing else on the account touched.
* **Daemon and clock, separate from availability** (`rehearsal_check.py watch`, already built and tested): `daemon_silent` fires only when the clock says *running* and its lease has expired and no PAUSE file exists; a paused broadcast never trips it. `clock_mismatch` compares the public and store clocks; `status_stale_running` catches a paused clock with a status that still says running. These pause the broadcast through the guard; they do **not** e-mail anyone if the host dies, which is the ping check's job.
* **Private sign-in and the monitor** (fixed and tested earlier: `PrivateSiteMonitor`, 3 tests): with `DFL_REHEARSAL_BASIC` in the monitor's own root-only environment and the public address, no violations; without or with wrong credentials one distinct `monitor_auth_refused` (then `monitor_blind`), never a false outage or exposure finding.
* Hole I am recording rather than hiding: nothing notifies Jeph if the **daemon** stops while the host stays up. The guard pauses the broadcast and the rehearsal is disposable; Jeph's look at the monitor log at the end (and the verdict command) is the check. A second alert path would be a paid extra.

## 6. Disagreements and open points

* ChatGPT's item 3 wanted explicit issuance unless native issuance is verified; agreed, adopted. Native `acme-ip` remains in the renderer but is not the default and will not be used unless verified on a real Caddy for a pinned version.
* The 45-minute window is tight if the provider's host is slow to accept port 80; the fixed rule is stop at minute 45, not extend.
* A caution on the two-phase design: the challenge block on port 80 stays in place through the rehearsal (it is what redirects HTTP to HTTPS); the gate checks that it serves nothing else.
* A real Caddy binary has not been run anywhere in this work. The question of whether a Caddy binary from a source Jeph approves may be unpacked and run in the workspace is still open; I will not obtain one without it.

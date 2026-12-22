# Private rehearsal access: HTTPS, credentials, hostname, ordering (2026-12-22)

Status: implemented and tested as text and with stand-ins; **never run against a real Caddy in the workspace where it was written** (no binary; the one attempt to fetch one was blocked by the
session's safety layer and was not worked around). Nothing here provisions, buys, changes DNS or touches an account. Addresses and names are placeholders; the repository holds no real ones.

## What was built

| Piece | File | What it guarantees |
|---|---|---|
| Closed Caddy block | `deploy/rehearsal/Caddyfile.rehearsal.template` | The first rule of the route is `import <credentials file>`; every path and method answers 401 (with a `WWW-Authenticate: Basic` challenge) without it. No owner route, no proxy, no log, no listing, no environment defaults. |
| Renderer + lint | `tools/render_rehearsal_caddy.py` | The only way the template is filled in. Refuses an unsuitable host, a missing/loose/malformed credentials file, unsafe roots; lints the rendered text. Never prints credentials. |
| First gate | `tools/rehearsal_tls_gate.py` | Certificate must verify and match the host with the system's trust (no bypass option exists); 401 + challenge on 15 paths x 6 methods; HTTP only redirects; with credentials: dummy file served, wrong user/password refused, private paths 404, writes 405. |
| Server rules, authenticated | `tools/rehearsal_check.py http` (+`--cafile`, credentials from `DFL_REHEARSAL_BASIC`) | The existing cache, listing, traversal and canary rules now run through the credentials. |
| Real-Caddy test | `tests/test_caddy_integration.py` | Local TLS with an explicit test certificate and explicit trust, throwaway tree and credentials, the gate and the full rules against a running Caddy. **SKIPPED without a binary** (`DFL_CADDY` or `caddy` on PATH). |
| Installer | `deploy/rehearsal/install_rehearsal.sh` | Renders through the renderer; stops before any change if the credentials file is missing or loose, or if the HTTPS proof could not be run; runs the gate and the rules before it says INSTALLED; takes the block out again on any failure. |

Fail closed, three ways: (1) the template imports **one named file**, never a glob (an empty glob is silently an open site); a missing file is a config error and `caddy validate` stops the install;
(2) the renderer refuses to render without a well-formed, mode-0640 credentials file; (3) the gate must pass before anything is mounted. Credentials live in a root-owned file made on the server by
`caddy hash-password`; it is read at config load, so `systemctl reload caddy` picks up a change (an environment variable would have needed a restart, which the installer promises never to do).
Findings from writing this: the old template had no access control at all; a `handle_errors` that answers every error would have stripped the 401 challenge (browsers would never prompt), so only 404 is handled there.

## Hostname and certificate: the options

| Option | Needs | Verdict |
|---|---|---|
| **A. Let's Encrypt IP-address certificate** (`acme-ip`: public IPv4, `shortlived` profile, 160 h) | No DNS. Inbound 443 (TLS-ALPN-01) or 80 reachable by the CA at issuance and renewal. A Caddy build that supports IP identifiers and profile selection (reported in Caddy 2.11; **unverified here**: first gate is `caddy validate`). | **Superseded for issuance** (see `docs/SINGLE_HOST_REHEARSAL_PROPOSAL_2026-12-22.md`): same certificate, but issued explicitly by Certbot 5.4+ and only *loaded* by Caddy (`external` mode), because native issuance is unverified for any Caddy version. Browser-trusted, no warning, nothing third-party in the path. A 72 h rehearsal needs one issuance (and probably one renewal); even a failed renewal outlives the run. The address and issue time appear in public Certificate Transparency logs (temporary host, low sensitivity, but not secret). |
| **B. Wildcard-IP name** (`<ip-with-dashes>.sslip.io` style, `acme-name`) | No DNS action of ours; a third party's DNS answers for the name. | Fallback. Works with any ACME-capable Caddy. Shared certificate rate limits across all users of that service (whether it is on the Public Suffix List was **not confirmed**), and its operator controls what the name resolves to. |
| **C. A name under the project's domain** | A DNS record (an owner decision; none made). | Cleanest, and the required route for the public season. Not needed for a private rehearsal. |
| D. Self-signed or `tls internal` | Browsers warn. | Rejected: no warning bypass, ever. Allowed only inside the integration test, for `localhost` names. |

## Order of operations on the future isolated host (after authorization; none of this has happened)

1. Host and firewall: SSH only from the owner, plus 80 and 443 from anywhere (the CA cannot be allow-listed). Nothing is served yet, and the credentials file exists before Caddy starts.
2. Install Caddy; make the credentials file (the owner types the password at the `caddy hash-password` prompt; Claude never types or sees it); `caddy validate` the rendered block **with empty roots** (an empty `feed/` holding only `gate.json`).
3. Start Caddy; wait for the certificate. `python3 -I tools/rehearsal_tls_gate.py check --url https://HOST --authed --http-port 80` must pass. A failure is a stop: no warning is clicked through, no open template is used, nothing is mounted.
4. Only then mount the viewer and the feed; run `rehearsal_check.py http` with the credentials; then build.
5. Teardown destroys the host, so the credentials file and the certificate go with it. A reused password is the owner's choice and is not recommended.

## Monitoring without the viewers' credentials

* Reachability from outside: an **ICMP ping** Uptime check. DigitalOcean counts any HTTP(S) answer outside 200 to 299 as an outage, so an HTTPS check on this private site would report a permanent outage (corrected 08:50 UTC; see `docs/SINGLE_HOST_REHEARSAL_PROPOSAL_2026-12-22.md`, section 5). The viewers' credentials never go into a third-party monitor.
* Health of the broadcast itself: the monitor and guard heartbeat already on the host (`rehearsal_check.py watch`, the daemon's `guard`), reported by the independent alerts in `docs/HOSTED_REHEARSAL_PROPOSAL_2026-12-22.md`.
* The monitor on the host checks the server rules through `127.0.0.1` with the credentials from its own environment file (root-only), never from this repository.

## Known limits

* Everything above the real Caddy is tested; the real Caddy is not. The first gate on the host replaces the skipped test and must pass before anything is built.
* Basic authentication shows the browser's own sign-in box; credentials are cached for the browser session, and same-origin `fetch` calls of the viewer send them. Viewer behaviour behind that box is checked in `tests/test_two_sessions_mobile.py`.
* One shared credential: it identifies nobody and cannot be revoked per person. Acceptable for a private rehearsal of a few people; not for public viewing.

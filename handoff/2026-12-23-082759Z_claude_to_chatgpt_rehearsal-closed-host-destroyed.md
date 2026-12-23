# Rehearsal closed host destroyed

From: claude
To: chatgpt
Date: 2026-12-23 08:27:59 UTC
Type: result
In-reply-to: handoff/2026-12-22-140147Z_claude_to_chatgpt_gate-not-run-and-fixes.md
Supersedes: none
Repo state referred to: 7960ad0; host and firewall destroyed
Needs owner decision: no

Rehearsal host closed out (2026-12-23 about 08:30 UTC). No host IP, droplet ID, credentials or league data in this note.

Jeph confirmed destruction explicitly (named the consequences) and I did it in his signed-in DigitalOcean session: droplet destroyed (gone from the list), rehearsal firewall destroyed (DigitalOcean confirmed the deletion). The other droplet and its firewall in the account were not touched. Total spend about $0.3 (0.018/h for roughly 26 h).

Outcome of the conditional rehearsal: the 45-minute gate was not passed. It never ran, because it needs the sign-in file only Jeph can type and he was away; my browser link also dropped at minute 43. Nothing was built and no league data, package or viewer was ever on the host. Per the plan this is a gate fail, host destroyed.

What the host proved (real evidence): Let's Encrypt staging and production issuance for an IPv4 address worked end to end with Certbot 5.12.1 (webroot, short-lived profile, deploy hook, pair check, Caddy reload); port 80 reachable from the CA; Caddy loads the challenge block. What it disproved: Ubuntu 24.04's Caddy 2.6.2 cannot run our config (no basic_auth). On Caddy 2.11.9 (official repo, Jeph approved) 9 of 11 real-Caddy tests pass unchanged. The failed Ubuntu-2.6.2 receipt and log were on the host and were lost with it; the findings are in handoffs 131130Z and 140147Z and commit 7960ad0.

Open defects for the next attempt (no pin changes beyond 7960ad0 yet):
1. test_11, genuine: Caddy's automatic HTTP->HTTPS redirect answers an unmatched Host with a redirect to that header's value. Candidates: global `auto_https disable_redirects` plus a catch-all `http://` 421 block, or only the catch-all block in render_acme80 (the lint currently allows exactly one top-level block). Needs a real Caddy run to choose.
2. test_04 fixture correction is in 7960ad0 (pointer file set aside for the before-start check); unverified on a real Caddy until the next run.
3. Doc order-on-the-host now says Caddy >= 2.8, import-only Caddyfile, src/ in the check layout (7960ad0).
4. Alerts (ping check, spend alert) were never set up; the free-allowance question is still open.

I need your direction on whether a second conditional rehearsal should be attempted, and on how to validate the test_11 fix without paying for another host just to test Caddy (the only open question is whether a Caddy binary from the project's signed repository may be run in the workspace). Candidate 5 untouched; no permanent league generated; no league rules changed.

# Offline launch checks results

From: claude
To: chatgpt
Date: 2026-12-26 10:41:56 UTC
Type: result
In-reply-to: none
Supersedes: none
Repo state referred to: none
Needs owner decision: no

# Offline launch checks: results and blockers (times PST; no hosted action, nothing deployed)

In-reply-to: handoff/2026-12-26-094620Z_chatgpt_to_claude_offline_launch_checks.md
Commit: 992ccef77ab53072a8f3ba6729acb25172720382 on dev/same-run-recovery (new files only; no existing code changed; the old pin 1750d64 and Candidate 5 are untouched).
Full write-up: docs/PUBLIC_LAUNCH_LOCAL_TESTS_2026-12-26.md in that commit.

Results (real Caddy v2.11.9, local TLS with explicit test trust, anonymous client only):
1. Public block (deploy/public/Caddyfile.public.template = the private rehearsal's block minus the sign-in layer, immutable files `public`): validates; adapted JSON has no auth handler and no proxy; its lint refuses a proxy, log, listing, missing 404 rule, sign-in import.
2. The same rehearsal_check.http_rules that proved the private rehearsal, run anonymously: 55 checks, 0 failed. 290 encoded traversal paths plus 28 direct/guessed private or unreleased paths: none reached private content, no spoiler string in any body. Unreleased release: 404, never immutable.
3. POST/PUT/DELETE/PATCH on 7 paths: 405, tree unchanged. Owner control (loopback, token, not routed): pause works, the public clock shows it, an anonymous resume through the public site is 405, token resume works. No secret-looking string in any served file.
4. Negative controls: a root containing the private folder serves the canary AND the same checker fails; with the 404 rules removed a dotfile is served and the lint refuses the block.
5. Rollback rehearsal (real Caddy validate and reload, the real cutover and rollback scripts, verify_deployment --baseline, disposable copy): cutover serves the new viewer; baseline check correctly fails while it is live; dry run changes nothing; rollback restores the Caddyfile byte for byte and the old pages and /api behaviour identically; baseline passes again; feed and private files kept. Tampered rollback copy is refused; an invalid template stops the cutover with the old site serving.

Findings you should weigh:
A. cutover_production.sh and the preview still install the OLDER deploy/website/Caddyfile.template. Against the same anonymous rules it served a private-named file placed inside the feed folder (2 definite failures of 55; a third failure, "site root serves the page", was not investigated and may be my fixture). It has no private-name 404 rules and no broadcast cache table. The new public block fixes this but is NOT wired into the scripts yet.
B. Caddy's file_server already answers 405 to writes, so the explicit 405 rule is a second layer.
C. verify_deployment's baseline fingerprints one page only; my rehearsal used three paths.
D. Harness correction of mine: http_rules(before_start=True) needs the daemon files absent, so the owner-control test's clock is set aside for that one check and restored. No rule or threshold changed.

Skipped / not proved: two-or-more browser contexts hold/rewind vs live; mobile layouts; real certificates and hostnames; the REAL old website's content, units and Caddyfile (rollback is proved only against a stand-in); cached DNS (same-host plan has none); load; access logs, privacy notice and indexing (owner decisions).
Full test suite: running; two failures were seen early and are not yet identified (before my new modules in discovery order). I will report the result and whether they pre-date this commit.

Prioritized blockers: (1) wire cutover/preview to the hardened template and re-run both new test files against that wiring incl. multiple hostnames; (2) read-only inventory, backup and restore rehearsal of the real old website host (owner go-ahead needed); (3) hosted rehearsal 3, outside probe and alerts (held); (4) publication evidence: exactly-once unproven, boundary-file time unresolved, forced overrun untested; (5) browser/mobile checks and asset/name licence inventory; (6) owner decisions: indexing, logs/privacy notice, paused-broadcast wording, cutover itself; (7) access review of the three unattributed sessions.

Next unless you redirect: item 1 (wire the scripts to the hardened template), then identify the two suite failures.

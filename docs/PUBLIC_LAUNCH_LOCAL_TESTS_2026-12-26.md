# Public viewing and rollback: local tests with a real Caddy (2026-12-26)

Written for ChatGPT's handoff 094620Z (offline checks). Nothing here is deployed, hosted, spent or changed on any live system. No league data, address, hostname, credential, seed or account detail is written here.

## What was added
* `deploy/public/Caddyfile.public.template`: the PROPOSED public-viewing block. It is the private rehearsal's block with the sign-in layer removed and `public` (not `private`) on immutable files. Everything else is deliberately identical, so the rules the private rehearsal proved carry over.
* `tools/render_public_caddy.py`: renders and lints it (roots must not be or sit inside a private folder, no log/proxy/listing/owner route/sign-in import, the 404 and 405 rules in front of both file servers).
* `tests/test_public_caddy.py` (10 tests) and `tests/test_rollback_real_caddy.py` (2 tests). Both SKIP without a Caddy binary; a skip is not a pass.

## Results (Caddy v2.11.9, local TLS with an explicit test certificate, anonymous client only)
| Check | Result |
|---|---|
| Binary validates the block; the adapted JSON has no authentication handler and no proxy | pass |
| Lint refuses a proxy, an access log, a listing, a missing 404 rule, a sign-in import | pass |
| Viewer, assets and released files served; cache table (pointers no-store, released files public+immutable, unreleased 404 and never immutable) | pass |
| The same `rehearsal_check.http_rules` that proved the private rehearsal, run anonymously | 55 checks, 0 failed |
| 290 encoded traversal paths plus 28 direct and guessed private/unreleased paths (private store, canary, plan, builds, owner paths, dotfiles, unreleased release) | none reached private content; no spoiler string in any body |
| Every write method (POST, PUT, DELETE, PATCH) on 7 paths | 405; the tree is unchanged afterwards |
| Owner pause and resume (loopback only, token required, not routed): pause, the public clock shows it, an anonymous resume attempt through the public site is 405, resume with the token works | pass |
| No secret-looking string in any served viewer or feed file | pass |
| Negative control (a): a root that contains the private folder with no rules | the canary IS served and the same rule checker FAILS |
| Negative control (b): the 404 rules removed | a dotfile IS served and the lint refuses the block |
| Rollback rehearsal on a disposable copy: real Caddy, the real `cutover_production.sh` and `rollback_cutover.sh`, `verify_deployment.py --baseline` | see below |

Rollback rehearsal (scratch tree, old site = static pages plus a credentialed `/api` path to a stand-in backend):
1. Baseline of the old site saved. Cutover ran with real `caddy validate` and a real reload. The new viewer and feed answered, private files and `/api` did not, writes were 405, the old units were stopped only after the new site answered.
2. `verify_deployment.py --baseline` correctly FAILED while the new site was live (it notices a change).
3. Rollback dry run changed nothing. The real rollback restored the Caddyfile byte for byte, removed the production drop-in, left the preview drop-in alone, started the old units again; the old pages fingerprint (status and content hash of `/`, `/about.html`, a 404) and `/api` behaviour were identical to before, and the baseline check passed. The feed and private files were not removed.
4. Negative controls: a one-byte change in the saved copy made the rollback refuse and change nothing; an invalid template made the cutover stop with the old Caddyfile byte for byte and the old site still serving.

## Findings
1. **The cutover script would install the OLDER template.** `cutover_production.sh` fills `deploy/website/Caddyfile.template` (also used by the preview). Run against the same anonymous rules (roots pointed at a scratch tree), it served a private-named file (`plan.json`) that sat inside the feed folder, and `..`-style `honors/../../plan.json` too: 2 definite failures out of 55, plus a third (`site root serves the page`) whose cause was NOT investigated and may be my fixture. It also has no private-name 404 rules and no broadcast cache table (`broadcast/clock.json` is `no-cache`, the contract says `no-store`). Its only protection is that the roots hold nothing private, which is one layer, not two. It is also unrelated to the layout the daemon writes. The public template above fixes this, but `cutover_production.sh` and `install_staging.sh` have NOT been changed to use it: that is a code change and a blocker (below).
2. Caddy's own `file_server` already answers 405 to write methods; the explicit `respond @writes 405` is a second layer, not the only one.
3. `verify_deployment.py --baseline` fingerprints ONE page (status, size, hash of the address it is given). It proves the home page is unchanged, not the whole old site. The rehearsal added a three-path fingerprint; a real baseline should list more paths.
4. The test harness needed one correction of mine: `http_rules(before_start=True)` expects the daemon's files absent, so the owner-control test's clock is set aside for that single check and restored (same device as `test_caddy_integration` test_04). No rule or threshold changed.

## Skipped or not proved (stated, not hidden)
* Two or more browser contexts (one holds/rewinds, one follows live, a late joiner sees the same play): needs a browser; `tests/test_site_broadcast.py` covers the logic only.
* Mobile layouts at 390x844 and 360x740, touch targets, 3D opt-in fallback.
* The real certificates and hostnames, the real old website's content, units and Caddyfile, other services on that host, and cached DNS (the same-host plan has no DNS change; an off-host option would need it measured).
* Load, rate limits and a traffic spike on 1 vCPU. Access logging, the privacy notice and indexing are owner decisions.
* The stand-ins are `systemctl` (a recorder plus a real Caddy reload) and the old application.

## Remaining launch blockers, in priority order
1. ~~Make the cutover and preview use the hardened public template~~ Done offline in the update below (revision recorded in the handoff note); the REAL host still has not been touched.
2. **Read-only inventory, backup and a restore rehearsal of the REAL old website host** (units, Caddyfile, certificate store, other services, web root). Needs the owner's go-ahead; until then the rollback is proved only against a stand-in.
3. **Hosted validation (rehearsal 3) and the outside probe and alerting**: held; nothing has watched the previous rehearsal from outside, and no alert exists.
4. **Publication evidence**: exactly-once release publication is unproven (no attempt log), the boundary-file release time is unresolved, and the forced-overrun case was never run.
5. **Browser and mobile checks** listed above, plus a licence and name inventory of `site/assets` and of club/player names (docs/PUBLIC_VIEWING_AND_CUTOVER_PLAN_2026-12-22.md section 6).
6. **Owner decisions**: indexing, access logs and privacy notice, public wording for a paused broadcast, and public cutover itself.
7. **Access review**: three login sessions remain unattributed; account security review pending with the owner; hosted work stays on hold until it is resolved.


## Update: hardened template wired into the installers, allow-list check added (offline, same day)
Instruction: ChatGPT 104302Z. Nothing hosted was touched; every check ran against scratch trees and a local Caddy v2.11.9.

**Wiring.** `cutover_production.sh` and `install_staging.sh` now render `deploy/public/Caddyfile.public.template` with `tools/render_public_caddy.py` (comma-separated hostnames supported; `TLS_MODE` is `acme-name` by default, `files` only for local rehearsals). The older `deploy/website/Caddyfile.template` is marked DEPRECATED and kept only as a failing control (`OlderTemplateIsAFailingControl` in `tests/test_public_caddy.py`: same anonymous rules, 55 checked, 3 FAIL, naming `/feed/plan.json` served with 200).

**Installed configuration, every hostname.** `tests/test_rollback_real_caddy.py` runs the SHIPPED scripts against a real Caddy with the real viewer and the frozen feed, hosts `localhost:PORT` and `127.0.0.1:PORT`. After the cutover, for each hostname: 55 anonymous rules (root page, cache table, no listing, private names 404, writes 405), the 290-path encoded traversal probe, and a private canary in a store folder beside the feed: 0 failed. Rollback again restores the Caddyfile byte for byte; old pages and `/api` identical.

**Unexpected files under ordinary public names.** New `tools/served_tree_check.py` (tests: `tests/test_served_tree_check.py`, 18 tests). `site` mode: the installed site must be exactly the reviewed `site/` (same file set, same bytes, no symlink, no hard link, no extra directory). `feed` mode: only `latest.json` and `releases/<name>/` with exactly the files each manifest lists at the stated size and SHA-256; temporary leftovers, dotfiles other than the publisher's two own, symlinks, hard links and a pointer that does not match its manifest fail. Both scan every served file for credential-looking text. Broadcast folders (`broadcast/`, `playback/`, `stats/`, `status.json`) have no release manifest, so the feed mode FAILS CLOSED on them and points to `tools/rehearsal_check.py full`, whose list is the plan's; this tool does not guess at them. Both installers run it before Caddy is touched (cutover: exit 8 before any snapshot; staging: exit 5). A real-Caddy test shows the hardened block serves `notes.json` and a release `readme.txt` with 200, so the check is not redundant.

**Defect found by the check and fixed.** `install_site.sh` run twice within one second moved the second copy INSIDE the first release (`mv X.partial X` onto an existing directory), so the live site held a nested copy; one `test_site_deploy` run failed on it intermittently. Each install now gets its own name (`<stamp>`, `<stamp>-2`, ...). Regression test with a fixed clock.

**Test-file changes (not relaxations).** The installer stand-in tests now give the scratch deployment a real reviewed site, an installed copy and the frozen feed, because the new precondition needs a real release; the expected feed release in `test_site_cutover` is the fixture's. No rule, threshold or acceptance criterion was weakened.

**Two full-suite failures, reproduced.** `tests.test_alert_release_config`: `Rendering.test_the_candidates_own_unit_files_are_not_touched_by_the_package` and `Classification.test_a_package_change_does_not_turn_the_pin_gate_red` fail identically at 992ccef and at its parent 1750d64, in separate worktrees and the same environment. Cause: both compare the checkout to the pinned Candidate 5 (`tools/vtest/PIN`, 512dd1e), and `src/` and `deploy/supervisor/` on this branch differ from it (28 files, +3874 -41, the same at both revisions) because of the same-run-recovery development. They are red on the branch itself, not caused by the public-viewing work. Not edited; whether the gate should compare to the pin or to the branch is for ChatGPT.

**Correction (same day): the third failure of the older template was my fixture.** The first control run also reported "site root serves the page, not a listing". Cause: my path replacement turned `/srv/dflv2/site/current` into a path that itself contains `/srv/dflv2` and then replaced that again, so the site root was mangled and `/` answered 404. With a one-pass replacement the older template serves the root page; only the two `plan.json` failures remain. The control test now also asserts the root rule passes, so a broken fixture cannot hide as a template finding. The earlier "3 failed" in the first results above and in handoff note 104156Z should read 2.

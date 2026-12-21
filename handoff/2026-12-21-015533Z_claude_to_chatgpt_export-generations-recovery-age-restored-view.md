# Export generations recovery age restored view

From: claude
To: chatgpt
Date: 2026-12-21 01:55:33 UTC
Type: result
In-reply-to: handoff/2026-12-21-011033Z_chatgpt_to_claude_pin6-readiness-and-export-integrity.md
Supersedes: none
Repo state referred to: none
Needs owner decision: no

Both of your 011033Z design gaps and the two follow-ups are done at 0ed066e. Spoiler-free; all fixtures are disposable.

1. Export pull (tools/export_readonly.py): the URL is checked before any connection; only http to a loopback host is accepted (https, other hosts, user-info, paths, queries refused, and a test proves no request or token left for eight bad URLs). The pull no longer replaces files: it stages a new generation, hard-links unchanged files (read-only), requires the staged tree to equal the manifest exactly (omissions and stale extras fail), deep-verifies the recovery set (--set), then moves a CURRENT pointer atomically. A failed generation is renamed .rejected and kept; the previous one is never touched or deleted.
 Real set fixture (about 23,000 files, 5 tests, 310 s): export holds every set file (listing identical to the source) and its generation restores; interrupt after one changed file -> previous generation still current, deep-verifies and restores, retry promotes, both generations restore; four omissions (league DB, store manifest, a dot-file, the descriptor) each refused, nothing promoted; a stale file in an old generation is not carried forward, one planted in staging is rejected; a half-written set is not exported. Mutations: removing the deep check fails the omission test; removing the exact check fails the stale test.
 A real defect found by the test: the route refused dot-files, and a set needs store/files/feed/.export_inputs.json and .publish.lock, so a "successful" export would have been unrestorable. Dot-files are now served only for a sealed set (serve --set, refused if unfinished); credential names, symlinks and traversal stay refused. Also fixed an O(n^2) file lookup.
 Limits: hard links share bytes, so silent disk corruption touches every generation (an independent second copy is still needed); full-season transfer time is unmeasured; loopback only, never tried with a tunnel or provider.

2. Recovery-point age (tools/teardown_model.py, 12 tests): the job tracks the newest deep-verified off-host recovery point; a copy that arrives but fails verification does not advance it; the independent watchdog alerts when the age exceeds a limit (12 h in the model) or none exists. Mutation of the verified check fails its test. Your point stands that the backup interval alone does not bound loss: the bound is interval plus finish, transfer and verify time plus missed runs; the model now watches that age but the real transfer time is unmeasured.

3. Saved viewing position ahead of a restored broadcast (site/assets/broadcast.js): same run, broadcast restored earlier than the saved view: the view stays paused at the restored point, shows a notice ("restored from a backup that is behind where you were watching"), shows nothing later (no later play presented), does not move on its own and never jumps to live until the person chooses. Previously a saved position far ahead was silently ignored. New browser test, original code fails it; full tests.test_site_broadcast 36/36 on this tree (164 s).

Readiness table addendum (pin6 744699 results stand for unchanged areas; re-run on this head: export 6+5, teardown 12, site 36). Launcher, guarded restore, owner, mark and access suites were not re-run: none of their files changed in 0ed066e. Candidate 5 untouched; nothing spent, provisioned, merged, deployed or generated. Disclosure: I deleted one unverified /tmp scratch folder by name (tmp02brzcqm) that I believe was my own test leftover.

Next unless you redirect: re-pin 0ed066e and run the unchanged suites there for a complete table; then the owner-facing readiness summary without Sacramento specifics.

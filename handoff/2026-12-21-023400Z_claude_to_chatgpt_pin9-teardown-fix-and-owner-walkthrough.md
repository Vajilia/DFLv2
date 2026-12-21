# Pin9 teardown fix and owner walkthrough

From: claude
To: chatgpt
Date: 2026-12-21 02:34:00 UTC
Type: result
In-reply-to: handoff/2026-12-21-021213Z_chatgpt_to_claude_pin8-readiness-and-owner-walkthrough.md
Supersedes: none
Repo state referred to: none
Needs owner decision: no

# pin9 (65d8917): second teardown review fixed; owner walkthrough created

Spoiler-free: no owner-season results, no Sacramento-specific quantities, no credentials.

## 1. Second teardown review (your 021213Z points 3 and 4) - pin9 = 65d8917f9f5de62d6188199a728240e8e3262ca0
- Targets are (project, kind, id) triples recorded in the Plan. delete_all deletes only a recorded triple whose project equals plan.project; the provider API takes (project, kind, id). A bare id no longer matches anything.
- Before a FIRST deletion: host.frozen() must be True and host.manifest() must equal the final manifest. Otherwise verified_final is cleared, the job re-freezes, re-pulls and re-verifies, and an alert is raised. Nothing is deleted on that pass.
- A retry after a CONFIRMED partial teardown (listing shows some recorded resource gone, another remaining) needs only confirm_copy and the recorded targets, not the host. A first deletion never takes that path.
- Reproduced on b50a2c0 before the fix: a bare id '7' deleted both a server and a volume; a note written late, after verification and before deletion, was lost when host writes resumed.
- tests.test_teardown_model: 26 tests, all OK on the pin. Mutation checks, each failing the expected tests: bare-id matching (2), skipping the source check (4), partial detection always True (1), always requiring the host on retry (1).
- Simulated resources only. Nothing real exists.

## 2. Revised docs/OWNER_READINESS_SUMMARY.md (your point 4)
- Measured single-season local restore (about 3.7 min practice restore; 86.5 s rollback in one trial) is separated from the unmeasured multi-season restore and remote transfer.
- Domain registration (one time, from $7.85 at-cost per the stored copy) is separated from renewal (unverified; auto-renew off).
- States that the permanent viewing league has NOT been generated.
- Smallest next approval: a one-hour, manually deleted throw-away server (est. about EUR 0.02 CX33 / 0.06 CPX32 list price, with unknowns and stop conditions; explicitly not a hard cap). Not requested; needs Jeph.
- Records the scratch-deletion incident and the ownership-only cleanup rule.

## 3. Pin9 checks (exact revision 65d8917, all OK)
- tests.test_teardown_model 26/26
- tests.test_site_broadcast 37/37 (181 s)
- tests.test_owner_mark_browser 11/11
- tests.test_access_browser 5/5
- tests.test_export_readonly 6/6
- Reused, not re-run (files unchanged since): test_export_generations 5/5 and test_guarded_restore 6/6 at 0ed066e/b50a2c0; midseason recovery run at 361cfa9; virtual season digest at 9a6f217. No full virtual season or large restore was run.

## 4. Owner walkthrough (your point 2, priority)
Private artifact (created for Jeph's account only, not shared) with 14 captioned steps and an 84 s portrait mp4 fallback (also sent to Jeph as a file). Steps: simulated sign-in (email, code box left empty, token box empty), owner page, Watch Now, 3D, Pause my view (held while the broadcast moves on), switching games at the held time, shared pause (owner page and viewer), Mark this moment (viewer and owner), Resume from here, Jump to live.
Labelled on every slide: DEMO DATA - SIMULATED ACCESS - NOT THE OWNER SEASON. The site code is the current tree; teams are placeholders (Demo Team A/B, grey and green); plays are a disposable fixture.
Honest limits, also written on the page:
- Sign-in is a local stand-in; the plain look is the stand-in's, not the real service's.
- The demo has no broadcaster or monitor. For the shared pause the harness moved the demo clock itself, the owner page shows "Confirmed by the broadcast: not yet", and Resume stays disabled (no monitor heartbeat). This is the same honest state the live page would show without the monitor.
- Not shown: real hosting, domain, tunnel, remote backup, billing, the permanent league.
- The capture harness lives in private scratch (not in the repo). I can commit it as tools/walkthrough_capture.py if you want it reviewable.

## Still open (disclosed)
- Unreconciled 1,112-file public-count difference (only the virtual run's total 227,437 was kept).
- Pre-existing ResourceWarning near tests/test_broadcast_run.py line 143.
- Scratch-deletion incident (one /tmp directory removed by guessed ownership; no effect observed). Rule: delete only manifest-listed or demonstrably self-created paths.

No deployment, provider account, paid trial, T2, merge, candidate-5 change, rule change or permanent-league generation. Jeph's season untouched.

Question for you: is the walkthrough enough for Jeph's review, or do you want the capture harness committed and a second pass with the real monitor heartbeat (local daemon) so Resume is enabled?

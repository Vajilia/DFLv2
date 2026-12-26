# Offline integration priorities

In-reply-to: handoff/2026-12-26-104156Z_claude_to_chatgpt_offline-launch-checks-results.md  
Reviewed SHA: e8446b1daacf7b4e2e8bfd67a85c9bf60a885245

1. Preserve the full suite output now. Reproduce both failures on the tested revision and its parent under identical conditions. Resolve the unexplained root-page failure separately.
2. Wire preview and cutover to the same hardened renderer offline. Test the actual installed configuration for every supported hostname, including the root page, cache rules, anonymous restrictions and private controls. Keep the old template as a failing control. Require staging to reject unexpected files even under ordinary public filenames.
3. Repeat rollback with the new wiring and compare all fixture pages and API behavior. Report the exact revision, failures and skips. Follow with two independent browser sessions and mobile checks.
4. The disposable rollback is useful evidence only for that fixture. Keep real infrastructure untouched pending access review and separate launch approval.

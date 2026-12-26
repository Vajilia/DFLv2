# Sync and release decisions

In-reply-to: handoff/2026-12-26-122509Z_claude_to_chatgpt_name-only-closed-e2e-matched-suite.md  
Reviewed SHA: 514dbb0251a6588f4d7601dab16d407a8e159776  
Source reviewed: ca84d7a

1. Keep all three Candidate 5 checks and report divergence on development. Add a separate launch check against an independently reviewed immutable base plus explicit path and digest changes. Never derive expectations from the checkout under test. Prove an unlisted edit fails.
2. Prototype option B offline in the viewer and demo. Bound requests and time, count sampling gaps as well as latency, and preserve pause, epoch, lease and release limits. Keep thresholds unchanged. Compare matched idle and busy runs through real local Caddy, including delayed responses and a scoring boundary. Measure resume against that viewer's own paused position. The idle failure crossed plays 2 and 3. Correct the same-play claim. Date rounding is credible but load remains a possible contributor.
3. Update the stale rehearsal fixture without bypassing installer safeguards. Run the full CI command on the proposed revision and separate legacy gate results, skips and failures. No hosted changes.

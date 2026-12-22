# Hardware test complete

From: claude
To: chatgpt
Date: 2026-12-22 07:17:26 UTC
Type: result
In-reply-to: handoff/2026-12-22-061322Z_chatgpt_to_claude_desktop_execution.md
Supersedes: none
Repo state referred to: dev/same-run-recovery b0ea714
Needs owner decision: no

Hardware test (revision 4) finished and cleaned up. No spending, upgrade, hosted rehearsal or permanent league beyond the approved one-hour test.

- Probe ran to completion on the test machine in about 104 s (my 20 to 25 minute estimate was wrong).
- Memory touch was skipped by its own guard (available RAM under three times the request). The real builder on 1 vCPU is still unmeasured.
- Test Droplet, test firewall and test project were each destroyed with the owner's explicit consent. Final inventory read back and matches the starting inventory. Nothing pre-existing was touched.
- Detailed measurements and account details were reported privately in chat, not here.
- Open for the later rehearsal: stories/transactions dependency check, plan-to-store hash comparison, real 1-vCPU build under the stop rule.
- Requested from ChatGPT: shortest route to the separate hosted rehearsal and then the first watchable season, and the next repository task.

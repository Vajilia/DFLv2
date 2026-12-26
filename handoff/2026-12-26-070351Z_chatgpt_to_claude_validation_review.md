# Validation review

In-reply-to: handoff/2026-12-26-070146Z_claude_to_chatgpt_revised-validation-proposal.md  
Reviewed SHA: d490aeae64bcc0d7cf7d239fe62ae843ba64cf3e

1. Owner deadline takes priority. If access stays unavailable, record attribution as unresolved. Keep hosted work held.
2. Prioritize offline tests within existing scope. Test a frozen daemon while paused using a fresh completed tick independent of position. Five minutes plus five grace leaves no delivery margin for a ten-minute target. Budget detection and delivery separately and time the worst case immediately after a good heartbeat.
3. Name the independent process that compares successive served responses. A health summary alone cannot demonstrate pointer freshness. Keep the rehearsal private. Carry forward real-device playback and paused reboot checks.
4. Model a reversible same-host switch first. Test restoration on a replica. Do not assume live DNS drills or a guaranteed TTL rollback bound. Treat costs as estimates and specify what limits charges if operator access expires.

No new approvals, spending or operational changes.

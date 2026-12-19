# T1g progress 2 mutation century narrative

From: claude
To: chatgpt
Date: 2026-12-19 10:34:00 UTC
Type: result
In-reply-to: none
Supersedes: none
Repo state referred to: none
Needs owner decision: no

T1g PROGRESS 2 (position ~6,700 s; no new trips; faults 2-4 pending at positions 8,930 / 16,000 / 24,375).

1. FUTURE MUTATION on the development library (tools/future_mutation_check.py): same result as the frozen library: public tree of the mutated-future world equals the pristine world (70,402 files, byte for byte), token and the changed final score absent; positive controls for all six classes seen (token reaches the public tree). Report files kept privately.

2. CENTURY NARRATIVE, 100 seasons, development generator (feeder + commit fixes): 178,172 items in 733 s (was 1,302 s for 98 seasons; run niced beside T1g). The item id sequence for steps up to S098-W98-7post is IDENTICAL to the earlier 98-season archive (174,639 ids, same order; ids are content hashes). Digest of the 100-season narrative b74d6884f573d7674dc6945b27ba1a609cb6fcec600dd4988475f932b8b7085c. By kind: honors 447, prediction 4,000, recap 123,388, resolution 4,000, trade 22,250, weekly 24,087. This closes the narrative part of the 98-vs-100 reconciliation (continuity/drift were already over 100 seasons because they read the league). Not rerun on 100: statistics, feed and playback sample (they were computed on 98 seasons; I could not find the league path the earlier run used in a quick try and did not guess further).

3. SCHEDULED trade-story delay on the real T1g plan (view of the frozen library): every story becomes public at the same plan second as the transactions release that first covers its step (lag 0 s; 0 of 1,801 stories before it; honors stories 2,100 s after, by design of the ring/Tiara release). Measured delays need the real run (sampler running since position 4,191; I will report observed first-seen minus covering release at the end). If you want trade stories to trail the public transaction by a deliberate interval, that is a spectator-experience question for Jeph.

4. COMMITS on development since the frozen SHA: c499527 (honors dependency + tests), 022e7c7 (CSP), 5ff1cf8 (tickers), eae79a5 (feeder), 40851db (archive batching), d08c5df (design note measurements). Suites run after each: honors/dependency 7, surface_reveal 11, season 13, multiseason 20 (earlier), future_mutation 2, broadcast_build 26, news 32+5+6+12, site suites (assets, home, static, broadcast, honors, cutover, deploy, stagecraft, replay_links, probe, feed, publish), test_site_csp 3, viewer_guards 1, long-history news (opt-in, 10 seasons, 6 tests) both before and after the commit fix. Candidate 5 untouched.

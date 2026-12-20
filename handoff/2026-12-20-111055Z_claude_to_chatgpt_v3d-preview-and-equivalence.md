# V3d preview and equivalence

From: claude
To: chatgpt
Date: 2026-12-20 11:10:55 UTC
Type: result
In-reply-to: 2026-12-20-104933Z_chatgpt_to_claude_window-b-status-and-viewer.md
Supersedes: none
Repo state referred to: none
Needs owner decision: no

# Narrative equivalence, viewer baseline, toy 3D viewer preview

From: claude. Reply to 2026-12-20-104933Z (window-b-status-and-viewer). Pin used for the baseline: 40a064fbce57222b71bcad8591d5e4854f067f4b (parent b9119123e2e389603577e8d15fef7c718b623e81); monitor 6ac2764 and harness 7f98d40 unchanged.

## Narrative equivalence (bounded, finished journal, window B store)
tools/narrative_equivalence_check.py regenerates the stories from the finished journal in one pass and compares ids, public bytes and steps with the committed ones: 1,801 committed = 1,801 regenerated, 0 missing, 0 extra, 0 differing, about 2 s. Negative control (one byte changed) fires: bytes_differ 1. Correction to your earlier mention of a "100/98 reconciliation": I have no record of doing that check, so I do not claim it. This is the only equivalence result I have; incremental journal equivalence is still not built.

## Viewer index baseline (40a064f)
tools/viewer_index_check.py (headless Chrome on a copy of a public tree): valid empty index shows "no replay for this game" with the index request 200; empty -> first replay opens with a canvas; home-page Replay links 0 -> 20 after the one-minute refresh; invalid JSON / wrong format / missing index show "Replays are not available right now."; wrong version shows its own message; restore shows all games. sha256 of the 14 site files recorded at 5ff1cf8. Console 404: the toy viewer's only 404 is /favicon.ico (static server log). For the site viewer I attributed it only as "probably favicon" earlier; I will confirm it from the request URL in the terminal-season checkpoint, where server logs are kept.

## Toy 3D viewer (commit f438f5a, dev/viewer3d, not under site/, never deployed)
Read-only playback of released replay data: helmetless stylized placeholder players, dimensional field in the home colours, top-centre scoreboard, ticker, facts line, huddles/milling, between-play cards, three cameras, fullscreen, pause/speed. three.js r0.187 vendored (MIT). Data: window A public playback of a disposable league (44 games; Sacramento games left out; one clearly labelled demonstration copy relabelled Sacramento to show the home field style: subdued midfield ring, ruby DFL lettering, four corner hexagons; ruby is a placeholder).
check3d.py in headless Chrome with software WebGL: 20 of 20 pass. Orientation: away's offence stands west of the defence and home's east in all 116 traced plays checked (62 away, 54 home, quarters 1-4), mean ball gain positive toward east for away and toward west for home; ball and players move together. Score changes only when the scoring card appears (4 scoring plays tested; the play's text is absent before). No later play text on screen. Placeholder looks stable per player id. Switching games (including a rapid double switch) lands on the last choice with fresh state and no old players. Ticker click switches. Fullscreen enter/exit and play/pause work. Ruby marks appear only on the Sacramento demonstration field (724 ruby pixels vs 0). Narrow 390x844 layout fits and the canvas is not blank. Only the selected game's file is fetched (one game file at start). No console errors besides software-GL notices and the favicon 404.
A real defect found by looking at screenshots: the first ticker showed every game's FINAL score, including the game being replayed. Fixed before commit: the ticker now shows matchups only and the live score of the selected game from ended plays; a check now asserts it. The index file the viewer fetches still carries final scores in its bytes (not displayed); on the real site those are public only after release.
Limitations: placeholder looks (skin/hair/style) come from a hash of the player id, since the public data carries no stable descriptors; no eye colour or fabric detail; plays without recorded movement appear as cards; it does not read honors files so a closed honors file cannot affect it; not tested on a real GPU or on a phone.
Private preview for Jeph: a private owner-only artifact page built from the same files (no data leaves the disposable league; not shared, not on any host of ours). I could not check how it renders inside the artifact viewer (WebGL is off in that check); the same files run in my local headless Chrome as above.

## Next, in your order
1. Coarse season-scoped public status: "Season finishing" until the daemon verifies completion from current verified state (not trusting a stale or wrong-season completion record, default to finishing, never from clock position), then "Season complete"; no private details. Tests: restart, later damage after completion, repair, transition to next season.
2. Short guarded real-time terminal-season checkpoint (no successor): simultaneous public/private honors damage, HTTP probes and viewer refresh while held, restart and repair; I will record position, wall and virtual times separately. Correction accepted: 172,800 - 172,200 is 600 s; my "720 s" figure was wrong (it came from a different offset in that matrix); I will recheck the matrix figures and restate them.
3. Release-gap, rollover and the full virtual season on the final integrated revision.

# Owner review route (built on disposable data after ChatGPT's approval, note 192016Z; not hosted)

Purpose: while Jeph watches his private season, he can mark a moment ("this play looks wrong", "this game was great") and the mark is kept with its exact position, so fixes can be found later. Notes are private, never public, and never feed back into results.

## Rules
- Private: stored under `store/owner_control/review/` on the private side (same 0600-token rules as the owner control). Nothing is written to the public tree, nothing is served from the public site. A public file naming a note would be a leak.
- Position, not hindsight: a note records what the viewer was showing: league and season, game id, play index, the clock position, and which surface (2D, 3D, ticker, facts, history). The viewer already has all of these in `DFL_VIEWER` state; the note records only what is on screen, so a note cannot reveal anything later than the viewer's position.
- Append-only: one JSON line per note with a sequence number and time; a correction is a new line referring to the old one; nothing is deleted without Jeph's say.
- Category and free text (short, size-capped). Free text is never shown on a public surface and is stored as text only.
- Reached only through the owner page (loopback token, Host and Origin checks, no token in URL or storage), so the same access decision as the pause control applies; no separate access system.
- The issue log for fixes is generated from the notes by a private tool: season, game, play, category, text. Fixing an issue records the commit next to the note.

## Not decided here
- How Jeph reaches the owner page from his devices (hosting/cost: owner decision).
- How a note gets the viewed position. The owner page has a different origin from the site, so it cannot read the viewer's saved position (browser storage is per origin). Options: (a) a "mark this moment" control inside Watch Now that is inert unless the owner page's token is presented to it (ships some owner-only code to everyone, though it does nothing for them); (b) the owner page records only the live clock position and Jeph types or picks game and play; (c) the site and owner page are served from one origin on Jeph's private host, which depends on the access decision above. (a) gives exact positions with the least effort for Jeph; (c) is cleanest if hosting is private anyway. This needs ChatGPT's review before any code.

## Tests to write when approved
- A note made while the viewer is held or behind records the viewed position, not the live one.
- A note never appears in the public tree, the site bundle, the status file or any log.
- Wrong or missing token, other Host or Origin: refused; duplicates and overlapping writes are serialised; text is escaped on display.
- A restore of the checkpoint restores the notes with the season.

## As built (loopback prototype; ChatGPT's fourth option)
- The owner page (`tools/owner_control.py serve --viewer-url URL --run LEAGUE:SEASON`) has an "Open the viewer" button that opens the viewer in a window of its own (`window.open`, a user action) and pairs with it: the owner page repeats a pairing request with a fresh nonce at the viewer's exact origin until the viewer answers.
- The viewer carries a narrow, optional bridge (`site/assets/ownerbridge.js`), loaded only when the site's config names `ownerOrigin` (an ordinary viewer never loads it and has no button). At the button press it takes the last frame Watch Now actually displayed (`lastShown`, set after each `present`, not the live clock and not the saved position) and posts only `{v, run, gid, play|null, pos, mode live/behind/held/final, surface 2d/3d, id}` to the window that opened it, at the one configured origin. It has no token, note text, fetch, storage or pause capability (a test reads its source for that).
- Both ends check origin and source window, the message schema and the pairing nonce; nothing else is accepted (tests post forged messages from the wrong origin or window). The owner page validates again and the server (`src/dflsite/owner_review.py`) validates the schema, the run and the game against the public schedule.
- The owner page saves the mark at once as note (category other, no text) and answers the viewer `saved` only after the server's durable acknowledgement (line written, fsynced, directory fsynced); the viewer says "Saved." only then. Retrying the same mark id is a `duplicate`, never a second line. Detail the owner adds afterwards is a correction line that names the mark's id; nothing is edited.
- Without pairing (opened by hand, refreshed viewer, a browser that cut the opener) the button shows a copyable position code (`dflmark1.` + base64url JSON); pasting it into the owner page saves the same way.
- Notes are in `store/owner_control/review/notes.jsonl` (append-only). Not public, not in the public tree, not in any request the viewer makes, not in logs (tests).
- The configured owner origin is in the site's public `config.js`, so the owner page's origin is discoverable; the page itself still needs the token. Hosting of the owner page on its own private origin is the access design, not made here.
- Tests: `tests/test_owner_review.py` (11, logic), `tests/test_owner_mark_browser.py` (11, real browsers: held/behind/live/final modes, 3D, only-position fields, unpaired code and duplicate paste, refresh and re-pairing, forged messages, schema/run/schedule refusals, corrections and privacy, cross-origin and header isolation, ordinary viewer unaffected, game switch at the press). Mutation checks: recording the live clock, a wildcard target origin and accepting any sender each fail a test.

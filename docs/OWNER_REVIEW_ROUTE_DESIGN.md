# Owner review route (design for review; nothing built)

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

# Viewer asset architecture (2026-12-10)

Code: `src/dflsite/assets.py` (data and pure functions only, no drawing). Tests: `tests/test_site_assets.py` (14). Implements section 7 of `docs/OWNER_DECISIONS_2026-12-10.md`.

* **Manifest per club.** Entry fields: status, palette, logo, home and away uniform templates (body, trim, number color, helmetless), field template, bowl uniform, decorations. The schema is closed. **No identity is established without the owner:** an entry can be `approved` only with `approved_by` and `approved_on`; anything else is a `fallback`. The visual boards and the six selected Southwest concepts are references only and are not data here.
* **Functional fallback.** A flat jersey in the club's existing feed colors (or, with `neutral_only`, two fixed neutrals that name no club color), plain template, no logo, no bowl uniform. Numbers are black or white by contrast. If two jerseys in one game would be hard to tell apart, the visitors wear their alternate. Judgment call for the owner: the fallback reuses the colors the feed already publishes for each club; if the owner prefers that no palette be used at all before approval, `neutral_only` does that and changes nothing else.
* **Player appearance** (skin tone, hair style and color, build, height scale of 0.94 to 1.06) is a pure function of league id and player id, with neutral tokens, no hidden rating or trait, no dependence on club or uniform. A traded player keeps her looks; `render_spec` swaps only the uniform and number. Athletes are helmetless.
* **Simplified sprites** for a distant camera: jersey, trim, hair color and number.
* **Direction of play.** `to_screen` maps a recorded play (offense attacking positive x, as the engine records `los` and the run hole) so the home offense attacks screen-right and the away offense screen-left for the whole game, overtime included. It is a 180-degree rotation about the field's centre (exact, distance- and handedness-preserving), applied at display time; the recording is never changed.

Not done: the renderer, the animation system, huddle and formation cosmetics, contextual graphics, the tickers, fullscreen and the scoreboard (those need a front end), personalized home fields beyond the manifest slot, and neutral-site branding. One thing to confirm against a real trace before the renderer is built: that the recorded frame is offense-positive-x with a field symmetric about the centre line (the engine's `los` and hole position say so; the trace module does not state it).

## Temporary athlete sprites in the replay viewer (2026-12-12)

`site/assets/playback.js` now draws each athlete as a small helmetless figure (jersey in the club's published feed colour, hair, skin, build and height from the same pure function of league id and player id as `assets.appearance`; a synchronous SHA-256 in the page makes that possible at draw time) in place of the plain numbered disc, whenever the circle is large enough to show a face; smaller than that the disc is kept. The skin and hair swatches are **temporary placeholders**, not an approved look, and no club identity or palette is introduced: jerseys use only the colours the feed already publishes. `tests/test_site_sprites.py` checks the JavaScript hash against `hashlib`, the appearance function against `assets.py` on 122 ids, and drawing on a recording canvas. Hit testing, motion and everything the file records are unchanged. Still not done: huddle and formation cosmetics, contextual graphics, neutral-site branding, club logos and franchise art (owner, ChatGPT and daughter).

## Stagecraft: huddles, between-play graphics, full screen, scoreboard, tickers (2026-12-12)

`site/assets/stagecraft.js` holds the pure rules; `playback.js` and `broadcast.js` use them. All of it uses temporary assets and changes nothing the files record.

| Feature | What it does | Guard |
|---|---|---|
| Cosmetic huddle and line-up | After a recorded play ends, during the existing 1.2 s hold, players jog (at most 8 yd/s) toward a huddle behind the ball's final spot and then a plain line-up; the label "Between plays · illustrative, not recorded" is shown. Off when the browser asks for reduced motion. | At t = 0 it is exactly the recorded end pose; it reads only that play's end pose and ball spot (no other play, so no next-play information); the hold length is unchanged (a test advances to 0.01 s before and after 1.2 s); recorded samples, events and scrubbing are untouched. |
| Between-play graphics | A drive summary (plays, time, result) after the play that ends a drive has finished; "Start of quarter N / second half / overtime" with the score at that point on the first play of a period. | Reads plays at or before the one on screen only (a test compares the output with the list truncated at each play). |
| Full screen | A button on the viewer; the browser's full screen when allowed, else the viewer fills the window; Esc leaves. The scoreboard and tickers are inside the picture, so they stay with it. | |
| Scoreboard | Top centre, over the field. | |
| Live-score ticker (broadcast page) | Every other game on the air with its score and period clock, each at its own broadcast time (position minus window start minus delay), counting finished plays only; click to switch game. The game being watched is not listed (so a rewind cannot be undercut by its live score). | Test: changing a later or in-progress play's score changes nothing shown. Other games' released plays are polled every fifth second, at most 16 games. |
| History ticker | A rotating line from the published `history.json`: titles won by the two clubs and the latest champion. | Committed seasons only. |
| Persistent looks | Done earlier (`assets.appearance`, same in the page). | |

Tests: `tests/test_site_stagecraft.py` (Node; pure rules), `tests/test_site_viewer_stage.py` (browser, real archived game), `tests/test_site_sprites.py`.

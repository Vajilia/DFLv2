# Broadcast frontend contract (prototype, version 1)

Branch `frontend/watch-now-48h`, based on prototype `61d7612`. No production deployment. `site/assets/broadcast.js` implements the client; `src/dflsite/broadcast.py` is the publisher/reference. Public data is GET-only. No engine imports in the browser or timetable.

## Paths and publication

Base is `DFL_CONFIG.broadcast` or `DFL_CONFIG.feed + 'broadcast/'`. For an isolated preview use `{broadcastOnly:true, broadcast:'/broadcast/'}`. This mode does not fetch the simulation feed/status or ordinary complete replay index. No new server route is installed by this branch.

| Path | Contents | Cache policy needed at deployment |
|---|---|---|
| `clock.json` | format `dfl-broadcast-clock`, state, anchor_pos, anchor_wall, lease_until, epoch; publication guard adds ready_until | no-store |
| `schedule.json` | format `dfl-broadcast-schedule`, format_version 1, windows `{label,start_s,slot_s,games:[{gid,away,home}]}` | revalidate/no-store |
| `live/<slug>/manifest.json` | gid, live/final state, number of contiguous released segments, seg_s, delay_s, speed=1, start_s | no-store |
| `live/<slug>/head.json` | public replay identity, teams, roster, sampling and field; kind=live-game; no final score or total plays | immutable |
| `live/<slug>/sNNNN.json` | gid, n, plays with `t0` and `dur` in normal-speed game seconds | immutable |
| `live/<slug>/end.json` | final, winner, tie, periods, play counts, replay filename; published only after the last play | immutable |
| `replays/index.json` | format `dfl-broadcast-replays`, format_version 1; completed broadcasts only | no-store |
| `replays/<filename>` | existing complete public replay format 1, after broadcast | immutable |

Slug replaces `/` and `:` in gid with `-`. Missing unreleased files are 404 and must never be cached as immutable. Private store and temporary files must not be served. Failed segment loads retry without jumping over a gap. Formats/manifests the client does not support are refused.

Future playoff/Coronation participants are omitted until `announce_s` (kickoff by default), not published merely because the engine already computed them. Schedule refresh is every 15 seconds; a new game's appearance can be delayed by that poll interval. Games that overrun remain on-now until actually final; slot expiry alone is not proof of completion.

## Clock and frame selection

Take server time from the HTTP Date header, plus half the measured request round trip and the half-second Date rounding correction. Advance from that sample using performance.now, never the local calendar clock. Poll clock every two seconds. Require the Date header and finite clock fields.

`limit = min(lease_until, anchor_wall + ready_until - anchor_pos)` when a publication horizon is present; otherwise the legacy demo's lease is the limit. Production must use the guarded publisher. Running position is `anchor_pos + max(0,min(server_now,limit)-anchor_wall)`; paused position is anchor_pos. Stop and show paused when the limit is reached. Downtime extends the wall-clock finish; no catch-up burst.

`tau = position - start_s - delay_s`. Select the last play whose t0 is at most tau. Show its recorded motion at `min(tau-t0, trace.t_end)`. Keep the score at the previous play while a traced snap is moving, and show “Play in progress.” until that movement finishes. Never pass future plays into the renderer. Event cards retain the no-movement fallback. The final/full replay view opens only once end.json is released and the last play's duration has elapsed.

Rewind is bounded to already released elapsed coverage and pauses the local view. Jump to live reattaches to the shared clock. No live speed/fast-forward control. On-demand final replays keep their existing play/pause, speed and seeking controls.

## Renderer integration

`DFLPlayback.create({live:true, entry:{gid}, load:()=>Promise<public-header-with-placeholder-play>})` creates a field-only renderer with replay controls/list hidden. `present(play, elapsedSeconds, previousScore)` draws the selected released play under the external clock. It does not run its own game clock. `destroy()` cancels its listeners/animation frame. Existing `create` callers without live:true are unchanged.

The app route is `#/watch` (optional selected gid in the next encoded path segment). The controller is destroyed when leaving Watch now. Selected games load their own manifests and segments; the page does not download every concurrent game.

## Limits and rollout gates

This is buffered full-play publication, not zero-peeking: network inspection can expose the whole current traced play and starts in its release bucket. Source HTTP Date accuracy is subsecond, not frame-perfect. Real-phone and full fresh-season acceptance remain required before release. Private weekly snapshot building, Honors publication and full-season overrun/reveal integration are still unbuilt; broadcastOnly mode must not be mistaken for completion of those jobs. Keep production and the stopped league unchanged.

## Season-mode additions (backend integration, additive; nothing above changed)

`docs/BROADCAST_INTEGRATION.md` describes the producer. What a frontend can now rely on, and what it must handle:

**Public folder layout** (the folder is the feed root; `broadcast/` is its child, as `DFL_CONFIG.feed + 'broadcast/'` already assumes):
`latest.json`, `releases/<release>/…`, `status.json`, `playback/index.json`, `playback/games/*.json`, `broadcast/{clock,schedule}.json`, `broadcast/live/<slug>/…`, `broadcast/replays/{index.json,*.json}`, `broadcast/honors/{index.json,s001/<part>.json}`. Every results-bearing file follows **broadcast** progress. Old releases remain on disk; follow `latest.json` only.

**`schedule.json`**
- Lists windows that begin within six hours and every window that has begun, not the whole year.
- `start_s` of a window that has not begun can move **later** when an earlier game overruns. The move becomes visible only after that earlier window's nominal slot has expired with a game still live; at least 300 s remain before the next kickoff, so the existing 15 s schedule refresh is enough. A window that has begun never changes `start_s`. `slot_s` is the nominal slot and is not extended.
- `games` of Bowl, Coronation and postseason windows is empty until the previous results block is revealed (not merely until kickoff). Render an empty `games` as "participants to be announced"; today the client skips such a window.
- Do not treat slot expiry as the end of a game (unchanged): `end.json` is the end.

**`status.json`** keeps format `dfl-feed-status` 1 and the existing fields, plus `"source": "broadcast"`. `league_events`/`published_events`/`release` are the events whose results are **public**. `runner.state` is `running` while the broadcast clock is advancing and `paused` when it is paused, held for lack of built material, or has lost its daemon's lease; `until_events`, `next_event_due` and `pace_seconds` are null; `limit_reached` is false. **Frontend requirement:** `health()` currently words these as "Simulation paused. The league is not advancing." For `source === 'broadcast'` say "Broadcast paused" / "Broadcast running" (the league is not what is paused), and do not show "next event about …".

**Replay links.** `broadcast/replays/index.json` gains a game when its broadcast ends; `playback/index.json` (the ordinary replay links on schedule, team and history pages) gains it with the weekly results block, when the feed also shows its result. A game can therefore be replayable from Watch now minutes before the ordinary pages list it as final. That is deliberate: do not "fix" it by deriving results elsewhere.

**Honors** (new, `broadcast/honors/index.json`, format `dfl-broadcast-honors` 1, kind `index`; a 404 means nothing has been revealed yet, which is the case until the Bowl ceremony): `parts` lists what has been revealed so far (`part` = `rings`, `tiara`, `halls`, `fan_entrant`; `season`; `file` relative to `broadcast/honors/`); `unavailable` lists awards the engine does not implement, with a reason. Each part file is `kind` = its part, `status` = `recorded` | `not_recorded` | `none`, a `note`, and `recipients` (players: `id`, `name`, `pos`, `club`; staff: `name`, `role`, `club`, no id), `counts`, `side` (rings) or `club` (tiara); `halls` has `halls[]` (scope + registers of positions), `entered_this_year`, `rule`, `eligible_players`, `unavailable`; `fan_entrant` has `entrant` (null when none). **Frontend requirement:** an Honors view that shows only what is present, shows `note`/`rule`/`unavailable` text verbatim, and never fills a gap (an empty halls list in a first year is correct, not an error). Parts appear one at a time during the Honors show; the index changes as they do.

**Pause and hold.** `clock.json` pauses for three reasons the client cannot tell apart and need not: an owner pause, a daemon outage (lease), and a builder that is behind (`ready_until`). Keep the existing "Broadcast paused" wording.

**Limits unchanged and stated again:** whole-play segments allow network peeking at the current play and the plays in its release bucket; HTTP Date has one-second resolution; the 390 px `team/ALA` overflow in `test_site_static.py` is an existing frontend issue and is not touched here.

## One viewing position (Watch now, added after the first private review)

Every surface on Watch now (the field, scoreboard, play text, other games' scores, the games lists and final badges, and the history line) is computed from ONE number, the **view position**, never from per-game state.

- `follow`: the view is the shared broadcast position. `held`: the viewer paused at an absolute position (the league and other viewers carry on; the page says so, and says separately if the broadcast itself is paused). Otherwise the view runs at normal speed behind live from where it was (after Resume, a rewind, or a gap). It never runs faster than real time.
- Each game's own time is derived from the view position (`pos - window.start_s - delay_s`); before kickoff the page shows the pregame, never play zero. Switching games keeps the view position.
- A game counts as finished for the view only when the view has reached its provable end (all its plays and `end.json` are in and `window.start_s + delay_s + last.t0 + last.dur <= view`); the replay index alone is not proof. A finished game's score appears nowhere until then. The full replay is fetched only after that.
- **Fetching.** At live the page reads every released segment. A paused or behind-live view reads only the segments its own position needs (a running one the next bucket just before it is needed) and does not read `end.json` or the manifest again while paused, so a paused browser never downloads results only to hide them. Segment n holds plays that start in `[n*seg_s,(n+1)*seg_s)`; the server releases segment n when the broadcast is `n*seg_s` seconds into the game, i.e. up to `delay_s + seg_s` seconds ahead of what a live view shows. Local masking covers that margin; it is not secrecy.
- **Masking.** The renderer receives only the plays up to and including the one on screen. While a traced play is moving, its text, kind and score are masked ("Play in progress.", kind `snap`, the previous score).
- **History facts** (`history.json`) have no provable as-of time, so they show only at live.
- **News.** Watch now shows none. The home page's notices come from the release (`notices.json`) and follow broadcast progress as the rest of that release does.
- **Gaps.** A pause in the page's own ticks longer than 2 s (sleep, a background tab, a dead connection) is a gap: the view waits where it was and continues in order, with a notice and Jump to live. If the data for the next moment has not arrived the view waits for it rather than jumping over it.
- **Resume.** The page stores `{game, position}` in `localStorage` (not a cookie, never sent) at most every 5 s and on hide; a later visit that is 15 s or more behind live starts held there and offers "Resume where I left off" or "Jump to live".

## Saved viewing position (v2)

- The page saves its own position immediately when the viewer pauses, seeks, switches games, resumes, jumps to live or falls behind live, and on pagehide/visibility change, as well as every five seconds.
- A saved position is scoped to one run and season (league id and season from the feed manifest, plus the schedule's year, window count and first game id). A fresh run that reuses game ids never inherits it. Version 1 entries are ignored.
- An explicit pause is restored at any lag, including zero, before anything newer is fetched or drawn; a view that was running behind live is restored as running behind; a view that was at live is offered a resume only after an absence of 15 s or more.
- Limit: the saved position is a local, per-browser convenience. Leaving Watch Now destroys the view and saves it; the Home and Schedule pages show whatever the public feed has released and are not masked by a local hold.

### Additions after the second review

- The saved time is rounded down (to a thousandth), never to the nearest tenth, so a reload cannot land on a reveal. It is the pinned time of the whole broadcast and is independent of which game is selected: an address that names a game decides what is shown, the saved time decides when.
- Leaving Watch Now for a page that shows released results (Home, Schedule, Standings, Honors) while the view is held or behind live asks first. Stay and browser Back put the address back; nothing else is rendered. Leave anyway remembers the held position for the way back.
- The page tells the 3D renderer how fast the view is really moving (`ctx.rate`, 0 when held, paused, buffering or waiting for data). The renderer never assumes motion for a first frame.

### Between plays in the 3D view

- After a play's result is on screen the page may hand the renderer `ctx.next`: the NEXT play's opening formation only (its index, which side has the ball, and a one-frame trace cut by the page: no movement, ball path, text, kind or result). It is never sent while a play is still in progress, and only when the next play is already released and loaded. The renderer uses it to walk the players into that formation during the hold after a traced play and the last 1.2 s of an event card; without it the players just mill where the movement left them.
- `ctx.age` is how far into the current play the view is (used for event cards); `ctx.rate` and `ctx.frozen` are as above.
- The one club with its own field marks (placeholder ruby lettering, a subdued midfield ring and four corner hexagons) has them when it is the home club; every other field uses only the home club's public colours and abbreviation. These are development placeholders, not approved identities.

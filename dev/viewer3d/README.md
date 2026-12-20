# DFL 3D toy viewer (development only, not under site/, never deployed)

Read-only playback of RELEASED replay data (playback/index.json + one game file at a time) with stylized helmetless placeholder players, a matching dimensional field, scoreboard, score/facts tickers and between-play cards.

Run privately: `stage_demo.py --playback <PUBLIC>/playback --out DIR` (stages the viewer + data of a disposable league; Sacramento games are left out and one clearly labelled demonstration copy shows the Sacramento field style), serve DIR on 127.0.0.1, open `index.html` (`?game=<gid>`, `?base=` for another data folder). `check3d.py --url ...` runs the headless-Chrome checks (software WebGL).

Rules implemented: away always attacks east (screen right), home west, never reversing at quarters or possession changes; scoreboard/facts/banner use only plays that have ended; the ticker shows matchups only and the live score of the selected game; only the selected game's file is fetched; switching games clears all state (token-guarded).

Limitations: player looks (skin tone, hair, style) are placeholders derived from a hash of the player id, not stable public descriptors yet (the public data carries none); eye colour and fabric detail omitted; the ruby DFL lettering/hexagon colour for the Sacramento field is a placeholder; plays without recorded movement appear as cards; the demo data is a disposable league; three.js r0.187 (MIT, vendored in vendor/). It does not read honors files, so a closed honors file cannot affect it.

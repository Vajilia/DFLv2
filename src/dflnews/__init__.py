"""The DFL narrative layer (docs/OWNER_DECISIONS_2026-12-10.md, docs/LONG_TERM_ARCHITECTURE.md).

Eleven persistent outlets write about what the league has already made public. The generator never sees the unreleased past, present or future: it is handed a physical
slice of the public journal (everything at or before the horizon) plus, for a game story, that one game's final. It writes immutable items to an append-only archive.
It cannot influence the simulation: nothing here imports the engine, the ledger or the archive of games.
"""

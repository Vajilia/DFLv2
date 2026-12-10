"""Which part of the public journal an item may see (docs/LONG_TERM_ARCHITECTURE.md, "Horizon rule").

Hard gates split a week into three segments: A = Saturday afternoon and night, B = Sunday morning, afternoon and evening, C = Monday night. Games inside one segment
may be in progress together, so a story about game G sees the state at the last hard gate before G's segment plus G's own final, and nothing else from that segment.
A story about a whole segment (a weekly summary) sees the state after the segment's hard gate closes.
"""
from dflsite import journal as J

SEGMENT = {"1satA": "A", "2satN": "A", "3sunM": "B", "4sunA": "B", "5sunE": "B", "6mon": "C"}
BEFORE = {"A": "0pre", "B": "2satN", "C": "5sunE"}      # the last slot of the preceding segment (A's predecessor is the week's league activities)
CLOSE = {"A": "2satN", "B": "5sunE", "C": "6mon"}


def parse(step):
    m = J.STEP_RE.match(J.check_step(step))
    return int(m.group(1)), int(m.group(2)), m.group(3)


def segment_of(step):
    season, week, slot = parse(step)
    if slot not in SEGMENT:
        raise J.JournalError(f"step {step} is not a game step")
    return season, week, SEGMENT[slot]


def horizon_before(game_step):
    season, week, seg = segment_of(game_step)
    return J.step_id(season, week, BEFORE[seg])


def segment_close(game_step):
    season, week, seg = segment_of(game_step)
    return J.step_id(season, week, CLOSE[seg])


def segment_key(game_step):
    season, week, seg = segment_of(game_step)
    return (season, week, seg)

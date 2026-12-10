"""Shared graphical-asset architecture for the viewer (owner decisions of 2026-12-10, section 7). Data and pure functions only: no drawing, no images.

* A club's visual identity lives in a MANIFEST entry. Until the owner approves an identity, the entry is a functional FALLBACK built from the public feed (flat colors, no logo, no
  design). An entry can be marked `approved` only with who approved it and when; `check_manifest` refuses anything else, so an unapproved identity or palette cannot be established by
  accident. The visual boards are references, never data here.
* A player's APPEARANCE (skin tone, hair, build) is a pure function of the league id and the player id. It does not depend on her club, her number or her uniform, so a traded player keeps her
  looks and only the uniform and number change. Appearance uses no hidden rating or trait.
* `render_spec` joins an appearance, a club's uniform template (home or away), a number and, for the Ambassador Bowl, the bowl uniform. Athletes are helmetless.
* `to_screen` fixes the direction of play: the home offense attacks screen-right and the away offense screen-left for the whole game, overtime included, by rotating the recorded play (never by
  changing it). A recording is in the offense-attacks-positive-x frame; the rotation is 180 degrees about the field's centre, which keeps left and right handed-ness.
"""
import hashlib
import re

VERSION = 1
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
NEUTRAL = {"home": {"body": "#E8E8E8", "trim": "#4A4A4A"}, "away": {"body": "#4A4A4A", "trim": "#E8E8E8"}}
ENTRY_KEYS = {"status", "approved_by", "approved_on", "palette", "logo", "uniforms", "field", "bowl_uniform", "decorations", "note"}
UNIFORM_KEYS = {"template", "body", "trim", "number", "helmetless"}
SKIN_TONES, HAIR_STYLES, HAIR_COLORS, BUILDS = 8, 10, 8, ("slim", "average", "sturdy")
MIN_CONTRAST = 3.0                        # between two teams' jersey colors in one game; below it, the visitors wear their alternate


class AssetError(Exception):
    pass


# ---------------------------------------------------------------------------------------------------------------- color helpers
def _rgb(h):
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (1, 3, 5))


def luminance(h):
    def lin(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in _rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def readable_on(body):
    """Black or white, whichever reads better on `body`: used for numbers."""
    return "#000000" if contrast(body, "#000000") >= contrast(body, "#FFFFFF") else "#FFFFFF"


# ---------------------------------------------------------------------------------------------------------------- manifest
def fallback_club(colors, neutral_only=False):
    """A functional placeholder identity from the public feed's colors (or fully neutral). Status 'fallback': never a design, never a logo."""
    for c in colors or ():
        if not HEX.match(c):
            raise AssetError(f"bad color {c!r}")
    if neutral_only or not colors:
        home, away = dict(NEUTRAL["home"]), dict(NEUTRAL["away"])
        palette = [home["body"], home["trim"]]
    else:
        main, second = colors[0], (colors[1] if len(colors) > 1 else readable_on(colors[0]))
        palette = [main, second]
        home = {"body": main, "trim": second}
        away = {"body": "#F2F2F2", "trim": main} if luminance(main) < 0.5 else {"body": "#202020", "trim": main}
    return {"status": "fallback", "palette": palette, "logo": None,
            "uniforms": {side: {"template": "plain", "body": u["body"], "trim": u["trim"], "number": readable_on(u["body"]), "helmetless": True} for side, u in (("home", home), ("away", away))},
            "field": {"template": "plain", "end_zone_text": None}, "bowl_uniform": None, "decorations": []}


def check_manifest(entry):
    """Refuse an entry that has unknown keys, a bad color, or an 'approved' status without who and when."""
    extra = set(entry) - ENTRY_KEYS
    if extra:
        raise AssetError(f"manifest entry has keys outside the schema: {sorted(extra)}")
    if entry.get("status") not in ("fallback", "approved"):
        raise AssetError("status must be 'fallback' or 'approved'")
    if entry["status"] == "approved" and not (entry.get("approved_by") and entry.get("approved_on")):
        raise AssetError("an approved identity must say who approved it and when; none is established without the owner's approval")
    for side in ("home", "away"):
        u = entry["uniforms"][side]
        if set(u) - UNIFORM_KEYS:
            raise AssetError(f"uniform keys outside the schema: {sorted(set(u) - UNIFORM_KEYS)}")
        for k in ("body", "trim", "number"):
            if not HEX.match(u[k]):
                raise AssetError(f"bad color {u[k]!r}")
        if not u.get("helmetless", True):
            raise AssetError("athletes are helmetless")
    return entry


def build_manifest(teams, approved=None, neutral_only=False):
    """{abbr: entry}. `teams`: the feed's team list ({abbr, colors}). `approved`: {abbr: an owner-approved entry}, each checked; every other club gets the fallback."""
    approved = approved or {}
    out = {}
    for t in teams:
        e = approved.get(t["abbr"]) or fallback_club(t.get("colors"), neutral_only)
        out[t["abbr"]] = check_manifest(e)
    return out


# ---------------------------------------------------------------------------------------------------------------- appearance
def _h(*parts):
    return int(hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:16], 16)


def appearance(league_id, player_id):
    """Skin tone, hair style and color, build and a small height scale, all from (league, player) only. Tokens are neutral (`tone_3`), not labels of any kind."""
    n = _h("appearance", league_id, player_id)
    return {"skin": f"tone_{n % SKIN_TONES + 1}", "hair_style": f"style_{(n >> 8) % HAIR_STYLES + 1}", "hair_color": f"hair_{(n >> 16) % HAIR_COLORS + 1}",
            "build": BUILDS[(n >> 24) % len(BUILDS)], "height_scale": round(0.94 + ((n >> 32) % 13) / 100.0, 2)}


def choose_sides(home_entry, away_entry):
    """Which uniform each side wears: home wears its home uniform; the visitors wear theirs unless the two jersey colors would be hard to tell apart, then their alternate."""
    h = home_entry["uniforms"]["home"]
    a = away_entry["uniforms"]["away"]
    if contrast(h["body"], a["body"]) >= MIN_CONTRAST:
        return "home", "away"
    alt = away_entry["uniforms"]["home"]
    return ("home", "home") if contrast(h["body"], alt["body"]) >= MIN_CONTRAST else ("home", "away")


def render_spec(app, club_entry, which, number, bowl=False):
    """What the renderer needs for one athlete: her body (from `app`) and the club's uniform for `which` ('home' or 'away'), her number; in the Ambassador Bowl the bowl uniform when one is approved."""
    if not isinstance(number, int) or not 0 <= number <= 99:
        raise AssetError("a jersey number is 0 to 99")
    u = club_entry["bowl_uniform"] if bowl and club_entry.get("bowl_uniform") else club_entry["uniforms"][which]
    return {"body": dict(app), "uniform": dict(u), "number": number, "helmet": False}


def simplified_sprite(spec):
    """The reduced form for a distant camera: jersey, trim, hair color and number only."""
    return {"jersey": spec["uniform"]["body"], "trim": spec["uniform"]["trim"], "hair": spec["body"]["hair_color"], "number": spec["number"]}


# ---------------------------------------------------------------------------------------------------------------- direction of play
def to_screen(x, y, offense, length=100.0, width=160.0 / 3):
    """Recorded (x, y) in the offense-attacks-positive-x frame -> screen field coordinates with the home offense attacking right. `offense` is 'home' or 'away'. Rotating, not mirroring."""
    if offense == "home":
        return x, y
    if offense == "away":
        return length - x, width - y
    raise AssetError("offense is 'home' or 'away'")

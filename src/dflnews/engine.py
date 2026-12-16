"""The shared story engine. Deterministic: the same slice, overlay, memory and profile always give byte-identical items; wording variety comes from a generator seeded only by
(outlet, item key), so it cannot depend on anything outside the story's own inputs.

Every sentence is a CLAIM with a tag:
  fact         a statement of public record. Carries `src` (where it comes from) and `vals` (the values it quotes, as recomputable from the sources).
  opinion      the outlet's reading of facts it has already stated. Carries `basis` (indices of the fact claims it rests on). Opinions never state new facts.
  speculation  a prediction about what has not happened. Issued only as a `prediction` item, with a resolution later.
Bias (profile `homer`, `lens`, `tone`) changes what is selected, emphasised and how it is read, never a fact. No quotes, motives or events are invented: sentences are built only
from the box scores, records and past items in view.
"""
import hashlib
import random

from dflsite import journal as J
from . import horizon as H

FORMAT = "dfl-narrative-item"
VERSION = 1
MIN_WORDS, MAX_WORDS = 60, 180            # starting points from the owner, checked but never padded to


def rng_for(*key):
    return random.Random(int(hashlib.sha256("|".join(str(k) for k in key).encode()).hexdigest()[:12], 16))


def get(doc, path):
    for part in path.split("."):
        doc = doc[int(part)] if isinstance(doc, list) else doc[part]
    return doc


def fact(text, src, vals, derive=None):
    c = {"tag": "fact", "text": text, "src": src, "vals": vals}
    if derive:
        c["derive"] = derive          # "sum_pairs": the text quotes vals[0]+vals[1] and vals[2]+vals[3]
    return c


def opinion(text, basis):
    return {"tag": "opinion", "text": text, "basis": basis}


def words(claims):
    return sum(len(c["text"].split()) for c in claims)


def ordinal_record(rec):
    w, l, t = rec
    return f"{w}–{l}" + (f"–{t}" if t else "")


# ---------------------------------------------------------------------------------------------------------------- phrasing, by tone
LEAD = {
    "measured": ["{W} defeated {L}, {ws}–{ls}.", "{W} beat {L} {ws}–{ls}."],
    "exuberant": ["{W} took down {L}, {ws}–{ls}!", "{W} came out on top of {L}, {ws}–{ls}!"],
    "dry": ["{W} beat {L}, {ws}–{ls}. The scoreboard agrees.", "{W} won {ws}–{ls}. {L} did not."],
    "stern": ["{W} won, {ws}–{ls}; {L} lost.", "{W} beat {L} {ws}–{ls}."],
    "warm": ["{W} came away with a {ws}–{ls} win over {L}.", "{W} had the better of {L}, {ws}–{ls}."],
}
TIE = {"measured": "{A} and {B} tied, {s}–{s}.", "exuberant": "{A} and {B} could not be separated: {s}–{s}!", "dry": "{A} and {B} tied at {s}. Nobody won.",
       "stern": "{A} and {B} tied, {s}–{s}; neither earned a win.", "warm": "{A} and {B} shared the points, {s}–{s}."}


ROUND_LABEL = {"wild_card": "the wild card round", "divisional": "the divisional round", "conference": "the conference championship", "bowl": "the Ambassador Bowl",
               "coronation": "the Diamond Coronation"}


def club_name(clubs, abbr):
    c = clubs.get(abbr)
    return c["city"] if c else abbr            # the Ambassador Bowl's All-Star sides are not member clubs and are known by their names


def stage_texts(rnd, winner, loser):
    """(what the round was, what it settled) for a postseason game; the second is None when the round settles nothing the record shows (the Bowl)."""
    stage = f"This was {ROUND_LABEL[rnd]}."
    if rnd in ("wild_card", "divisional"):
        return stage, f"{winner} advance; {loser} are eliminated."
    if rnd == "conference":
        return stage, f"{winner} advance to the Diamond Coronation; {loser} are eliminated."
    if rnd == "coronation":
        return stage, f"{winner} are the Diamond Coronation champions."
    return stage, None


# ---------------------------------------------------------------------------------------------------------------- coverage
def significance(reader, box, gid):
    """Reasons the league-wide outlet covers a game; nothing is covered by default (silence is allowed)."""
    why = []
    margin = abs(box["final"]["home"] - box["final"]["away"])
    d = reader.game_row(gid)["data"]
    if 0 < margin <= 3:
        why.append("one-score game")
    if box["final"]["home"] == 0 or box["final"]["away"] == 0:
        why.append("shutout")
    if box["stat_group"] in ("postseason", "bowl"):
        why.append("postseason")
    if box["stat_group"] == "regular":
        season = box["season"]
        for club in (d["home"], d["away"]):
            w, l, t = reader.record(club, season, through_gid=gid)
            if w + l + t >= 4 and l == 0 and t == 0:
                why.append(f"{club} unbeaten")
    return why


def covers(outlet, reader, gid, box):
    d = reader.game_row(gid)["data"]
    teams = (d["home"], d["away"])
    if outlet["scope"] == "league":
        return significance(reader, box, gid) or None
    mine = [t for t in teams if t in outlet["loyal"]]
    return mine or None


# ---------------------------------------------------------------------------------------------------------------- game recap
# What each lens looks at first: the order in which a desk tells the parts of a game. Every desk tells only what the record supports; the lens changes order and emphasis.
LENS_ORDER = {
    "offense": ["lead", "stage", "outcome", "yards", "scorer", "half", "give", "series", "memory", "record_a", "record_b", "opinion"],
    "defense": ["lead", "stage", "outcome", "give", "half", "yards", "scorer", "series", "memory", "record_a", "record_b", "opinion"],
    "history": ["lead", "stage", "outcome", "series", "half", "scorer", "yards", "give", "memory", "record_a", "record_b", "opinion"],
    "balance": ["lead", "stage", "outcome", "half", "scorer", "yards", "give", "series", "memory", "record_a", "record_b", "opinion"],
    "underdog": ["lead", "stage", "outcome", "half", "give", "scorer", "yards", "series", "memory", "record_a", "record_b", "opinion"],
}
DROP_FIRST = ("series", "memory", "scorer", "half")      # what a long story gives up first (never the lead, the records or the desk's reading)


def recap(reader, outlet, gid, memory, clubs):
    """A game story, or None. Sees only the slice (horizon) and the game's own row."""
    box = reader.box(gid)
    why = covers(outlet, reader, gid, box)
    if not why:
        return None
    row = reader.game_row(gid)
    d = row["data"]
    traits, tone = outlet["traits"], outlet["traits"]["tone"]
    rng = rng_for(outlet["id"], gid, "recap")
    home, away = d["home"], d["away"]
    fin = box["final"]
    parts, opinion_of = {}, {}

    if box["tie"]:
        lead = TIE[tone].format(A=club_name(clubs, home), B=club_name(clubs, away), s=fin["home"])
        parts["lead"] = fact(lead, [{"t": "box", "gid": gid, "path": "final.home"}, {"t": "box", "gid": gid, "path": "final.away"}], [fin["home"], fin["away"]])
        wside = lside = None
    else:
        wside, lside = ("home", "away") if box["winner"] == "home" else ("away", "home")
        wc, lc = d[wside], d[lside]
        lead = rng.choice(LEAD[tone]).format(W=club_name(clubs, wc), L=club_name(clubs, lc), ws=fin[wside], ls=fin[lside])
        parts["lead"] = fact(lead, [{"t": "box", "gid": gid, "path": f"final.{wside}"}, {"t": "box", "gid": gid, "path": f"final.{lside}"}], [fin[wside], fin[lside]])
    # the stage of the postseason, and what it settled
    rnd = d.get("round")
    if rnd:
        src = [{"t": "game", "gid": gid, "path": "round"}]
        if wside:
            stage, outcome = stage_texts(rnd, club_name(clubs, d[wside]), club_name(clubs, d[lside]))
        else:
            stage, outcome = stage_texts(rnd, "", "")[0], None
        parts["stage"] = fact(stage, src, [rnd])
        if outcome:
            parts["outcome"] = fact(outcome, src + [{"t": "box", "gid": gid, "path": "winner"}], [rnd, box["winner"]])
    # scoring by half
    sbp = box.get("scoring_by_period")
    if sbp and box["periods"] >= 4 and wside:
        h = {x: sum(sbp[x][:2]) for x in ("home", "away")}
        if h[wside] > h[lside]:
            txt = f"{club_name(clubs, d[wside])} led {h[wside]}\u2013{h[lside]} at halftime."
        elif h[wside] < h[lside]:
            txt = f"{club_name(clubs, d[wside])} trailed {h[lside]}\u2013{h[wside]} at halftime."
        else:
            txt = f"The teams were level at {h[wside]} at halftime."
        parts["half"] = fact(txt, [{"t": "box", "gid": gid, "path": f"scoring_by_period.{wside}"}, {"t": "box", "gid": gid, "path": f"scoring_by_period.{lside}"}], [sbp[wside], sbp[lside]])
    # touchdown scorers
    tds = {}
    for i, p in enumerate(box["scoring_plays"]):
        if p["kind"] == "touchdown" and p.get("player") and p["player"].get("name"):
            key = (p["team"], p["player"]["id"])
            tds.setdefault(key, [p["player"]["name"], p["player"]["pos"], 0, []])
            tds[key][2] += 1
            tds[key][3].append(i)
    if tds:
        (side, _pid), (name, pos, n, idxs) = sorted(tds.items(), key=lambda kv: (-kv[1][2], kv[0][1]))[0]
        txt = f"{name} scored {'a touchdown' if n == 1 else str(n) + ' touchdowns'} for {club_name(clubs, d[side])}."
        parts["scorer"] = fact(txt, [{"t": "box", "gid": gid, "path": f"scoring_plays.{i}.player.name"} for i in idxs], [name] * len(idxs))
    # yards and giveaways
    ts = box["team_stats"]
    yds = {x: ts[x]["pass_yds"] + ts[x]["rush_yds"] for x in ("home", "away")}
    give = {x: ts[x]["ints"] + ts[x]["fumbles_lost"] for x in ("home", "away")}
    if yds["home"] != yds["away"]:
        top = "home" if yds["home"] > yds["away"] else "away"
        low = "away" if top == "home" else "home"
        txt = f"{club_name(clubs, d[top])} out-gained {club_name(clubs, d[low])} {yds[top]} yards to {yds[low]}."
        parts["yards"] = fact(txt, [{"t": "box", "gid": gid, "path": f"team_stats.{x}.{k}"} for x in ("home", "away") for k in ("pass_yds", "rush_yds")],
                              [ts[x][k] for x in ("home", "away") for k in ("pass_yds", "rush_yds")], derive="sum_pairs")
    if give["home"] != give["away"]:
        more = "home" if give["home"] > give["away"] else "away"
        n_more = give[more]
        txt = f"{club_name(clubs, d[more])} gave the ball away {n_more} time{'' if n_more == 1 else 's'} to {give['away' if more == 'home' else 'home']}."
        parts["give"] = fact(txt, [{"t": "box", "gid": gid, "path": f"team_stats.{x}.{k}"} for x in ("home", "away") for k in ("ints", "fumbles_lost")],
                             [ts[x][k] for x in ("home", "away") for k in ("ints", "fumbles_lost")], derive="sum_pairs")
    # records (regular season only; the game itself is in view through the overlay)
    if box["stat_group"] == "regular":
        for tag, club in (("record_a", home), ("record_b", away)):
            if outlet["scope"] != "league" and club not in outlet["loyal"] and traits["homer"] >= 2:
                continue            # a partisan desk gives its own clubs' records and not the visitors'
            rec = reader.record(club, box["season"], through_gid=gid)
            kindword = {"W": "improved to", "L": "fell to", "T": "moved to"}[reader.result(row, club)]
            parts[tag] = fact(f"{club_name(clubs, club)} {kindword} {ordinal_record(rec)}.", [{"t": "record", "club": club, "season": box["season"], "through": gid}], list(rec))
    # history lens: the all-time series
    if traits["lens"] == "history" and box["stat_group"] == "regular":
        a, b, t = reader.series(home, away)
        if a + b + t > 1:
            lead_club, lw, tw = (home, a, b) if a >= b else (away, b, a)
            txt = (f"The all-time series now stands level at {lw}\u2013{tw}." if a == b else f"{club_name(clubs, lead_club)} leads the all-time series {lw}\u2013{tw}.") + (f" ({t} tied.)" if t else "")
            parts["series"] = fact(txt, [{"t": "series", "a": home, "b": away}], [a, b, t])
    # memory (institutional): a call this desk made about one of these clubs and has not yet revisited
    for pred in memory.get("open", []):
        c = pred["subject"].get("club")
        if c in (home, away) and pred["season"] == box["season"] and pred["subject"]["call"] == "above_500" and box["stat_group"] == "regular":
            tail = {"W": "the win keeps that call alive.", "L": "a call this result makes harder.", "T": "a call this result leaves open."}[reader.result(row, c)]
            parts["memory"] = {"tag": "fact", "text": f"This desk has {club_name(clubs, c)} finishing above .500; {tail}", "src": [{"t": "item", "id": pred["id"]}], "vals": [pred["id"]]}
            break
    # the outlet's reading (opinion): only when it has a side (exactly one of the two clubs is its own) or the game was a draw; no filler otherwise
    loyal_sides = [x for x in ("home", "away") if d[x] in outlet["loyal"]]
    loyal_side = loyal_sides[0] if len(loyal_sides) == 1 else None
    basis = "yards" if (traits["lens"] in ("offense", "balance") and "yards" in parts) else ("give" if "give" in parts else ("yards" if "yards" in parts else None))
    if traits["lens"] == "defense" and "give" in parts:
        basis = "give"
    if wside and loyal_side and basis:
        if loyal_side == wside:
            txt = rng.choice({"measured": ["That is the kind of result this side can build on.", "A sound day's work."], "exuberant": ["This is what the fans came to see!", "A statement win."],
                              "dry": ["It will do.", "No complaints from this desk."], "stern": ["The margin is welcome; the standard has not changed.", "Satisfactory."],
                              "warm": ["A game to feel good about.", "Plenty to be proud of."]}[tone])
        else:
            txt = rng.choice({"measured": ["There is work to do before the next one.", "The numbers explain this one."], "exuberant": ["Shake it off: there is more season to play.", "One bad day, nothing more."],
                              "dry": ["The numbers will not make pleasant reading.", "Moving on."], "stern": ["This was not acceptable.", "Too many things went wrong."],
                              "warm": ["It stings, but there is a lot of season left.", "A tough one to swallow."]}[tone])
            if traits["homer"] >= 3 and "yards" in parts and yds[lside] >= yds[wside]:
                txt, basis = "A result that flatters the winner more than it describes the game.", "yards"
        parts["opinion"], opinion_of["opinion"] = {"tag": "opinion", "text": txt, "basis": []}, [basis]
    elif not wside:
        parts["opinion"], opinion_of["opinion"] = {"tag": "opinion", "text": "A draw that settles nothing.", "basis": []}, ["lead"]
    # assemble in the desk's order, then give up the least essential parts if the story is long; never pad
    keys = [k for k in LENS_ORDER[traits["lens"]] if k in parts]
    while words([parts[k] for k in keys]) > MAX_WORDS:
        drop = next((k for k in DROP_FIRST if k in keys), None)
        if drop is None:
            break
        keys.remove(drop)
    claims = [parts[k] for k in keys]
    for k, want in opinion_of.items():
        if k in keys:
            parts[k]["basis"] = [keys.index(w) for w in want if w in keys]
    claims = _reindex_basis(claims)
    return item(outlet, "recap", row["season"], row["step"], H.horizon_before(row["step"]), {"gid": gid, "why": why if outlet["scope"] == "league" else [], "clubs": [home, away]},
                headline_for(outlet, box, d, wside, clubs), claims)


def _reindex_basis(claims):
    """After a claim is dropped the basis indices of opinions must still point at the same fact; keep only those that remain valid."""
    for c in claims:
        if c["tag"] == "opinion":
            c["basis"] = [b for b in c["basis"] if 0 <= b < len(claims) and claims[b]["tag"] == "fact"]
    return claims


def headline_for(outlet, box, d, wside, clubs):
    if not wside:
        return f"{club_name(clubs, d['home'])} and {club_name(clubs, d['away'])} tie, {box['final']['home']}–{box['final']['away']}"
    lside = "away" if wside == "home" else "home"
    return f"{club_name(clubs, d[wside])} {box['final'][wside]}, {club_name(clubs, d[lside])} {box['final'][lside]}"


def item(outlet, kind, season, step, horizon, subject, headline, claims):
    week = H.parse(step)[1]
    return {"format": FORMAT, "format_version": VERSION, "outlet": outlet["id"], "kind": kind, "season": season, "week": week, "step": step, "horizon": horizon, "subject": subject,
            "headline": headline, "claims": claims, "text": " ".join(c["text"] for c in claims), "words": words(claims)}


# ---------------------------------------------------------------------------------------------------------------- weekly (segment) story, predictions, resolutions
def week_games_in_view(reader, season, week):
    return [r for r in reader.week_games(season, week) if r["data"]["stat_group"] == "regular" or r["data"].get("round")]


def weekly(reader, outlet, season, week, seg, memory, clubs):
    """A summary of the week, written when the week's last hard gate has closed (`seg` is that last segment), so it may see every game of the week. May return a weekly item
    and prediction items. A desk with nothing of its own to report that week writes nothing."""
    close = J.step_id(season, week, H.CLOSE[seg])
    games = week_games_in_view(reader, season, week)
    mine = games if outlet["scope"] == "league" else [r for r in games if {r["data"]["home"], r["data"]["away"]} & set(outlet["loyal"])]
    if not mine:
        return []
    traits, tone = outlet["traits"], outlet["traits"]["tone"]
    post = [r for r in mine if r["data"].get("round")]
    if post:
        return postseason_weekly(outlet, season, week, close, post, clubs)
    claims = []
    if season not in memory.get("weekly_seasons", []) and memory.get("last_resolution"):
        last = memory["last_resolution"]
        cc = last["subject"]["club"]
        claims.append({"tag": "fact", "text": f"In season {last['season']}, this desk's call on {club_name(clubs, cc)} was {'right' if last['subject']['right'] else 'wrong'}.", "src": [{"t": "item", "id": last["id"]}],
                       "vals": [last["id"]]})
    if outlet["scope"] == "division":
        shown = sorted(mine, key=lambda r: (r["step"], r["data"]["gid"]))
    else:
        shown = sorted(mine, key=lambda r: (-abs(r["data"]["final"]["home"] - r["data"]["final"]["away"]) if outlet["scope"] == "league" else 0, r["data"]["gid"]))[:3]
        if outlet["scope"] == "league":
            shown = sorted(mine, key=lambda r: (abs(r["data"]["final"]["home"] - r["data"]["final"]["away"]), r["data"]["gid"]))[:1]
    for r in shown:
        d, fin = r["data"], r["data"]["final"]
        verb = "closest game of the week: " if outlet["scope"] == "league" else ""
        txt = f"{verb}{club_name(clubs, d['away'])} {fin['away']}, {club_name(clubs, d['home'])} {fin['home']}.".capitalize() if verb else f"{club_name(clubs, d['away'])} {fin['away']}, {club_name(clubs, d['home'])} {fin['home']}."
        claims.append(fact(txt, [{"t": "box", "gid": d["gid"], "path": f"final.{s}"} for s in ("away", "home")], [fin["away"], fin["home"]]))
    if outlet["scope"] == "division":
        order = reader.standing(outlet["loyal"], season)
        lead = order[0]
        rec = reader.record(lead, season)
        if sum(rec) >= 2:
            phr = {"measured": "{c} lead the division at {r}.", "exuberant": "{c} sit atop the division at {r}!", "dry": "{c} lead the division at {r}.", "stern": "{c} lead at {r}; the rest are behind.",
                   "warm": "{c} are out front in the division at {r}."}[tone]
            claims.append(fact(phr.format(c=club_name(clubs, lead), r=ordinal_record(rec)), [{"t": "record", "club": lead, "season": season, "through": None}], list(rec)))
            if [c for c in order[1:] if reader.record(c, season) == rec] and traits["lens"] in ("underdog", "balance"):
                claims.append(opinion("The race is tighter than the table's order suggests.", [len(claims) - 1]))
    out = []
    if claims:
        out.append(item(outlet, "weekly", season, close, close, {"week": week}, f"Week {week}: the {outlet['key'] or 'league'} in review", claims))
    out += predictions(reader, outlet, season, week, seg, close, memory, clubs)
    return out


def postseason_weekly(outlet, season, week, close, games, clubs):
    """The postseason week in review: each game of the week the desk covers, with its round and what it settled; no standings and no calls (a postseason week has neither)."""
    claims = []
    for r in sorted(games, key=lambda r: r["data"]["gid"]):
        d, rnd = r["data"], r["data"]["round"]
        fin = d["final"]
        if fin["home"] == fin["away"]:
            continue
        w, l = ("home", "away") if fin["home"] > fin["away"] else ("away", "home")
        _stage, outcome = stage_texts(rnd, club_name(clubs, d[w]), club_name(clubs, d[l]))
        txt = f"In {ROUND_LABEL[rnd]}, {club_name(clubs, d[w])} beat {club_name(clubs, d[l])} {fin[w]}\u2013{fin[l]}." + (f" {outcome}" if outcome else "")
        claims.append(fact(txt, [{"t": "game", "gid": d["gid"], "path": "round"}] + [{"t": "box", "gid": d["gid"], "path": f"final.{s}"} for s in (w, l)], [rnd, fin[w], fin[l]]))
    if not claims:
        return []
    names = sorted({ROUND_LABEL[r["data"]["round"]] for r in games})
    return [item(outlet, "weekly", season, close, close, {"week": week}, f"Week {week}: {' and '.join(names)} in review", claims)]


def predictions(reader, outlet, season, week, seg, close, memory, clubs):
    """Division desks call each of their own clubs once a season (above .500 or not). Timing depends on the profile's boldness. Conference and league desks make no calls yet."""
    traits = outlet["traits"]
    min_games = 6 - traits["boldness"]
    made = {(club) for (s, club) in memory.get("made", []) if s == season}
    out = []
    if outlet["scope"] == "division":
        for club in outlet["loyal"]:
            if club in made:
                continue
            w, l, t = reader.record(club, season)
            n = w + l + t
            if n < min_games:
                continue
            kind, run = reader.streak(club, season)
            score = (w + 0.5 * t) / n + 0.04 * traits["homer"]
            if traits["boldness"] >= 2 and run >= 2:
                score += 0.05 if kind == "W" else -0.05 if kind == "L" else 0
            above = score > 0.5
            text = f"{club_name(clubs, club)} will finish the regular season above .500." if above else f"{club_name(clubs, club)} will not finish the regular season above .500."
            claims = [fact(f"{club_name(clubs, club)} are {ordinal_record((w, l, t))} through {n} games.", [{"t": "record", "club": club, "season": season, "through": None}], [w, l, t]),
                      {"tag": "speculation", "text": text, "basis": [0]}]
            out.append(item(outlet, "prediction", season, close, close, {"club": club, "call": "above_500" if above else "at_or_below_500", "games_played": n}, text.rstrip("."), claims))
    return out


def resolutions(reader, outlet, season, close_step, memory, clubs):
    """At the season's close: how this desk's open calls for the season came out, said in its own voice (it may have been wrong)."""
    tone = outlet["traits"]["tone"]
    out = []
    for pred in memory.get("open", []):
        if pred["season"] != season:
            continue
        club, call = pred["subject"]["club"], pred["subject"]["call"]
        w, l, t = reader.record(club, season)
        n = w + l + t
        above = (w + 0.5 * t) / n > 0.5 if n else False
        right = above == (call == "above_500")
        said = "above .500" if call == "above_500" else "at or below .500"
        verdict = {"measured": ("The call was right." if right else "The call was wrong."), "exuberant": ("Called it!" if right else "Missed that one, and owning it."),
                   "dry": ("As predicted." if right else "That prediction did not age well."), "stern": ("The call stands." if right else "The call was in error."),
                   "warm": ("Glad to have been right." if right else "Not our best call.")}[tone]
        claims = [{"tag": "fact", "text": f"This desk called {club_name(clubs, club)} to finish {said} (week {pred['week']}).", "src": [{"t": "item", "id": pred["id"]}], "vals": [pred["id"]]},
                  fact(f"{club_name(clubs, club)} finished {ordinal_record((w, l, t))}.", [{"t": "record", "club": club, "season": season, "through": None}], [w, l, t]),
                  opinion(verdict, [1])]
        out.append(item(outlet, "resolution", season, close_step, close_step, {"prediction": pred["id"], "club": club, "right": right}, f"{club_name(clubs, club)}: the call, revisited ({'right' if right else 'wrong'})", claims))
    return out


# ---------------------------------------------------------------------------------------------------------------- trades (personnel)
def _people(reader, pids):
    """'Name', 'Name and Name', 'Name, Name and Name' (a name that was withheld becomes 'an unnamed player'); returns (text, names)."""
    names = []
    for pid in pids:
        ident = reader.identity(pid)
        names.append(ident["name"] if ident and ident["name"] else "an unnamed player")
    if not names:
        return "no players", []
    if len(names) == 1:
        return names[0], names
    return ", ".join(names[:-1]) + " and " + names[-1], names


def trades(reader, outlet, season, week, memory, clubs):
    """One factual story per trade the desk covers: a division desk covers every trade of its own clubs; a conference desk those between clubs of different divisions; the league desk
    trades of four or more players. Stories hold only what the transaction record holds (players, clubs); no valuations, no motives."""
    step = J.step_id(season, week, "0pre")
    tone = outlet["traits"]["tone"]
    out = []
    for r in reader.trades(season, week):
        d = r["data"]
        a, b = d["club"], d["to_club"]
        ga, gb = d["gives"]["club"], d["gives"]["to_club"]
        n = len(ga) + len(gb)
        if not n:
            continue                    # nothing about players was recorded for this trade, so there is nothing to say
        if outlet["scope"] == "division":
            if not ({a, b} & set(outlet["loyal"])):
                continue
        elif outlet["scope"] == "conference":
            ca, cb = clubs.get(a), clubs.get(b)
            if not ({a, b} & set(outlet["loyal"])) or (ca and cb and ca["division"] == cb["division"]):
                continue
        elif n < 4:
            continue
        verb = {"measured": "traded", "exuberant": "shipped", "dry": "dealt", "stern": "traded", "warm": "sent"}[tone]
        if ga:      # (giver, receiver, their players, the other side's players) with the club that sent players first
            first, second, pf, ps, side1, side2 = a, b, ga, gb, "club", "to_club"
        else:
            first, second, pf, ps, side1, side2 = b, a, gb, ga, "to_club", "club"
        t1, _ = _people(reader, pf)
        claims = [fact(f"{club_name(clubs, first)} {verb} {t1} to {club_name(clubs, second)}.", [{"t": "tx", "event": d["event"], "side": side1}], [list(pf)])]
        if ps:
            t2, _ = _people(reader, ps)
            claims.append(fact(f"{club_name(clubs, second)} sent {t2} to {club_name(clubs, first)}.", [{"t": "tx", "event": d["event"], "side": side2}], [list(ps)]))
            if len(pf) != len(ps):
                more = first if len(pf) > len(ps) else second
                claims.append(fact(f"{club_name(clubs, more)} sent out {max(len(pf), len(ps))} players and took back {min(len(pf), len(ps))}.",
                                   [{"t": "tx", "event": d["event"], "side": side1}, {"t": "tx", "event": d["event"], "side": side2}], [list(pf), list(ps)], derive="counts"))
        else:
            claims.append(fact(f"{club_name(clubs, second)} sent no players in return.", [{"t": "tx", "event": d["event"], "side": side2}], [list(ps)]))
        out.append(item(outlet, "trade", season, step, step, {"event": d["event"], "clubs": [a, b]}, f"{club_name(clubs, a)} and {club_name(clubs, b)} make a trade", claims))
    return out


# ---------------------------------------------------------------------------------------------------------------- honors (year close)
def honors(reader, outlet, season, close_step, memory, clubs):
    """Stories about the honors that became public at step `close_step` (Tour rings at the Ambassador Bowl's close, the Tiara at the year's close). League desk: every honor. Division
    and conference desks: honors that went to their own clubs."""
    out = []
    for r in reader.awards():
        if r["season"] != season or r["step"] != close_step or r["data"]["award"] not in ("tour_ring", "tiara"):
            continue
        d = r["data"]
        everyone = d["recipients"]
        recs = [p for p in everyone if p["club"] is not None]      # a real league records some recipients with no club (not under contract at the time); they belong to no club desk
        none_n = len(everyone) - len(recs)
        by_club = {}
        for p in recs:
            by_club.setdefault(p["club"], []).append(p)
        src = [{"t": "award", "step": r["step"], "award": d["award"], "year": d["year"]}]
        if outlet["scope"] == "league":
            mine = sorted(by_club)
        else:
            mine = sorted(c for c in by_club if c in outlet["loyal"])
        if not mine and not (outlet["scope"] == "league" and none_n):
            continue
        title = "Tiara" if d["award"] == "tiara" else "Ambassador Tour ring"
        claims = []
        if outlet["scope"] == "league":
            if not mine:
                pass
            elif d["award"] == "tiara":
                claims.append(fact(f"The {d['year']} Tiara went to {club_name(clubs, mine[0])}: {len(recs)} recipients." if len(by_club) == 1 else f"The {d['year']} Tiara went to {len(recs)} recipients from {len(by_club)} clubs.",
                                   src, [len(recs), len(by_club)]))
            else:
                claims.append(fact(f"The {d['year']} Ambassador Tour rings went to {len(recs)} recipients from {len(by_club)} clubs.", src, [len(recs), len(by_club)]))
            if none_n:
                claims.append(fact(f"{none_n} of the {len(everyone)} {d['year']} {title} recipients had no club on record.", src, [None, none_n]))
        else:
            for c in mine:
                ps = sorted(by_club[c], key=lambda p: (p.get("id") is None, p.get("id") or 0, p.get("name") or ""))      # players first; staff entries carry a role and no id
                nm = [p["name"] for p in ps[:3] if p.get("name")]
                tail = f", including {', '.join(nm)}" if nm else ""
                claims.append(fact(f"{len(ps)} {club_name(clubs, c)} recipient{'s' if len(ps) != 1 else ''} received the {d['year']} {title}{tail}.", src, [c, len(ps)]))
        out.append(item(outlet, "honors", season, r["step"], r["step"], {"award": d["award"], "year": d["year"]}, f"The {d['year']} {title}", claims))
    return out

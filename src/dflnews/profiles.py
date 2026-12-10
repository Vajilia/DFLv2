"""The eleven outlets: 8 divisional (each loyal to its six clubs), 2 conference (loyal to 24 clubs each) and 1 league-wide (loyal to the league's prestige, history and
significance). One shared engine; eleven persistent editorial profiles, not eleven agents.

Names are PLACEHOLDERS (`name_status: placeholder`) for the owner to choose. The editorial traits below are a first proposal for the owner's review (narrative philosophy
is an owner decision); they change emphasis, interpretation, prediction boldness and tone, never facts.
"""
import csv
import os

LENSES = ("offense", "defense", "history", "balance", "underdog")
TONES = ("measured", "exuberant", "dry", "stern", "warm")

# lens: what the outlet looks at first. tone: how it sounds. homer 0-3: how strongly it frames events from its own clubs' side. boldness 0-3: how far its predictions stray from the pace.
TRAITS = {
    "div-atlantic": dict(lens="defense", tone="stern", homer=2, boldness=1),
    "div-central": dict(lens="balance", tone="measured", homer=1, boldness=1),
    "div-great-lakes": dict(lens="defense", tone="dry", homer=3, boldness=0),
    "div-midland": dict(lens="underdog", tone="warm", homer=2, boldness=2),
    "div-northwest": dict(lens="offense", tone="exuberant", homer=3, boldness=3),
    "div-southeast": dict(lens="offense", tone="warm", homer=2, boldness=2),
    "div-southern": dict(lens="history", tone="measured", homer=1, boldness=0),
    "div-southwest": dict(lens="underdog", tone="exuberant", homer=3, boldness=2),
    "conf-eastern": dict(lens="balance", tone="dry", homer=1, boldness=1),
    "conf-western": dict(lens="offense", tone="stern", homer=1, boldness=3),
    "league": dict(lens="history", tone="stern", homer=0, boldness=1),
}


def slug(s):
    return s.lower().replace(" ", "-")


def load_clubs(data_dir):
    """{abbr: {city, name, conference, division}} for the league's member clubs (data/season1/TEAMS.csv)."""
    out = {}
    with open(os.path.join(data_dir, "TEAMS.csv"), newline="") as f:
        for r in csv.DictReader(f):
            if r["is_league_member"].lower() == "true":
                out[r["abbr"]] = {"city": r["team_city"], "name": r["team_name"], "conference": r["conference"], "division": r["division"]}
    return out


def outlets(clubs):
    """The eleven outlets, in a fixed order: divisions by name, conferences by name, then the league."""
    out = []
    for d in sorted({c["division"] for c in clubs.values()}):
        oid = "div-" + slug(d)
        out.append({"id": oid, "scope": "division", "key": d, "name": f"{d} Division Report", "loyal": sorted(a for a, c in clubs.items() if c["division"] == d)})
    for c in sorted({c["conference"] for c in clubs.values()}):
        oid = "conf-" + slug(c)
        out.append({"id": oid, "scope": "conference", "key": c, "name": f"{c} Conference Report", "loyal": sorted(a for a, v in clubs.items() if v["conference"] == c)})
    out.append({"id": "league", "scope": "league", "key": None, "name": "League Report", "loyal": []})
    for o in out:
        o["name_status"] = "placeholder"
        o["traits"] = TRAITS[o["id"]]
    return out

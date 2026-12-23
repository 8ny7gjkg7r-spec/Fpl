#!/usr/bin/env python3
"""FPL Edge: builds a fresh Fantasy Premier League report and opens it.
Run:  python3 fpl_edge.py [TEAM_ID] [LEAGUE_ID]
"""
import json, sys, webbrowser
from datetime import datetime
from html import escape
from pathlib import Path
from urllib.request import Request, urlopen

API = "https://fantasy.premierleague.com/api/"
POS = {1: "Goalkeepers", 2: "Defenders", 3: "Midfielders", 4: "Forwards"}

def get(path):
    req = Request(API + path, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(req, timeout=30) as r:
        return json.load(r)

def num(x):
    return float(x or 0)

def table(head, rows):
    h = "".join(f"<th>{escape(c)}</th>" for c in head)
    b = "".join("<tr>" + "".join(f"<td>{escape(str(c))}</td>" for c in r) + "</tr>" for r in rows)
    return f"<div class='s'><table><tr>{h}</tr>{b}</table></div>"

data = get("bootstrap-static/")
upcoming = next((e for e in data["events"] if e["is_next"]), None)
if not upcoming:
    sys.exit("No upcoming gameweek found.")
gw = upcoming["id"]
teams = {t["id"]: t["short_name"] for t in data["teams"]}

# Fixtures for the next 5 gameweeks: (gameweek, opponent, difficulty 1-5)
runs = {t: [] for t in teams}
for f in get("fixtures/?future=1"):
    if f["event"] and gw <= f["event"] < gw + 5:
        h, a = f["team_h"], f["team_a"]
        runs[h].append((f["event"], teams[a] + " (H)", f["team_h_difficulty"]))
        runs[a].append((f["event"], teams[h] + " (A)", f["team_a_difficulty"]))

def opponent(p):
    return ", ".join(o for e, o, _ in runs[p["team"]] if e == gw) or "Blank"

def score(p):
    """Our rating: FPL's own forecast, recent form, underlying stats, fixtures."""
    games = runs[p["team"]]
    if not any(e == gw for e, _, _ in games):
        return 0
    ease = sum(6 - d for _, _, d in games) / 5
    s = (0.4 * num(p["ep_next"]) + 0.3 * num(p["form"]) + 0.2 * num(p["points_per_game"])
         + 2 * num(p.get("expected_goal_involvements_per_90")) + 0.4 * ease)
    chance = p["chance_of_playing_next_round"]
    if chance is None:
        chance = 100 if p["status"] == "a" else 0
    return s * chance / 100

players = {p["id"]: p for p in data["elements"] if p["element_type"] in POS}
regulars = [p for p in players.values() if p["minutes"] >= 45 * (gw - 1)]
ranked = sorted(regulars, key=score, reverse=True)

def rows(ps):
    return [(p["web_name"], teams[p["team"]], f"£{p['now_cost']/10:.1f}m", p["form"],
             p["selected_by_percent"] + "%", opponent(p), f"{score(p):.1f}") for p in ps]

HEAD = ["Player", "Club", "Price", "Form", "Owned", "Next", "Rating"]
out = []

def section(title, body):
    out.append(f"<h2>{escape(title)}</h2>{body}")

section("Captain shortlist", table(HEAD, rows(ranked[:5])))
section("Differentials (under 10% owned)",
        table(HEAD, rows([p for p in ranked if num(p["selected_by_percent"]) < 10][:8])))
for k, name in POS.items():
    section("Top " + name.lower(), table(HEAD, rows([p for p in ranked if p["element_type"] == k][:6])))

# Interesting facts
def best(key):
    return max(players.values(), key=lambda p: num(p.get(key)))

facts = []
for key, text in [("total_points", "has the most points: {}"),
                  ("transfers_in_event", "is the most bought this week: {} transfers in"),
                  ("transfers_out_event", "is the most sold this week: {} transfers out"),
                  ("bonus", "has the most bonus points: {}"),
                  ("expected_goal_involvements", "has the highest expected goal involvement: {}")]:
    p = best(key)
    facts.append(p["web_name"] + " " + text.format(p.get(key)))
section("Interesting facts", "<ul>" + "".join(f"<li>{escape(f)}</li>" for f in facts) + "</ul>")

flagged = sorted((p for p in players.values() if p["status"] != "a" and num(p["selected_by_percent"]) >= 3),
                 key=lambda p: -num(p["selected_by_percent"]))
section("Injury and suspension watch",
        table(["Player", "Club", "News"], [(p["web_name"], teams[p["team"]], p["news"]) for p in flagged[:15]]))

# You against your closest rival
def squad(entry):
    picks = get(f"entry/{entry}/event/{gw - 1}/picks/")["picks"]
    return {x["element"] for x in picks if x["element"] in players}

if len(sys.argv) > 2:
    try:
        me, league = int(sys.argv[1]), sys.argv[2]
        table_ = get(f"leagues-classic/{league}/standings/")["standings"]["results"]
        rival = next(r for r in table_ if r["entry"] != me)
        mine, theirs = squad(me), squad(rival["entry"])
        by_score = lambda ids: sorted((players[i] for i in ids), key=score, reverse=True)
        body = ""
        mine_row = next((r for r in table_ if r["entry"] == me), None)
        if mine_row:
            gap = rival["total"] - mine_row["total"]
            body += f"<p>Gap to {escape(rival['entry_name'])}: {gap} points</p>"
        body += "<h3>Their players you don’t have</h3>" + table(HEAD, rows(by_score(theirs - mine)))
        body += "<h3>Your players they don’t have</h3>" + table(HEAD, rows(by_score(mine - theirs)))
        body += "<h3>Weakest in your squad</h3>" + table(HEAD, rows(by_score(mine)[::-1][:4]))
        section("You v " + rival["player_name"], body)
        out.insert(0, out.pop())
    except Exception as e:
        section("Rival comparison unavailable", f"<p>Check your IDs. ({escape(str(e))})</p>")

deadline = datetime.fromisoformat(upcoming["deadline_time"].replace("Z", "+00:00")).astimezone()
CSS = """:root{--bg:#fff;--fg:#1d0b24;--line:#ddd;--pop:#37003c}
@media(prefers-color-scheme:dark){:root{--bg:#170a1c;--fg:#f4ecf6;--line:#43304a;--pop:#5fffa0}}
body{background:var(--bg);color:var(--fg);font:15px system-ui,sans-serif;max-width:760px;margin:auto;padding:16px}
h1,h2{color:var(--pop)}.s{overflow-x:auto}table{border-collapse:collapse;width:100%}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);white-space:nowrap}"""
page = (f"<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width'>"
        f"<title>FPL Edge GW{gw}</title><style>{CSS}</style><h1>Gameweek {gw}</h1>"
        f"<p>Deadline {deadline:%A %d %B, %H:%M}. Built {datetime.now():%d %B %H:%M}.</p>" + "".join(out))
report = Path(__file__).with_name("fpl_report.html")
report.write_text(page, encoding="utf-8")
webbrowser.open(report.resolve().as_uri())
print("Saved", report)

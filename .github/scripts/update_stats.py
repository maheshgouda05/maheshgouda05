"""Build resilient, accessible SVG cards from public GitHub profile data.

Only the public profile and public repositories are queried. The optional
snapshot argument makes it possible to test and seed the cards offline.
"""
import argparse
import collections
import datetime as dt
import html
import json
import os
from pathlib import Path
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

BG, TITLE, TEXT, GOLD, SOFT = "#0D1117", "#F85D7F", "#C9D1D9", "#F8D866", "#8B949E"
COLORS = {"Python": "#3572A5", "TypeScript": "#3178C6", "JavaScript": "#f1e05a",
          "Jupyter Notebook": "#DA5B0B", "HTML": "#e34c26", "CSS": "#563d7c",
          "Java": "#b07219", "C": "#555555", "Shell": "#89e051"}
OUT = Path("assets/stats")


def esc(value):
    return html.escape(str(value), quote=True)


def tx(x, y, value, size=14, color=TEXT, weight=400, anchor="start"):
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
            f'font-weight="{weight}" text-anchor="{anchor}">{esc(value)}</text>')


def box(x, y, w, h, color, radius=4):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" fill="{color}"/>'


def svg(w, h, title, items):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}" role="img" aria-label="{esc(title)}">'
            f'<title>{esc(title)}</title><g font-family="Segoe UI,Ubuntu,Arial,sans-serif">'
            + box(0, 0, w, h, BG, 15) + "".join(items) + "</g></svg>\n")


def api(path, token):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "profile-stats"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request("https://api.github.com" + path, headers=headers)
    with urllib.request.urlopen(req, timeout=35) as response:
        return json.load(response)


def graphql(login, token):
    if not token:
        raise RuntimeError("A GitHub Actions token is required for GraphQL.")
    query = """query($login: String!) {
      user(login: $login) { contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks { contributionDays { date contributionCount } }
          }
        }
      }
    }"""
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": {"login": login}}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                 "User-Agent": "profile-stats"},
    )
    with urllib.request.urlopen(req, timeout=35) as response:
        data = json.load(response)
    if data.get("errors"):
        raise RuntimeError("GitHub GraphQL could not return the contribution calendar")
    return data["data"]["user"]["contributionsCollection"]["contributionCalendar"]


def fetch_snapshot(login, token):
    login = urllib.parse.quote(login, safe="")
    user = api(f"/users/{login}", token)
    public_repos = []
    for page in range(1, 31):
        repos = api(f"/users/{login}/repos?type=owner&per_page=100&page={page}", token)
        public_repos.extend(r for r in repos if not r.get("private") and r.get("visibility", "public") == "public")
        if len(repos) < 100:
            break
    lang_counts = collections.Counter(r["language"] for r in public_repos if r.get("language") and not r.get("fork"))
    calendar = graphql(login, token)
    days = sorted((d["date"], d["contributionCount"]) for w in calendar["weeks"] for d in w["contributionDays"])
    return {"login": login, "public_repos": user["public_repos"],
            "stars": sum(r.get("stargazers_count", 0) for r in public_repos),
            "followers": user["followers"], "following": user["following"],
            "contributions": calendar["totalContributions"], "languages": dict(lang_counts),
            "days": days[-32:]}


def stats(data):
    rows = [("Total stars earned", data["stars"]), ("Public repositories", data["public_repos"]),
            ("Contributions (last year)", data["contributions"]),
            ("Followers", data["followers"]), ("Following", data["following"])]
    items = [tx(20, 28, "Mahesh's GitHub Stats", 19, TITLE, 700)]
    for i, (label, value) in enumerate(rows):
        y = 59 + i * 26
        items += [tx(20, y, "◆", 12, GOLD, 600), tx(40, y, label, 13),
                  tx(340, y, value, 15, TEXT, 700, "end")]
    return svg(360, 190, "Mahesh's GitHub Stats", items)


def languages(data):
    langs = sorted(data["languages"].items(), key=lambda p: (-p[1], p[0]))[:8]
    total = sum(data["languages"].values())
    items = [tx(20, 29, "Most Used Languages", 19, TITLE, 700),
             tx(20, 49, "Primary language by public non-fork repository", 10, SOFT)]
    if not total:
        return svg(400, 100, "Most Used Languages", items+[tx(20, 76, "No language data available", 13)])
    x = 20
    for lang, n in langs:
        w = n / total * 360
        items.append(box(round(x, 2), 62, round(w, 2), 9, COLORS.get(lang, GOLD), 2))
        x += w
    for i, (lang, n) in enumerate(langs):
        column, row = i % 2, i // 2
        x, y = 20 + 190 * column, 97 + 23 * row
        items += [f'<circle cx="{x+5}" cy="{y-4}" r="5" fill="{COLORS.get(lang,GOLD)}"/>',
                  tx(x+15, y, lang, 11), tx(x+170, y, f"{n/total:.1%}", 11, TEXT, 600, "end")]
    return svg(400, max(120, 109+23*((len(langs)+1)//2-1)), "Most Used Languages", items)


def activity(data):
    days = data["days"][-32:]
    w, h = 820, 250
    items = [tx(w/2, 25, "My Contribution Graph", 21, TITLE, 700, "middle")]
    if not days:
        return svg(w,h,"My Contribution Graph",items+[tx(w/2,120,"Contribution history unavailable",14,SOFT,400,"middle")])
    x0, x1, y0, y1 = 42, 794, 48, 205
    values = [int(v) for _,v in days]
    maxval = max(4, ((max(values)+3)//4)*4)
    for j in range(5):
        y = y1-(y1-y0)*j/4
        items += [f'<path d="M{x0} {y}H{x1}" stroke="#253041" stroke-width="1"/>',
                  tx(x0-8, y+4, int(maxval*j/4), 10, SOFT, 400, "end")]
    points = [(x0+(x1-x0)*i/max(1,len(days)-1), y1-(y1-y0)*v/maxval) for i,v in enumerate(values)]
    plot = " ".join(f"{x:.2f},{y:.2f}" for x,y in points)
    items += [f'<polygon points="{x0},{y1} {plot} {x1},{y1}" fill="{TITLE}" fill-opacity=".18"/>',
              f'<polyline points="{plot}" fill="none" stroke="{GOLD}" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"/>']
    for i, ((x,y), (date,v)) in enumerate(zip(points,days)):
        items.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="2.7" fill="#FFFFFF"><title>{esc(date)}: {v} contributions</title></circle>')
        if i%7==0 or i==len(days)-1:
            items.append(tx(x, 224, dt.date.fromisoformat(date).strftime("%d %b"), 10, SOFT, 400, "middle"))
    return svg(w,h,"My Contribution Graph — recent days",items)


def trophies(data):
    tiles = [("Contributions",data["contributions"]), ("Repositories",data["public_repos"]),
             ("Stars Earned",data["stars"]), ("Followers",data["followers"]),
             ("Languages",len(data["languages"])), ("Following",data["following"]),
             ("Active Days",sum(v>0 for _,v in data["days"])),
             ("Recent Activity",sum(v for _,v in data["days"]))]
    items = []
    for i,(name,value) in enumerate(tiles):
        x, y = 14+(i%4)*194, 10+(i//4)*98
        items += [f'<rect x="{x}" y="{y}" width="184" height="90" rx="10" fill="#111827" stroke="#283042"/>',
                  tx(x+92, y+25, "★", 22, GOLD, 700, "middle"),
                  tx(x+92, y+49, value, 23, TITLE, 700, "middle"),
                  tx(x+92, y+76, name, 13, TEXT, 600, "middle")]
    return svg(800, 208, "GitHub profile achievements",items)


def build(data):
    OUT.mkdir(parents=True, exist_ok=True)
    outputs = {"github-stats.svg": stats(data), "top-languages.svg": languages(data),
               "activity-graph.svg": activity(data), "trophies.svg": trophies(data)}
    for name, value in outputs.items():
        ET.fromstring(value)
        path = OUT / name
        if not path.exists() or path.read_text() != value:
            path.write_text(value)
        print(f"Verified {path}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--snapshot", type=Path, help="Use an offline public-data snapshot")
    p.add_argument("--user", default=os.getenv("PROFILE_USER", "maheshgouda05"))
    args = p.parse_args()
    data = json.loads(args.snapshot.read_text()) if args.snapshot else fetch_snapshot(args.user, os.getenv("GITHUB_TOKEN"))
    build(data)


if __name__ == "__main__":
    main()

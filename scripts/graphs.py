"""Builds cards/graphs.svg (weekly pulse + language donut) from real GitHub data.
Runs hourly in GitHub Actions. Without a token it draws an empty 'waiting' card."""
import json, os, pathlib, urllib.request
from theme import *

USER = "DevUmeshh"
OUT = pathlib.Path(__file__).resolve().parent.parent / "cards" / "graphs.svg"
SKIP = {"HTML", "CSS", "Jupyter Notebook"}  # markup and notebook bytes drown out real code

QUERY = """query($u:String!){user(login:$u){
 contributionsCollection{contributionCalendar{weeks{contributionDays{contributionCount}}}}
 repositories(first:100,ownerAffiliations:OWNER,isFork:false,privacy:PUBLIC){nodes{
  languages(first:10){edges{size node{name}}}}}}}"""

def fetch(token):
    req = urllib.request.Request("https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"u": USER}}).encode(),
        headers={"Authorization": f"bearer {token}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        res = json.load(r)
    if res.get("errors"):
        raise SystemExit(res["errors"])
    user = res["data"]["user"]
    weeks = [sum(d["contributionCount"] for d in w["contributionDays"])
             for w in user["contributionsCollection"]["contributionCalendar"]["weeks"]]
    langs = {}
    for repo in user["repositories"]["nodes"]:
        for e in repo["languages"]["edges"]:
            name = e["node"]["name"]
            if name not in SKIP:
                langs[name] = langs.get(name, 0) + e["size"]
    return weeks, langs

def build(weeks, langs):
    live = bool(weeks)
    b = ['<style>.draw{stroke-dasharray:1;animation:d 3s ease-out}@keyframes d{from{stroke-dashoffset:1}}'
         '.dot{animation:p 1.6s ease-in-out infinite}@keyframes p{50%{opacity:.25}}</style>',
         f'<defs><linearGradient id="f" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="{LIME}" stop-opacity=".35"/>'
         f'<stop offset="1" stop-color="{LIME}" stop-opacity="0"/></linearGradient></defs>',
         text("WEEKLY PULSE", 40, 48, 16, CREAM, MONO, 700), text("CODE LANGUAGES", 660, 48, 16, CREAM, MONO, 700),
         f'<path d="M620 36V284" stroke="{LINE}" stroke-width="2"/>']

    # pulse: smooth weekly line
    vals = weeks[-52:] if live else [0] * 52
    top = max(vals) or 1
    pts = [(40 + i * 540 / max(len(vals) - 1, 1), 250 - 150 * v / top) for i, v in enumerate(vals)]
    d = f"M{pts[0][0]:.1f} {pts[0][1]:.1f}"
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        m = (x0 + x1) / 2
        d += f"C{m:.1f} {y0:.1f} {m:.1f} {y1:.1f} {x1:.1f} {y1:.1f}"
    for y in (100, 175, 250):
        b.append(f'<path d="M40 {y}H580" stroke="{LINE}" stroke-dasharray="2 6"/>')
    b.append(f'<path d="{d}L580 250L40 250Z" fill="url(#f)"/>')
    b.append(f'<path class="draw" pathLength="1" d="{d}" fill="none" stroke="{LIME}" stroke-width="3" stroke-linejoin="round"/>')
    if live:
        i = vals.index(max(vals))
        x, y = pts[i]
        b.append(f'<circle class="dot" cx="{x:.1f}" cy="{y:.1f}" r="7" fill="{ORANGE}"/>')
        anchor = "end" if x > 500 else "start" if x < 120 else "middle"
        b.append(text(f"peak {max(vals)}", f"{x:.1f}", f"{y-14:.1f}", 14, ORANGE, MONO, 700, f'text-anchor="{anchor}"'))
    b.append(text("weekly contributions, last 12 months" if live else "waiting for first sync", 40, 280, 14, MUTED, MONO))

    # languages: donut
    total = sum(langs.values())
    items = sorted(langs.items(), key=lambda kv: -kv[1])
    if len(items) > 5:
        items = items[:4] + [("Other", sum(v for _, v in items[4:]))]
    cx, cy = 732, 182
    b.append(f'<circle cx="{cx}" cy="{cy}" r="62" fill="none" stroke="{LINE}" stroke-width="24"/>')
    start, C = 0, 2 * 3.14159265 * 62 / 100
    for i, ((name, size), col) in enumerate(zip(items, [LIME, ORANGE, CREAM, "#7fa82a", MUTED])):
        pct = 100 * size / total
        b.append(f'<circle cx="{cx}" cy="{cy}" r="62" fill="none" stroke="{col}" stroke-width="24" '
                 f'stroke-dasharray="{max(pct-.8, .4)*C:.2f} 999" stroke-dashoffset="{-start*C:.2f}" transform="rotate(-90 {cx} {cy})"/>')
        start += pct
        y = 124 + i * 30
        b.append(f'<rect x="824" y="{y-11}" width="11" height="11" fill="{col}"/>')
        b.append(text(name, 844, y, 14, CREAM, MONO))
        b.append(text("<1%" if pct < 1 else f"{pct:.0f}%", 964, y, 14, MUTED, MONO, extra='text-anchor="end"'))
    OUT.write_text(card(1000, 310, "".join(b), f"Weekly activity and top languages of {USER}"))

if __name__ == "__main__":
    token = os.environ.get("GITHUB_TOKEN")
    build(*fetch(token)) if token else build([], {})

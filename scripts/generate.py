#!/usr/bin/env python3
"""
Builds every visual card in /assets as a self-contained SVG (no third-party
image services). Run daily by .github/workflows/refresh.yml.

Data sources
  * GitHub contributions : GraphQL (needs GITHUB_TOKEN) -> falls back to public page
  * GitHub languages     : REST  (bytes of code)        -> falls back to repo counts
  * LeetCode             : public GraphQL
If a source fails, the last good copy in data/cache.json is used.
"""
import datetime as dt
import html
import json
import os
import re
import textwrap
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS, DATA = ROOT / "assets", ROOT / "data"
ASSETS.mkdir(exist_ok=True)
DATA.mkdir(exist_ok=True)

GH_USER = os.environ.get("GH_USER", "DevUmeshh")
LC_USER = os.environ.get("LC_USER", "DevUmeshh")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
NOW = dt.datetime.now(dt.timezone.utc)

# ───────────────────────── palette ─────────────────────────
TEXT, MUTED = "#EAF0FF", "#8D99C2"
LINE, LINE2 = "#1B2650", "#2A3A70"
AMBER, MINT, CORAL, SKY, VIOLET = "#FFB74D", "#5CF2C4", "#FF7A7A", "#6AB7FF", "#B69CFF"
SERIF = "Georgia, 'Iowan Old Style', 'Times New Roman', serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"
SANS = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
HEAT = ["#141D40", "#17475A", "#1F7F78", "#3FD1A5", "#B8FFE6"]


def esc(s):
    return html.escape(str(s), quote=True)


# ───────────────────────── fetching ─────────────────────────
def http(url, data=None, headers=None, timeout=25):
    h = {"User-Agent": "Mozilla/5.0 (profile-readme-generator)"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def cal_graphql():
    q = """query($u:String!,$from:DateTime!,$to:DateTime!){user(login:$u){
      contributionsCollection(from:$from,to:$to){contributionCalendar{weeks{
      contributionDays{date contributionCount}}}}}}"""
    end = NOW.date()
    start = end - dt.timedelta(days=364)
    body = json.dumps({"query": q, "variables": {
        "u": GH_USER, "from": f"{start}T00:00:00Z", "to": f"{end}T23:59:59Z"}}).encode()
    out = json.loads(http("https://api.github.com/graphql", body, {
        "Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}))
    weeks = out["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    return [[d["date"], d["contributionCount"]] for w in weeks for d in w["contributionDays"]]


def cal_scrape():
    page = http(f"https://github.com/users/{GH_USER}/contributions")
    days = re.findall(r'data-date="(\d{4}-\d\d-\d\d)"\s+id="([^"]+)"', page)
    tips = {i: t for i, t in re.findall(r'<tool-tip[^>]*\bfor="([^"]+)"[^>]*>([^<]*)', page)}
    res = []
    for date, cid in days:
        m = re.match(r"\s*(\d+)\s+contribution", tips.get(cid, ""))
        res.append([date, int(m.group(1)) if m else 0])
    if not res:
        raise RuntimeError("calendar markup not recognised")
    return res


def get_calendar():
    days = None
    if TOKEN:
        try:
            days = cal_graphql()
        except Exception as e:
            print("graphql calendar failed:", e)
    if days is None:
        days = cal_scrape()
    days = sorted({d: c for d, c in days}.items())
    last = max(d for d, _ in days)
    days = [[d, c] for d, c in days if d <= min(last, str(NOW.date()))]
    return days[-371:]


def get_langs():
    hdr = {"Accept": "application/vnd.github+json"}
    if TOKEN:
        hdr["Authorization"] = f"Bearer {TOKEN}"
    try:
        repos = json.loads(http(f"https://api.github.com/users/{GH_USER}/repos?per_page=100&type=owner", headers=hdr))
        if not isinstance(repos, list):
            raise RuntimeError(repos)
        tot = {}
        for r in repos:
            if r["fork"]:
                continue
            for k, v in json.loads(http(r["languages_url"], headers=hdr)).items():
                tot[k] = tot.get(k, 0) + v
        if tot:
            return {"unit": "share of code written (bytes)", "items": tot}
    except Exception as e:
        print("rest languages failed:", e)
    page = http(f"https://github.com/{GH_USER}?tab=repositories")
    tot = {}
    for k in re.findall(r'itemprop="programmingLanguage">([^<]+)<', page):
        tot[k.strip()] = tot.get(k.strip(), 0) + 1
    if not tot:
        raise RuntimeError("no languages found")
    return {"unit": "share of public repositories", "items": tot}


def get_leetcode():
    q = """query u($username:String!){allQuestionsCount{difficulty count}
      matchedUser(username:$username){profile{ranking}
      submitStatsGlobal{acSubmissionNum{difficulty count}}}
      userContestRanking(username:$username){rating attendedContestsCount topPercentage}}"""
    body = json.dumps({"query": q, "variables": {"username": LC_USER}}).encode()
    d = json.loads(http("https://leetcode.com/graphql", body, {
        "Content-Type": "application/json", "Referer": f"https://leetcode.com/u/{LC_USER}/"}))["data"]
    if not d.get("matchedUser"):
        raise RuntimeError("leetcode user not found")
    solved = {x["difficulty"]: x["count"] for x in d["matchedUser"]["submitStatsGlobal"]["acSubmissionNum"]}
    total = {x["difficulty"]: x["count"] for x in d["allQuestionsCount"]}
    return {"solved": solved, "total": total,
            "ranking": d["matchedUser"]["profile"]["ranking"],
            "contest": d.get("userContestRanking")}


cache_file = DATA / "cache.json"
cache = json.loads(cache_file.read_text()) if cache_file.exists() else {}
for key, fn in (("calendar", get_calendar), ("langs", get_langs), ("leetcode", get_leetcode)):
    try:
        cache[key] = fn()
        print("ok  :", key)
    except Exception as e:
        print("FAIL:", key, "->", e, "(using cache)" if key in cache else "(no cache yet)")
cache["synced"] = NOW.strftime("%Y-%m-%d")
cache_file.write_text(json.dumps(cache, indent=1))
SYNC = NOW.strftime("%d %b %Y").upper()

# ───────────────────────── svg helpers ─────────────────────────
BASE_CSS = f"""
.serif{{font-family:{SERIF}}} .mono{{font-family:{MONO}}} .sans{{font-family:{SANS}}}
.pulse{{animation:pl 2.2s ease-in-out infinite}}
@keyframes pl{{0%,100%{{opacity:1}}50%{{opacity:.25}}}}
"""


def frame(w, h, body, title, css="", defs=""):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{esc(title)}">
<title>{esc(title)}</title>
<defs>
<pattern id="grid" width="28" height="28" patternUnits="userSpaceOnUse"><path d="M28 0H0V28" fill="none" stroke="{LINE}" stroke-width="1"/></pattern>
<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0E1736"/><stop offset="1" stop-color="#080C1A"/></linearGradient>
<clipPath id="r"><rect width="{w}" height="{h}" rx="20"/></clipPath>
{defs}
</defs>
<style>{BASE_CSS}{css}</style>
<g clip-path="url(#r)">
<rect width="{w}" height="{h}" fill="url(#bg)"/>
<rect width="{w}" height="{h}" fill="url(#grid)" opacity=".5"/>
{body}
</g>
<rect x=".5" y=".5" width="{w-1}" height="{h-1}" rx="20" fill="none" stroke="{LINE2}"/>
</svg>"""


def head(num, section, title, italic, right=""):
    r = (f'<text class="mono" x="790" y="50" text-anchor="end" font-size="12.5" letter-spacing="1.8" fill="{MUTED}">{esc(right)}</text>'
         if right else "")
    return (f'<text class="mono" x="40" y="50" font-size="12.5" letter-spacing="2.6" fill="{AMBER}">{num} / {section}</text>'
            f'<text class="serif" x="40" y="90" font-size="33" fill="{TEXT}">{esc(title)} '
            f'<tspan font-style="italic" fill="{MINT}">{esc(italic)}</tspan></text>{r}')


def chips(items, x, y, maxw, color, fs=13.5, h=28, cw=7.2, pad=30):
    out, cx, cy = [], x, y
    for t in items:
        w = len(t) * cw * fs / 12 + pad * fs / 12
        if cx + w > x + maxw:
            cx, cy = x, cy + h + 8
        out.append(f'<rect x="{cx:.1f}" y="{cy}" width="{w:.1f}" height="{h}" rx="{h/2}" fill="#0B1330" stroke="{LINE2}"/>'
                   f'<circle cx="{cx + h/2:.1f}" cy="{cy + h/2}" r="3" fill="{color}"/>'
                   f'<text class="mono" x="{cx + h/2 + 9:.1f}" y="{cy + h/2 + fs*0.34:.1f}" font-size="{fs}" fill="{TEXT}">{esc(t)}</text>')
        cx += w + 8
    return "".join(out), cy + h


def write(name, svg):
    (ASSETS / name).write_text(svg, encoding="utf-8")
    print("wrote", name)


# ───────────────────────── 00 hero ─────────────────────────
def hero():
    W, H = 830, 350
    px, py, pw, ph = 532, 34, 258, 282
    nodes = [("CloudFront", "edge"), ("API Gateway", "rest"), ("Lambda", "compute"), ("Bedrock", "gen-ai"), ("DynamoDB", "store")]
    nx, nw, nh, y0, gap = px + 22, 134, 30, py + 62, 40
    cx = nx + nw / 2
    ytop, ybot = y0 + nh / 2, y0 + gap * 4 + nh / 2
    d = []
    d.append(f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="16" fill="#0A1130" fill-opacity=".85" stroke="{LINE2}"/>')
    for i, c in enumerate((CORAL, AMBER, MINT)):
        d.append(f'<circle cx="{px + 22 + i*16}" cy="{py + 24}" r="4.5" fill="{c}"/>')
    d.append(f'<text class="mono" x="{px + pw - 18}" y="{py + 28}" text-anchor="end" font-size="12" letter-spacing="1.4" fill="{MUTED}">request.flow</text>')
    d.append(f'<line x1="{px}" y1="{py + 44}" x2="{px + pw}" y2="{py + 44}" stroke="{LINE}"/>')
    d.append(f'<line x1="{cx}" y1="{ytop}" x2="{cx}" y2="{ybot}" stroke="{LINE2}" stroke-width="2"/>')
    d.append(f'<line class="flow" x1="{cx}" y1="{ytop}" x2="{cx}" y2="{ybot}" stroke="{MINT}" stroke-width="2" stroke-dasharray="3 9"/>')
    d.append(f'<circle r="5" fill="{AMBER}"><animateMotion dur="4.5s" repeatCount="indefinite" path="M{cx} {ytop} L{cx} {ybot}"/></circle>')
    for i, (n, l) in enumerate(nodes):
        y = y0 + gap * i
        d.append(f'<rect class="node" style="animation-delay:{i*1.125}s" x="{nx}" y="{y}" width="{nw}" height="{nh}" rx="9" fill="#0C1636" stroke="{LINE2}"/>'
                 f'<text class="mono" x="{cx}" y="{y + 19.5}" text-anchor="middle" font-size="14" fill="{TEXT}">{n}</text>'
                 f'<text class="mono" x="{nx + nw + 12}" y="{y + 19}" font-size="12" letter-spacing="1.4" fill="{MUTED}">{l}</text>')
    d.append(f'<text class="mono" x="{px + 22}" y="{py + ph - 14}" font-size="12" fill="{MUTED}">RCAgen · serverless on AWS</text>')
    css = f"""
.flow{{animation:dash 1.2s linear infinite}} @keyframes dash{{to{{stroke-dashoffset:-24}}}}
.node{{animation:glow 4.5s ease-in-out infinite}}
@keyframes glow{{0%{{stroke:{MINT};fill:#0F2A3C}}14%,100%{{stroke:{LINE2};fill:#0C1636}}}}
"""
    chip_w = 430
    body = f"""
<circle class="pulse" cx="44" cy="46" r="4" fill="{MINT}"/>
<text class="mono" x="58" y="50" font-size="12.5" letter-spacing="2.4" fill="{MUTED}">FINAL-YEAR · AI &amp; DS · JIT NASHIK · 2027</text>
<text class="serif" x="36" y="144" font-size="88" fill="{TEXT}" letter-spacing="-2">Umesh</text>
<text class="serif" x="36" y="228" font-size="88" font-style="italic" fill="{AMBER}" letter-spacing="-2">Jadhav</text>
<text class="sans" x="40" y="266" font-size="19" fill="{TEXT}">Cloud-native software engineer.</text>
<text class="mono" x="40" y="290" font-size="13.5" letter-spacing="1" fill="{MUTED}">AWS · DevOps · Full-stack · DSA in C++</text>
<rect x="40" y="302" width="{chip_w}" height="28" rx="14" fill="#0B1330" stroke="{AMBER}" stroke-opacity=".5"/>
<circle class="pulse" cx="58" cy="316" r="4" fill="{AMBER}"/>
<text class="mono" x="72" y="320" font-size="12.5" letter-spacing="1.4" fill="{AMBER}">OPEN TO SDE &amp; CLOUD · INTERN &amp; FULL-TIME</text>
{''.join(d)}"""
    write("hero.svg", frame(W, H, body, "Umesh Jadhav, cloud-native software engineer", css))



# ───────────────────────── 00 about ─────────────────────────
def about():
    W, H = 830, 362
    px, py, pw = 478, 34, 312
    rows = [("LOCATION", "Nashik, India"), ("EDUCATION", "B.E. AI & DS · 2027"), ("FOCUS", "AWS · DevOps · DSA"),
            ("COMMUNITY", "GDG Nashik"), ("CERTIFIED", "AWS Cloud · DSA C++"), ("LANGUAGES", "EN · HI · MR")]
    d = [f'<rect x="{px}" y="{py}" width="{pw}" height="{H - 68}" rx="16" fill="#0A1130" fill-opacity=".85" stroke="{LINE2}"/>',
         f'<text class="mono" x="{px+22}" y="{py+34}" font-size="12" letter-spacing="1.6" fill="{MUTED}">profile.json</text>',
         f'<line x1="{px}" y1="{py+52}" x2="{px+pw}" y2="{py+52}" stroke="{LINE}"/>']
    for i, (k, v) in enumerate(rows):
        y = py + 90 + i * 36
        d.append(f'<circle cx="{px+26}" cy="{y-5}" r="3" fill="{[MINT, AMBER, SKY, VIOLET, CORAL, MINT][i]}"/>'
                 f'<text class="mono" x="{px+40}" y="{y}" font-size="11.5" letter-spacing="1.4" fill="{MUTED}">{k}</text>'
                 f'<text class="mono" x="{px+148}" y="{y}" font-size="13" fill="{TEXT}">{esc(v)}</text>')
    left = (f'<text class="mono" x="40" y="50" font-size="12.5" letter-spacing="2.6" fill="{AMBER}">00 / ABOUT</text>'
            f'<text class="serif" x="40" y="126" font-size="33" fill="{TEXT}">I turn half-formed ideas</text>'
            f'<text class="serif" x="40" y="168" font-size="33" fill="{TEXT}">into things that</text>'
            f'<text class="serif" x="40" y="210" font-size="33" font-style="italic" fill="{MINT}">run in production.</text>')
    para = ["Final-year B.E. student in AI & Data Science", "(SPPU). I build on AWS, automate with Linux", "and CI/CD, ship full-stack apps, and sharpen", "problem solving with DSA in C++."]
    for i, ln in enumerate(para):
        left += f'<text class="sans" x="40" y="{250 + i*22}" font-size="14.5" fill="{MUTED}">{esc(ln)}</text>'
    write("about.svg", frame(W, H, left + "".join(d), "About Umesh Jadhav"))

# ───────────────────────── 01 stack ─────────────────────────
def stack():
    rows = [
        ("01", "LANGUAGES", MINT, ["C++", "Python", "JavaScript", "SQL"]),
        ("02", "FRONTEND", SKY, ["HTML5", "CSS3", "React.js", "Tailwind CSS"]),
        ("03", "BACKEND & DATA", AMBER, ["Node.js", "Express", "MySQL", "MongoDB"]),
        ("04", "CLOUD & DEPLOY", VIOLET, ["EC2", "S3", "IAM", "CloudFront", "API Gateway", "Lambda", "DynamoDB", "Bedrock", "CloudFormation", "Vercel"]),
        ("05", "DEVOPS & TOOLS", CORAL, ["Linux", "Bash", "Git & GitHub", "CI/CD", "Docker", "Terraform", "VS Code"]),
    ]
    y, parts = 128, []
    for num, label, col, items in rows:
        c, bottom = chips(items, 250, y, 540, col)
        parts.append(f'<text class="mono" x="40" y="{y + 18}" font-size="12.5" letter-spacing="2" fill="{col}">{num}</text>'
                     f'<text class="mono" x="68" y="{y + 18}" font-size="12.5" letter-spacing="2" fill="{MUTED}">{esc(label)}</text>{c}')
        y = bottom + 18
        if num != rows[-1][0]:
            parts.append(f'<line x1="40" y1="{y - 9}" x2="790" y2="{y - 9}" stroke="{LINE}"/>')
    H = y + 6
    body = head("01", "STACK", "The stack,", "layer by layer", "WHERE EACH TOOL SITS") + "".join(parts)
    write("stack.svg", frame(830, H, body, "Tech stack grouped by layer"))


# ───────────────────────── 02 projects ─────────────────────────
PROJECTS = [
    ("01", "LIVE · HACKATHON", "JalRakshya", "Groundwater monitoring & decision support",
     "Full-stack dashboards with maps, charts, water-health scoring, smart alerts and future level prediction.",
     ["React", "Node.js", "Express", "MongoDB", "Chart.js", "Maps API"], MINT),
    ("02", "SERVERLESS · AWS", "RCAgen", "Automated root-cause analysis for AWS failures",
     "Submit an incident, get a structured RCA report generated with Amazon Bedrock. Fully serverless.",
     ["CloudFront", "S3", "API GW", "Lambda", "Bedrock", "DynamoDB"], AMBER),
    ("03", "TERRAFORM · AI", "IaC Sentinel", "AI-assisted infrastructure drift detection",
     "Watches Terraform-managed infrastructure for drift and keeps every remediation human-approved.",
     ["Terraform", "AI", "Monitoring"], VIOLET),
]


def projects():
    cw, gapx, top = 242, 12, 124
    cards, maxb = [], 0
    for i, (num, tag, name, sub, desc, stk, col) in enumerate(PROJECTS):
        x = 40 + i * (cw + gapx)
        y = top + 24
        t = [f'<text class="mono" x="{x+18}" y="{y}" font-size="12" letter-spacing="1.6" fill="{col}">{num} · {tag}</text>']
        y += 44
        t.append(f'<text class="serif" x="{x+18}" y="{y}" font-size="30" fill="{TEXT}">{esc(name)}</text>')
        y += 26
        for ln in textwrap.wrap(sub, 24):
            t.append(f'<text class="sans" x="{x+18}" y="{y}" font-size="15" font-weight="600" fill="{TEXT}">{esc(ln)}</text>')
            y += 20
        y += 6
        for ln in textwrap.wrap(desc, 29):
            t.append(f'<text class="sans" x="{x+18}" y="{y}" font-size="14" fill="{MUTED}">{esc(ln)}</text>')
            y += 18
        cards.append((x, col, t, y + 6, stk))
        maxb = max(maxb, y + 6)
    out, bottom = [], 0
    for x, col, t, _, stk in cards:
        c, b = chips(stk, x + 18, maxb, cw - 30, col, fs=12, h=24, cw=7.2, pad=26)
        bottom = max(bottom, b)
        out.append((x, col, t, c))
    H = bottom + 40
    body = head("02", "PROJECTS", "Selected", "builds", "END TO END")
    for x, col, t, c in out:
        body += (f'<rect x="{x}" y="{top}" width="{cw}" height="{H - top - 24}" rx="16" fill="#0A1130" fill-opacity=".85" stroke="{LINE2}"/>'
                 f'<rect x="{x}" y="{top}" width="{cw}" height="3" rx="1.5" fill="{col}"/>' + "".join(t) + c)
    write("projects.svg", frame(830, H, body, "Selected projects: JalRakshya, RCAgen, IaC Sentinel"))


# ───────────────────────── 03 journey ─────────────────────────
def journey():
    items = [
        ("2024", ["B.E. begins"], "AI & DS · SPPU", MUTED),
        ("AUG–OCT 2025", ["AWS DevOps", "Engineer"], "Sumago Infotech", MINT),
        ("JAN–FEB 2026", ["DevOps (AWS)", "Intern"], "Arrow Technologies", MINT),
        ("MAR 2026 →", ["RCAgen +", "JalRakshya"], "Bedrock · React", AMBER),
        ("2026", ["TE Topper"], "CGPA 9.86 · 3rd year", AMBER),
        ("2027", ["Graduation"], "AI & Data Science", VIOLET),
    ]
    axis, x0, step = 236, 84, 132
    xs = [x0 + i * step for i in range(len(items))]
    nowx = (xs[4] + xs[5]) / 2 + 6
    d = [f'<line x1="{x0-34}" y1="{axis}" x2="{xs[-1]+34}" y2="{axis}" stroke="{LINE2}" stroke-width="2"/>',
         f'<line class="prog" x1="{x0-34}" y1="{axis}" x2="{nowx}" y2="{axis}" stroke="{MINT}" stroke-width="3" stroke-dasharray="{nowx-x0+34}" stroke-dashoffset="{nowx-x0+34}"/>']
    for i, (date, title, sub, col) in enumerate(items):
        x, up = xs[i], i % 2 == 0
        bh = 24 + len(title) * 21 + 10
        top = (axis - 42 - bh) if up else axis + 44
        stem = (axis - 40, axis) if up else (axis, axis + 40)
        d.append(f'<line x1="{x}" y1="{stem[0]}" x2="{x}" y2="{stem[1]}" stroke="{LINE2}"/>')
        d.append(f'<circle cx="{x}" cy="{axis}" r="7" fill="#080C1A" stroke="{col}" stroke-width="2.5"/>')
        d.append(f'<text class="mono" x="{x}" y="{top + 12}" text-anchor="middle" font-size="12" letter-spacing="1.4" fill="{col}">{esc(date)}</text>')
        ty = top + 36
        for ln in title:
            d.append(f'<text class="serif" x="{x}" y="{ty}" text-anchor="middle" font-size="18" fill="{TEXT}">{esc(ln)}</text>')
            ty += 21
        d.append(f'<text class="mono" x="{x}" y="{ty - 3}" text-anchor="middle" font-size="12" fill="{MUTED}">{esc(sub)}</text>')
    d.append(f'<rect x="{nowx-23}" y="{axis-30}" width="46" height="18" rx="9" fill="{AMBER}"/>'
             f'<text class="mono" x="{nowx}" y="{axis-17.5}" text-anchor="middle" font-size="12" font-weight="700" letter-spacing="1.5" fill="#1A1203">NOW</text>'
             f'<circle class="pulse" cx="{nowx}" cy="{axis}" r="5" fill="{AMBER}"/>')
    css = ".prog{animation:draw 2.6s ease-out .3s forwards} @keyframes draw{to{stroke-dashoffset:0}}"
    body = head("03", "JOURNEY", "The path,", "so far", "EDUCATION · EXPERIENCE · BUILDS") + "".join(d)
    write("journey.svg", frame(830, 384, body, "Timeline of education, internships and projects", css))


# ───────────────────────── 04 contributions ─────────────────────────
def level_fn(days):
    mx = max([c for _, c in days] or [1]) or 1

    def lv(c):
        if c == 0:
            return 0
        r = c / mx
        return 1 if r <= .25 else 2 if r <= .5 else 3 if r <= .75 else 4
    return lv, mx


def contributions(days):
    lv, mx = level_fn(days)
    first = dt.date.fromisoformat(days[0][0])
    first_sun = first - dt.timedelta(days=(first.weekday() + 1) % 7)
    cell, step, ox, oy = 11, 14, 44, 118
    cells, months, seen = [], [], set()
    best = max(days, key=lambda x: x[1])
    for ds, c in days:
        d = dt.date.fromisoformat(ds)
        col, row = (d - first_sun).days // 7, (d.weekday() + 1) % 7
        x, y = ox + col * step, oy + row * step
        fill = HEAT[lv(c)]
        extra = f' stroke="{AMBER}" stroke-width="1.6"' if ds == best[0] and c > 0 else ""
        cells.append(f'<rect class="c" style="animation-delay:{col*18}ms" x="{x}" y="{y}" width="{cell}" height="{cell}" rx="2.6" fill="{fill}"{extra}><title>{c} on {ds}</title></rect>')
        if d.day <= 7 and row == 0 and d.month not in seen:
            seen.add(d.month)
            months.append(f'<text class="mono" x="{x}" y="{oy-10}" font-size="12" fill="{MUTED}">{d.strftime("%b").upper()}</text>')
    for r, n in ((1, "MON"), (3, "WED"), (5, "FRI")):
        months.append(f'<text class="mono" x="{ox-8}" y="{oy + r*step + 9}" text-anchor="end" font-size="10.5" fill="{MUTED}">{n}</text>')
    ly = oy + 7 * step + 22
    legend = f'<text class="mono" x="40" y="{ly+9}" font-size="12" letter-spacing="1" fill="{MUTED}">LESS</text>'
    for i, c in enumerate(HEAT):
        legend += f'<rect x="{80 + i*16}" y="{ly}" width="11" height="11" rx="2.6" fill="{c}"/>'
    legend += (f'<text class="mono" x="{80 + 5*16 + 6}" y="{ly+9}" font-size="12" letter-spacing="1" fill="{MUTED}">MORE</text>'
               f'<rect x="{80 + 5*16 + 56}" y="{ly}" width="11" height="11" rx="2.6" fill="none" stroke="{AMBER}" stroke-width="1.6"/>'
               f'<text class="mono" x="{80 + 5*16 + 74}" y="{ly+9}" font-size="12" letter-spacing="1" fill="{MUTED}">BUSIEST DAY · {best[1]}</text>')
    H = ly + 40
    css = ".c{animation:fi .5s ease-out both} @keyframes fi{from{opacity:0}to{opacity:1}}"
    body = head("04", "CONTRIBUTIONS", "Commits,", "in flight", f"REFRESHED DAILY · {SYNC}") + "".join(months) + "".join(cells) + legend
    write("contributions.svg", frame(830, H, body, "GitHub contribution heatmap, last 12 months", css))


# ───────────────────────── 05 activity numbers ─────────────────────────
def activity(days):
    counts = {d: c for d, c in days}
    last = dt.date.fromisoformat(days[-1][0])
    window = [(d, c) for d, c in days][-365:]
    total = sum(c for _, c in window)
    cur, d = 0, last
    if counts.get(str(d), 0) == 0:
        d -= dt.timedelta(days=1)
    while counts.get(str(d), 0) > 0:
        cur += 1
        d -= dt.timedelta(days=1)
    longest = run = 0
    for _, c in window:
        run = run + 1 if c > 0 else 0
        longest = max(longest, run)
    active = sum(1 for _, c in window if c > 0)
    best = max(window, key=lambda x: x[1])
    bdate = dt.date.fromisoformat(best[0]).strftime("%d %b %Y").upper()
    mon = {}
    for ds, c in window:
        dd = dt.date.fromisoformat(ds)
        mon[(dd.year, dd.month)] = mon.get((dd.year, dd.month), 0) + c
    keys = []
    for k in range(11, -1, -1):
        idx = last.year * 12 + last.month - 1 - k
        keys.append((idx // 12, idx % 12 + 1))
    vals = [mon.get(k, 0) for k in keys]
    mv = max(vals) or 1
    bars = []
    for i, (k, v) in enumerate(zip(keys, vals)):
        h = max(3, 72 * v / mv)
        x = 44 + i * 40
        hot = v == max(vals) and v > 0
        bars.append(f'<rect class="b" style="animation-delay:{i*60}ms" x="{x}" y="{302-h:.1f}" width="26" height="{h:.1f}" rx="5" fill="{AMBER if hot else "#1F7F78"}"/>'
                    f'<text class="mono" x="{x+13}" y="320" text-anchor="middle" font-size="11.5" fill="{MUTED}">{dt.date(k[0], k[1], 1).strftime("%b").upper()}</text>')
        if hot:
            bars.append(f'<text class="mono" x="{x+13}" y="{302-h-8:.1f}" text-anchor="middle" font-size="12.5" font-weight="700" fill="{AMBER}">{v}</text>')

    def metric(y, big, label):
        return (f'<line x1="570" y1="{y-42}" x2="790" y2="{y-42}" stroke="{LINE}"/>'
                f'<text class="serif" x="570" y="{y}" font-size="38" fill="{TEXT}">{big}</text>'
                f'<text class="mono" x="570" y="{y+20}" font-size="12" letter-spacing="1.2" fill="{MUTED}">{label}</text>')
    m = (metric(158, f'{cur} <tspan font-style="italic" fill="{MINT}" font-size="26">{"day" if cur == 1 else "days"}</tspan>', f"STREAK · BEST {longest}")
         + metric(232, f'{active} <tspan fill="{MUTED}" font-size="26">/ {len(window)}</tspan>', "DAYS WITH A COMMIT")
         + metric(306, f'{best[1]} <tspan font-style="italic" fill="{AMBER}" font-size="26">in a day</tspan>', f"BEST DAY · {bdate}"))
    css = ".b{transform-box:fill-box;transform-origin:bottom;animation:gr .7s ease-out both} @keyframes gr{from{transform:scaleY(0)}to{transform:scaleY(1)}}"
    body = (head("05", "ACTIVITY", "Twelve months,", "in numbers", "LAST 365 DAYS")
            + f'<text class="serif" x="38" y="196" font-size="84" fill="{TEXT}" letter-spacing="-2">{total}</text>'
            + f'<text class="mono" x="40" y="222" font-size="12.5" letter-spacing="1.6" fill="{MUTED}">CONTRIBUTIONS ON GITHUB</text>'
            + "".join(bars) + m)
    write("activity.svg", frame(830, 344, body, f"{total} contributions in the last 12 months", css))


# ───────────────────────── 06 languages ─────────────────────────
LANG_COL = {"Python": SKY, "JavaScript": "#FFD166", "TypeScript": "#4F8CFF", "C++": "#FF7AA8", "C": "#B0B8D8",
            "HTML": "#FF9A62", "CSS": VIOLET, "Shell": MINT, "Java": CORAL, "Jupyter Notebook": "#F4A261", "Dockerfile": "#5AA9FF"}
EXTRA = [MINT, AMBER, CORAL, SKY, VIOLET, "#FF7AA8", "#FFD166"]


def languages(info):
    h = head("06", "LANGUAGES", "Languages,", "by weight", (info or {}).get("unit", "").upper())
    items = sorted((info or {}).get("items", {}).items(), key=lambda x: -x[1])
    if not items:
        write("languages.svg", frame(830, 210, h + f'<text class="mono" x="40" y="150" font-size="13.5" fill="{MUTED}">Awaiting first sync…</text>', "Languages"))
        return
    top, rest = items[:7], sum(v for _, v in items[7:])
    if rest:
        top.append(("Other", rest))
    tot = sum(v for _, v in top)
    x, bar, lg = 40.0, [], []
    for i, (n, v) in enumerate(top):
        col = LANG_COL.get(n, EXTRA[i % len(EXTRA)])
        w = 750 * v / tot
        bar.append(f'<rect x="{x:.1f}" y="118" width="{max(w-2,2):.1f}" height="16" rx="4" fill="{col}"/>')
        x += w
        lx, ly = 40 + (i % 4) * 192, 172 + (i // 4) * 28
        lg.append(f'<circle cx="{lx+5}" cy="{ly-4}" r="5" fill="{col}"/>'
                  f'<text class="mono" x="{lx+18}" y="{ly}" font-size="13.5" fill="{TEXT}">{esc(n)}</text>'
                  f'<text class="mono" x="{lx+18+len(n)*8.1+8:.0f}" y="{ly}" font-size="13.5" fill="{MUTED}">{100*v/tot:.1f}%</text>')
    H = 172 + ((len(top) - 1) // 4) * 28 + 34
    write("languages.svg", frame(830, H, h + "".join(bar) + "".join(lg), "Language breakdown across public repositories"))


# ───────────────────────── 07 leetcode ─────────────────────────
def leetcode(lc):
    h = head("07", "PRACTICE", "Problem solving,", "on LeetCode", f"@{LC_USER}")
    cx, cy, r, sw = 140, 205, 66, 15
    circ = 2 * 3.14159265 * r
    ring = [f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{LINE2}" stroke-width="{sw}"/>']
    rows, foot = [], []
    if lc:
        s, t = lc["solved"], lc["total"]
        allsolved = s.get("All", 0)
        off = 0
        for k, col in (("Easy", MINT), ("Medium", AMBER), ("Hard", CORAL)):
            frac = (s.get(k, 0) / max(t.get("All", 1), 1)) * 6  # ring scaled so progress stays visible
            frac = min(frac, 1 - off - .002)
            ring.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{col}" stroke-width="{sw}" stroke-linecap="butt" '
                        f'stroke-dasharray="{frac*circ:.1f} {circ:.1f}" stroke-dashoffset="{-off*circ:.1f}" transform="rotate(-90 {cx} {cy})"/>')
            off += frac + .004
        big, sub = str(allsolved), "SOLVED"
        for i, (k, col) in enumerate((("Easy", MINT), ("Medium", AMBER), ("Hard", CORAL))):
            y = 150 + i * 44
            frac = s.get(k, 0) / max(t.get(k, 1), 1)
            rows.append(f'<text class="mono" x="300" y="{y}" font-size="12.5" letter-spacing="1.6" fill="{col}">{k.upper()}</text>'
                        f'<rect x="300" y="{y+10}" width="490" height="9" rx="4.5" fill="{LINE}"/>'
                        f'<rect x="300" y="{y+10}" width="{max(490*frac, 9 if s.get(k,0) else 0):.1f}" height="9" rx="4.5" fill="{col}"/>'
                        f'<text class="mono" x="790" y="{y}" text-anchor="end" font-size="13.5" fill="{TEXT}">{s.get(k,0)} <tspan fill="{MUTED}">/ {t.get(k,0)}</tspan></text>')
        items = [("GLOBAL RANK", f'#{lc["ranking"]:,}' if lc.get("ranking") else "—")]
        c = lc.get("contest")
        if c:
            items += [("CONTEST RATING", f'{c["rating"]:.0f}'), ("CONTESTS", str(c["attendedContestsCount"]))]
        for i, (k, v) in enumerate(items):
            foot.append(f'<text class="serif" x="{300 + i*165}" y="290" font-size="26" fill="{TEXT}">{v}</text>'
                        f'<text class="mono" x="{300 + i*165}" y="308" font-size="11.5" letter-spacing="1.4" fill="{MUTED}">{k}</text>')
    else:
        big, sub = "—", "AWAITING SYNC"
        for i, (k, col) in enumerate((("EASY", MINT), ("MEDIUM", AMBER), ("HARD", CORAL))):
            y = 150 + i * 44
            rows.append(f'<text class="mono" x="300" y="{y}" font-size="12.5" letter-spacing="1.6" fill="{col}">{k}</text>'
                        f'<rect x="300" y="{y+10}" width="490" height="9" rx="4.5" fill="{LINE}"/>')
        foot.append(f'<text class="mono" x="300" y="296" font-size="12.5" fill="{MUTED}">Fills on the first workflow run · Actions → refresh-profile</text>')
    centre = (f'<text class="serif" x="{cx}" y="{cy+8}" text-anchor="middle" font-size="40" fill="{TEXT}">{big}</text>'
              f'<text class="mono" x="{cx}" y="{cy+28}" text-anchor="middle" font-size="11.5" letter-spacing="1.8" fill="{MUTED}">{sub}</text>')
    write("leetcode.svg", frame(830, 330, h + "".join(ring) + centre + "".join(rows) + "".join(foot), "LeetCode progress"))


# ───────────────────────── connect buttons ─────────────────────────
BUTTONS = [
    ("portfolio", "Portfolio", "↗", AMBER, 128),
    ("linkedin", "LinkedIn", "in", SKY, 128),
    ("github", "GitHub", "gh", TEXT, 128),
    ("leetcode", "LeetCode", "lc", AMBER, 128),
    ("hackerrank", "HackerRank", "hr", MINT, 128),
    ("email", "Email", "@", CORAL, 128),
]


def buttons():
    for key, label, glyph, col, w in BUTTONS:
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="44" viewBox="0 0 {w} 44" role="img" aria-label="{label}">
<style>.m{{font-family:{MONO}}}</style>
<rect x=".5" y=".5" width="{w-1}" height="43" rx="12" fill="#0B1330" stroke="{LINE2}"/>
<circle cx="22" cy="22" r="11.5" fill="{col}" fill-opacity=".14" stroke="{col}" stroke-opacity=".6"/>
<text class="m" x="22" y="26" text-anchor="middle" font-size="11.5" font-weight="700" fill="{col}">{esc(glyph)}</text>
<text class="m" x="42" y="27" font-size="13" fill="{TEXT}">{label}</text>
</svg>"""
        write(f"btn-{key}.svg", svg)


# ───────────────────────── footer ─────────────────────────
def footer():
    body = (f'<line x1="40" y1="34" x2="790" y2="34" stroke="url(#fg)"/>'
            f'<text class="serif" x="415" y="84" text-anchor="middle" font-size="30" font-style="italic" fill="{TEXT}">Clean code, curious mind, and always building.</text>'
            f'<text class="mono" x="415" y="116" text-anchor="middle" font-size="12" letter-spacing="1.6" fill="{MUTED}">GENERATED SVG · REFRESHED DAILY BY GITHUB ACTIONS · LAST SYNC {SYNC}</text>')
    defs = f'<linearGradient id="fg" x1="0" x2="1"><stop offset="0" stop-color="{MINT}" stop-opacity="0"/><stop offset=".5" stop-color="{AMBER}"/><stop offset="1" stop-color="{MINT}" stop-opacity="0"/></linearGradient>'
    write("footer.svg", frame(830, 140, body, "Footer", "", defs))


if __name__ == "__main__":
    hero()
    about()
    stack()
    projects()
    journey()
    cal = cache.get("calendar")
    if cal:
        contributions(cal)
        activity(cal)
    languages(cache.get("langs"))
    leetcode(cache.get("leetcode"))
    buttons()
    footer()

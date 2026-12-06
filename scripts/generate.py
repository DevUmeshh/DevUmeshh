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

# ───────────────────────── design system ─────────────────────────
# One grid, one header, two accents. mint = data, amber = voice (italic words).
W, PAD = 830, 48
TEXT, MUTED, DIM = "#EDF1FF", "#8590B5", "#46517A"
LINE, EDGE = "#18213F", "#232F59"
MINT, AMBER, CORAL = "#5CF2C4", "#FFB74D", "#FF7A7A"
HEAT = ["#121A38", "#14434F", "#1B7A74", "#37C9A0", "#B8FFE6"]
SERIF = "Georgia, 'Iowan Old Style', 'Times New Roman', serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"
SANS = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
COLW = (W - 2 * PAD) / 4          # shared 4-column grid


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
.pulse{{animation:pl 2.4s ease-in-out infinite}}
@keyframes pl{{0%,100%{{opacity:1}}50%{{opacity:.3}}}}
"""


def frame(h, body, title, css="", defs=""):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}" role="img" aria-label="{esc(title)}">
<title>{esc(title)}</title>
<defs>
<linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0C1226"/><stop offset="1" stop-color="#080B18"/></linearGradient>
<radialGradient id="glow" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="scale(560 380)"><stop offset="0" stop-color="{MINT}" stop-opacity=".085"/><stop offset="1" stop-color="{MINT}" stop-opacity="0"/></radialGradient>
<clipPath id="r"><rect width="{W}" height="{h}" rx="22"/></clipPath>
{defs}
</defs>
<style>{BASE_CSS}{css}</style>
<g clip-path="url(#r)">
<rect width="{W}" height="{h}" fill="url(#bg)"/>
<rect width="{W}" height="{h}" fill="url(#glow)"/>
{body}
</g>
<rect x=".5" y=".5" width="{W-1}" height="{h-1}" rx="22" fill="none" stroke="{EDGE}"/>
</svg>"""


def head(num, title, italic, right=""):
    r = (f'<text class="mono" x="{W-PAD}" y="66" text-anchor="end" font-size="12.5" letter-spacing="1.4" fill="{MUTED}">{esc(right)}</text>'
         if right else "")
    return (f'<text class="mono" x="{PAD}" y="66" font-size="13" letter-spacing="1.5" fill="{MINT}">{num}</text>'
            f'<text class="serif" x="{PAD + 38}" y="68" font-size="30" fill="{TEXT}">{esc(title)} '
            f'<tspan font-style="italic" fill="{AMBER}">{esc(italic)}</tspan></text>{r}'
            f'<line x1="{PAD}" y1="96" x2="{W-PAD}" y2="96" stroke="{LINE}"/>')


def stat(x, y, value, label):
    size = 46 if len(str(value)) <= 5 else 36
    return (f'<text class="serif" x="{x:.1f}" y="{y}" font-size="{size}" fill="{TEXT}">{value}</text>'
            f'<text class="mono" x="{x:.1f}" y="{y + 26}" font-size="12" letter-spacing="1.4" fill="{MUTED}">{esc(label)}</text>')


def flow(items, x, y, maxw, fs=14, step=26):
    """Plain text list: items in white, dot separators dim, wraps on width."""
    cw, lines, cur, curw = fs * 0.605, [], [], 0
    for it in items:
        w = len(it) * cw + (5 * cw if cur else 0)
        if cur and curw + w > maxw:
            lines.append(cur)
            cur, curw = [], 0
            w = len(it) * cw
        cur.append(it)
        curw += w
    lines.append(cur)
    out = []
    for n, ln in enumerate(lines):
        parts = f'<tspan fill="{DIM}">  ·  </tspan>'.join(f'<tspan fill="{TEXT}">{esc(t)}</tspan>' for t in ln)
        out.append(f'<text class="mono" xml:space="preserve" x="{x}" y="{y + n*step}" font-size="{fs}">{parts}</text>')
    return "".join(out), len(lines)


def write(name, svg):
    (ASSETS / name).write_text(svg, encoding="utf-8")
    print("wrote", name)


# ───────────────────────── hero ─────────────────────────
def hero():
    H = 350
    nodes = [("CloudFront", "edge"), ("API Gateway", "routing"), ("Lambda", "compute"), ("Bedrock", "reasoning"), ("DynamoDB", "memory")]
    lx, top, gap = 566, 112, 46
    ybot = top + gap * 4
    d = [f'<text class="mono" x="{lx-6}" y="56" font-size="12" letter-spacing="2" fill="{MUTED}">RCAGEN · REQUEST PATH</text>',
         f'<line x1="{lx}" y1="{top}" x2="{lx}" y2="{ybot}" stroke="{EDGE}" stroke-width="2"/>',
         f'<line class="flow" x1="{lx}" y1="{top}" x2="{lx}" y2="{ybot}" stroke="{MINT}" stroke-opacity=".7" stroke-width="2" stroke-dasharray="3 9"/>',
         f'<circle r="4.5" fill="{AMBER}"><animateMotion dur="4.6s" repeatCount="indefinite" path="M{lx} {top} L{lx} {ybot}"/></circle>']
    for i, (n, l) in enumerate(nodes):
        y = top + gap * i
        d.append(f'<circle class="n" style="animation-delay:{i*1.15}s" cx="{lx}" cy="{y}" r="6.5" fill="#0C1226" stroke="{EDGE}" stroke-width="2"/>'
                 f'<text class="mono" x="{lx+24}" y="{y+5}" font-size="14.5" fill="{TEXT}">{n}</text>'
                 f'<text class="mono" x="{W-PAD}" y="{y+5}" text-anchor="end" font-size="12" letter-spacing="1.2" fill="{MUTED}">{l}</text>')
    css = f"""
.flow{{animation:dash 1.2s linear infinite}} @keyframes dash{{to{{stroke-dashoffset:-24}}}}
.n{{animation:lit 4.6s ease-in-out infinite}}
@keyframes lit{{0%{{fill:{MINT};stroke:{MINT}}}16%,100%{{fill:#0C1226;stroke:{EDGE}}}}}
"""
    body = f"""
<text class="mono" x="{PAD}" y="56" font-size="12.5" letter-spacing="2.2" fill="{MUTED}">FINAL-YEAR · AI &amp; DS · JIT NASHIK</text>
<text class="serif" x="{PAD-4}" y="158" font-size="92" fill="{TEXT}" letter-spacing="-2">Umesh</text>
<text class="serif" x="{PAD-4}" y="244" font-size="92" font-style="italic" fill="{AMBER}" letter-spacing="-2">Jadhav</text>
<text class="sans" x="{PAD}" y="288" font-size="19" fill="{TEXT}">Cloud-native software engineer.</text>
<circle class="pulse" cx="{PAD+5}" cy="313" r="4.5" fill="{MINT}"/>
<text class="mono" x="{PAD+20}" y="318" font-size="13" fill="{MUTED}">Open to SDE &amp; cloud roles · internships &amp; full-time</text>
{''.join(d)}"""
    write("hero.svg", frame(H, body, "Umesh Jadhav, cloud-native software engineer", css))


# ───────────────────────── 01 about ─────────────────────────
def about():
    rows = [("LOCATION", "Nashik, India"), ("EDUCATION", "B.E. AI & Data Science"), ("FOCUS", "AWS · DevOps · DSA in C++"),
            ("COMMUNITY", "GDG Nashik"), ("CERTIFIED", "AWS Cloud · DSA in C++")]
    left = (f'<text class="serif" x="{PAD}" y="160" font-size="32" fill="{TEXT}">I turn half-formed ideas</text>'
            f'<text class="serif" x="{PAD}" y="200" font-size="32" fill="{TEXT}">into things that</text>'
            f'<text class="serif" x="{PAD}" y="240" font-size="32" font-style="italic" fill="{AMBER}">run in production.</text>')
    para = ["Final-year B.E. student at JIT Nashik (SPPU, 2027).", "AWS, DevOps and full-stack by day,", "DSA in C++ by night."]
    for i, ln in enumerate(para):
        left += f'<text class="sans" x="{PAD}" y="{288 + i*24}" font-size="15" fill="{MUTED}">{esc(ln)}</text>'
    right, x0 = "", 470
    for i, (k, v) in enumerate(rows):
        y = 150 + i * 44
        right += (f'<line x1="{x0}" y1="{y-26}" x2="{W-PAD}" y2="{y-26}" stroke="{LINE}"/>'
                  f'<text class="mono" x="{x0}" y="{y}" font-size="12" letter-spacing="1.4" fill="{MUTED}">{k}</text>'
                  f'<text class="sans" x="{x0+112}" y="{y}" font-size="15" fill="{TEXT}">{esc(v)}</text>')
    right += f'<line x1="{x0}" y1="{150+5*44-26}" x2="{W-PAD}" y2="{150+5*44-26}" stroke="{LINE}"/>'
    write("about.svg", frame(366, head("01", "About,", "in brief") + left + right, "About Umesh Jadhav"))


# ───────────────────────── 02 stack ─────────────────────────
def stack():
    rows = [("LANGUAGES", ["C++", "Python", "JavaScript", "SQL"]),
            ("FRONTEND", ["HTML5", "CSS3", "React.js", "Tailwind CSS"]),
            ("BACKEND & DATA", ["Node.js", "Express", "MySQL", "MongoDB"]),
            ("CLOUD", ["EC2", "S3", "IAM", "CloudFront", "API Gateway", "Lambda", "DynamoDB", "Bedrock", "CloudFormation", "Vercel"]),
            ("DEVOPS & TOOLS", ["Linux", "Bash", "Git & GitHub", "CI/CD", "Docker", "Terraform", "VS Code"])]
    y, out = 150, []
    for label, items in rows:
        txt, n = flow(items, 270, y, W - PAD - 270)
        out.append(f'<text class="mono" x="{PAD}" y="{y}" font-size="12" letter-spacing="1.6" fill="{MUTED}">{esc(label)}</text>{txt}')
        y += (n - 1) * 26 + 22
        out.append(f'<line x1="{PAD}" y1="{y}" x2="{W-PAD}" y2="{y}" stroke="{LINE}"/>')
        y += 32
    write("stack.svg", frame(y - 32 + 28, head("02", "The stack,", "by layer") + "".join(out), "Tech stack grouped by layer"))


# ───────────────────────── 03 projects ─────────────────────────
PROJECTS = [
    ("JalRakshya", "Groundwater monitoring & decision support",
     "Full-stack dashboards with maps, charts, water-health scoring and smart alerts.",
     ["React", "Node.js", "Express", "MongoDB", "Chart.js"]),
    ("RCAgen", "Automated root-cause analysis for AWS failures",
     "Submit an incident, get a structured RCA report from Amazon Bedrock. Fully serverless.",
     ["CloudFront", "S3", "API Gateway", "Lambda", "Bedrock", "DynamoDB"]),
    ("IaC Sentinel", "AI-assisted infrastructure drift detection",
     "Watches Terraform-managed infrastructure for drift. Every fix is human-approved.",
     ["Terraform", "AI", "Monitoring"]),
]


def projects():
    cw, gap, top = 238, 10, 132
    cards, mx = [], 0
    for i, (name, sub, desc, stk) in enumerate(PROJECTS):
        x, y, t = PAD + i * (cw + gap), top + 38, []
        t.append(f'<text class="mono" x="{x+22}" y="{y}" font-size="12.5" letter-spacing="1.5" fill="{MINT}">0{i+1}</text>')
        y += 46
        t.append(f'<text class="serif" x="{x+22}" y="{y}" font-size="29" fill="{TEXT}">{esc(name)}</text>')
        y += 30
        for ln in textwrap.wrap(sub, 25):
            t.append(f'<text class="sans" x="{x+22}" y="{y}" font-size="15" font-weight="600" fill="{TEXT}">{esc(ln)}</text>')
            y += 21
        y += 8
        for ln in textwrap.wrap(desc, 29):
            t.append(f'<text class="sans" x="{x+22}" y="{y}" font-size="14" fill="{MUTED}">{esc(ln)}</text>')
            y += 21
        cards.append((x, t))
        mx = max(mx, y)
    ty, bottom, body = mx + 18, 0, head("03", "Selected", "builds")
    for (x, t), (_, _, _, stk) in zip(cards, PROJECTS):
        txt, n = flow(stk, x + 22, ty + 18, cw - 44, fs=12.5, step=21)
        bottom = max(bottom, ty + 18 + (n - 1) * 21)
        body += "".join(t) + f'<line x1="{x+22}" y1="{ty-6}" x2="{x+cw-22}" y2="{ty-6}" stroke="{LINE}"/>' + txt
    H = bottom + 40
    for x, _ in cards:
        body = f'<rect x="{x}" y="{top}" width="{cw}" height="{H - top - 24}" rx="16" fill="#0A1028" fill-opacity=".7" stroke="{EDGE}"/>' + body
    write("projects.svg", frame(H, body, "Selected projects: JalRakshya, RCAgen, IaC Sentinel"))


# ───────────────────────── 04 journey ─────────────────────────
def journey():
    items = [("2024", ["B.E. begins"], "SPPU · AI & DS"),
             ("AUG–OCT 2025", ["AWS DevOps", "Engineer"], "Sumago Infotech"),
             ("JAN–FEB 2026", ["DevOps (AWS)", "Intern"], "Arrow Technologies"),
             ("MAR 2026 →", ["RCAgen +", "JalRakshya"], "Bedrock · React"),
             ("2026", ["TE Topper"], "CGPA 9.86"),
             ("2027", ["Graduation"], "B.E. AI & DS")]
    axis, x0, step = 252, 98, 127
    xs = [x0 + i * step for i in range(len(items))]
    nowx = (xs[4] + xs[5]) / 2 + 4
    d = [f'<line x1="{PAD}" y1="{axis}" x2="{W-PAD}" y2="{axis}" stroke="{EDGE}" stroke-width="2"/>',
         f'<line class="prog" x1="{PAD}" y1="{axis}" x2="{nowx}" y2="{axis}" stroke="{MINT}" stroke-width="3" stroke-dasharray="{nowx-PAD}" stroke-dashoffset="{nowx-PAD}"/>']
    for i, (date, title, sub) in enumerate(items):
        x, up = xs[i], i % 2 == 0
        past = i < 5
        bh = 22 + len(title) * 24 + 22
        top = (axis - 40 - bh) if up else axis + 44
        d.append(f'<line x1="{x}" y1="{axis-32 if up else axis}" x2="{x}" y2="{axis if up else axis+32}" stroke="{EDGE}"/>')
        d.append(f'<circle cx="{x}" cy="{axis}" r="6.5" fill="{MINT if past else "#0C1226"}" stroke="{MINT if past else MUTED}" stroke-width="2"/>')
        d.append(f'<text class="mono" x="{x}" y="{top+12}" text-anchor="middle" font-size="12" letter-spacing="1.2" fill="{MUTED}">{esc(date)}</text>')
        ty = top + 38
        for ln in title:
            d.append(f'<text class="serif" x="{x}" y="{ty}" text-anchor="middle" font-size="19" fill="{TEXT}">{esc(ln)}</text>')
            ty += 24
        d.append(f'<text class="sans" x="{x}" y="{ty-2}" text-anchor="middle" font-size="13" fill="{MUTED}">{esc(sub)}</text>')
    d.append(f'<circle class="pulse" cx="{nowx}" cy="{axis}" r="6" fill="{AMBER}"/>'
             f'<text class="mono" x="{nowx}" y="{axis-16}" text-anchor="middle" font-size="12" font-weight="700" letter-spacing="1.6" fill="{AMBER}">NOW</text>')
    css = ".prog{animation:draw 2.6s ease-out .3s forwards} @keyframes draw{to{stroke-dashoffset:0}}"
    write("journey.svg", frame(392, head("04", "The path,", "so far") + "".join(d), "Timeline of education, internships and projects", css))


# ───────────────────────── 05 github ─────────────────────────
LANG_COL = {"Python": "#6AB7FF", "JavaScript": "#FFD166", "TypeScript": "#4F8CFF", "C++": "#FF7AA8", "C": "#B0B8D8",
            "HTML": "#FF9A62", "CSS": "#B69CFF", "Shell": MINT, "Java": CORAL, "Jupyter Notebook": "#F4A261"}
EXTRA = [MINT, AMBER, CORAL, "#6AB7FF", "#B69CFF", "#FF7AA8", "#FFD166"]


def github(days, langs):
    days = days[-365:]
    counts = {d: c for d, c in days}
    last = dt.date.fromisoformat(days[-1][0])
    total = sum(c for _, c in days)
    cur, d0 = 0, last
    if counts.get(str(d0), 0) == 0:
        d0 -= dt.timedelta(days=1)
    while counts.get(str(d0), 0) > 0:
        cur += 1
        d0 -= dt.timedelta(days=1)
    longest = run = 0
    for _, c in days:
        run = run + 1 if c > 0 else 0
        longest = max(longest, run)
    active = sum(1 for _, c in days if c > 0)
    body = head("05", "GitHub,", "last 12 months", f"SYNCED {SYNC}")
    for i, (v, lab) in enumerate(((total, "CONTRIBUTIONS"), (cur, "CURRENT STREAK"),
                                  (longest, "LONGEST STREAK"), (active, "ACTIVE DAYS"))):
        body += stat(PAD + i * COLW, 160, v, lab)
    # heatmap
    lv, _ = level_fn(days)
    first = dt.date.fromisoformat(days[0][0])
    fs_ = first - dt.timedelta(days=(first.weekday() + 1) % 7)
    ncols = ((dt.date.fromisoformat(days[-1][0]) - fs_).days // 7) + 1
    step = min(14.0, (W - 2 * PAD) / ncols)
    cell, oy = step - 3.2, 262
    cells, months, seen = [], [], set()
    for ds, c in days:
        d = dt.date.fromisoformat(ds)
        col, row = (d - fs_).days // 7, (d.weekday() + 1) % 7
        x, y = PAD + col * step, oy + row * step
        cells.append(f'<rect class="c" style="animation-delay:{col*16}ms" x="{x:.1f}" y="{y:.1f}" width="{cell:.1f}" height="{cell:.1f}" rx="2.6" fill="{HEAT[lv(c)]}"><title>{c} on {ds}</title></rect>')
        if d.day <= 7 and row == 0 and d.month not in seen:
            seen.add(d.month)
            months.append(f'<text class="mono" x="{x:.1f}" y="{oy-12}" font-size="11.5" letter-spacing="1" fill="{MUTED}">{d.strftime("%b").upper()}</text>')
    gy = oy + 7 * step
    legend = f'<text class="mono" x="{PAD}" y="{gy+26}" font-size="11.5" letter-spacing="1.2" fill="{MUTED}">LESS</text>'
    for i, c in enumerate(HEAT):
        legend += f'<rect x="{PAD+46+i*17}" y="{gy+16}" width="11" height="11" rx="2.6" fill="{c}"/>'
    legend += f'<text class="mono" x="{PAD+46+5*17+4}" y="{gy+26}" font-size="11.5" letter-spacing="1.2" fill="{MUTED}">MORE</text>'
    body += "".join(months) + "".join(cells) + legend
    # languages
    ly = gy + 70
    body += f'<line x1="{PAD}" y1="{ly-30}" x2="{W-PAD}" y2="{ly-30}" stroke="{LINE}"/>'
    items = sorted(((langs or {}).get("items", {})).items(), key=lambda x: -x[1])
    unit = (langs or {}).get("unit", "").upper()
    body += f'<text class="mono" x="{PAD}" y="{ly}" font-size="12" letter-spacing="1.6" fill="{MUTED}">LANGUAGES · {esc(unit)}</text>'
    H = ly + 40
    if items:
        top, rest = items[:7], sum(v for _, v in items[7:])
        if rest:
            top.append(("Other", rest))
        tot, x, bar, lg = sum(v for _, v in top), float(PAD), "", ""
        for i, (n, v) in enumerate(top):
            col = LANG_COL.get(n, EXTRA[i % len(EXTRA)]) if n != "Other" else DIM
            w = (W - 2 * PAD) * v / tot
            bar += f'<rect x="{x:.1f}" y="{ly+18}" width="{max(w-3,2):.1f}" height="10" rx="5" fill="{col}"/>'
            x += w
            lx, yy = PAD + (i % 4) * COLW, ly + 62 + (i // 4) * 28
            lg += (f'<circle cx="{lx+4}" cy="{yy-4.5}" r="4" fill="{col}"/>'
                   f'<text class="mono" x="{lx+16}" y="{yy}" font-size="13" fill="{TEXT}">{esc(n)} <tspan fill="{MUTED}">{100*v/tot:.0f}%</tspan></text>')
        body += bar + lg
        H = ly + 62 + ((len(top) - 1) // 4) * 28 + 44
    css = ".c{animation:fi .5s ease-out both} @keyframes fi{from{opacity:0}to{opacity:1}}"
    write("github.svg", frame(int(H), body, f"{total} GitHub contributions in the last 12 months", css))


def level_fn(days):
    mx = max([c for _, c in days] or [1]) or 1

    def lv(c):
        if c == 0:
            return 0
        r = c / mx
        return 1 if r <= .25 else 2 if r <= .5 else 3 if r <= .75 else 4
    return lv, mx


# ───────────────────────── 06 leetcode ─────────────────────────
def leetcode(lc):
    body = head("06", "Problem solving,", "on LeetCode")
    cx, cy, r, sw = 128, 214, 62, 14
    circ = 2 * 3.14159265 * r
    ring = f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{LINE}" stroke-width="{sw}"/>'
    cols = (("Easy", MINT), ("Medium", AMBER), ("Hard", CORAL))
    rows, stats = "", []
    if lc:
        s, t = lc["solved"], lc["total"]
        off = 0.0
        for k, col in cols:
            frac = min((s.get(k, 0) / max(t.get("All", 1), 1)) * 6, 1 - off - .004)
            ring += (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{col}" stroke-width="{sw}" '
                     f'stroke-dasharray="{frac*circ:.1f} {circ:.1f}" stroke-dashoffset="{-off*circ:.1f}" transform="rotate(-90 {cx} {cy})"/>')
            off += frac + .006
        big, sub = str(s.get("All", 0)), "SOLVED"
        for i, (k, col) in enumerate(cols):
            y = 160 + i * 46
            frac = s.get(k, 0) / max(t.get(k, 1), 1)
            rows += (f'<text class="mono" x="290" y="{y}" font-size="12" letter-spacing="1.6" fill="{col}">{k.upper()}</text>'
                     f'<text class="mono" x="{W-PAD}" y="{y}" text-anchor="end" font-size="13" fill="{TEXT}">{s.get(k,0)} <tspan fill="{MUTED}">/ {t.get(k,0)}</tspan></text>'
                     f'<rect x="290" y="{y+12}" width="{W-PAD-290}" height="8" rx="4" fill="{LINE}"/>'
                     f'<rect x="290" y="{y+12}" width="{max((W-PAD-290)*frac, 8 if s.get(k,0) else 0):.1f}" height="8" rx="4" fill="{col}"/>')
        stats = [(f'#{lc["ranking"]:,}' if lc.get("ranking") else "—", "GLOBAL RANK")]
        c = lc.get("contest")
        if c:
            stats += [(f'{c["rating"]:.0f}', "CONTEST RATING"), (str(c["attendedContestsCount"]), "CONTESTS")]
    else:
        big, sub = "—", "SYNCING"
        for i, (k, col) in enumerate(cols):
            y = 160 + i * 46
            rows += (f'<text class="mono" x="290" y="{y}" font-size="12" letter-spacing="1.6" fill="{col}">{k.upper()}</text>'
                     f'<rect x="290" y="{y+12}" width="{W-PAD-290}" height="8" rx="4" fill="{LINE}"/>')
        stats = [("—", "GLOBAL RANK"), ("—", "CONTEST RATING"), ("—", "CONTESTS")]
    body += ring + (f'<text class="serif" x="{cx}" y="{cy+10}" text-anchor="middle" font-size="42" fill="{TEXT}">{big}</text>'
                    f'<text class="mono" x="{cx}" y="{cy+32}" text-anchor="middle" font-size="11.5" letter-spacing="1.8" fill="{MUTED}">{sub}</text>') + rows
    body += f'<line x1="{PAD}" y1="306" x2="{W-PAD}" y2="306" stroke="{LINE}"/>'
    for i, (v, lab) in enumerate(stats):
        body += stat(PAD + i * COLW, 360, v, lab)
    body += f'<text class="mono" x="{W-PAD}" y="386" text-anchor="end" font-size="12" letter-spacing="1.2" fill="{MUTED}">@{esc(LC_USER)}</text>'
    write("leetcode.svg", frame(432, body, "LeetCode progress"))


# ───────────────────────── connect buttons ─────────────────────────
BUTTONS = [("portfolio", "Portfolio"), ("linkedin", "LinkedIn"), ("github", "GitHub"),
           ("leetcode", "LeetCode"), ("hackerrank", "HackerRank"), ("email", "Email")]


def buttons():
    for key, label in BUTTONS:
        write(f"btn-{key}.svg", f"""<svg xmlns="http://www.w3.org/2000/svg" width="128" height="40" viewBox="0 0 128 40" role="img" aria-label="{label}">
<style>.m{{font-family:{MONO}}}</style>
<rect x=".5" y=".5" width="127" height="39" rx="10" fill="#0B1126" stroke="{EDGE}"/>
<text class="m" x="64" y="25" text-anchor="middle" font-size="13" fill="{TEXT}">{label} <tspan fill="{MINT}">↗</tspan></text>
</svg>""")


# ───────────────────────── footer ─────────────────────────
def footer():
    defs = f'<linearGradient id="fg" x1="0" x2="1"><stop offset="0" stop-color="{MINT}" stop-opacity="0"/><stop offset=".5" stop-color="{AMBER}"/><stop offset="1" stop-color="{MINT}" stop-opacity="0"/></linearGradient>'
    body = (f'<line x1="{PAD}" y1="40" x2="{W-PAD}" y2="40" stroke="url(#fg)"/>'
            f'<text class="serif" x="{W/2}" y="92" text-anchor="middle" font-size="30" font-style="italic" fill="{TEXT}">Clean code, curious mind, and always building.</text>'
            f'<text class="mono" x="{W/2}" y="124" text-anchor="middle" font-size="12" letter-spacing="1.8" fill="{MUTED}">LAST SYNC · {SYNC}</text>')
    write("footer.svg", frame(150, body, "Clean code, curious mind, and always building.", "", defs))


if __name__ == "__main__":
    hero()
    about()
    stack()
    projects()
    journey()
    if cache.get("calendar"):
        github(cache["calendar"], cache.get("langs"))
    leetcode(cache.get("leetcode"))
    buttons()
    footer()

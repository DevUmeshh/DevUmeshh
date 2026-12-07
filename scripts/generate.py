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
for key, fn in (("calendar", get_calendar), ("leetcode", get_leetcode)):
    try:
        cache[key] = fn()
        print("ok  :", key)
    except Exception as e:
        print("FAIL:", key, "->", e, "(using cache)" if key in cache else "(no cache yet)")
cache["synced"] = NOW.strftime("%Y-%m-%d")
cache_file.write_text(json.dumps(cache, indent=1))
SYNC = NOW.strftime("%d %b %Y").upper()

# ───────────────────────── aurora design ─────────────────────────
BG, FG, MID, DIM, EDGE = "#0A0A12", "#F5F5FC", "#A9A9C6", "#5F5F82", "#1E1E32"
A1, A2, A3, GRN = "#7C5CFF", "#FF6EC7", "#FFB86B", "#4DFFB4"
W, PAD = 830, 48
SANS = "-apple-system, 'Segoe UI', 'Helvetica Neue', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"
CSS = f".s{{font-family:{SANS}}} .m{{font-family:{MONO}}}"


def mix(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(a, b))


AURORA = (f'<linearGradient id="au" gradientUnits="userSpaceOnUse" x1="{PAD}" y1="0" x2="{W-PAD}" y2="0">'
          f'<stop offset="0" stop-color="{A1}"/><stop offset=".55" stop-color="{A2}"/><stop offset="1" stop-color="{A3}"/></linearGradient>')


def frame(h, body, title, defs="", rx=22):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}" role="img" aria-label="{esc(title)}">
<title>{esc(title)}</title>
<defs><clipPath id="r"><rect width="{W}" height="{h}" rx="{rx}"/></clipPath>{AURORA}{defs}</defs>
<style>{CSS}</style>
<g clip-path="url(#r)"><rect width="{W}" height="{h}" fill="{BG}"/>{body}</g>
<rect x=".5" y=".5" width="{W-1}" height="{h-1}" rx="{rx}" fill="none" stroke="{EDGE}"/>
</svg>"""


def write(name, svg):
    (ASSETS / name).write_text(svg, encoding="utf-8")
    print("wrote", name)


def kicker(text, y=62, right=""):
    r = f'<text class="m" x="{W-PAD}" y="{y}" text-anchor="end" font-size="12" letter-spacing="1.6" fill="{DIM}">{esc(right)}</text>' if right else ""
    return (f'<circle cx="{PAD+4}" cy="{y-4}" r="4" fill="url(#au)"/>'
            f'<text class="m" x="{PAD+18}" y="{y}" font-size="12.5" letter-spacing="2.4" fill="{MID}">{esc(text)}</text>{r}')


def grow(i_delay, h, base):
    """SMIL grow-in for a bar: final geometry is the base state, so it still renders without animation."""
    T = i_delay + 0.7
    kt = f"0;{i_delay/T:.3f};1"
    sp = "0 0 1 1;.2 .8 .2 1"
    return (f'<animate attributeName="height" values="0;0;{h:.1f}" keyTimes="{kt}" keySplines="{sp}" calcMode="spline" dur="{T:.2f}s" fill="freeze"/>'
            f'<animate attributeName="y" values="{base};{base};{base-h:.1f}" keyTimes="{kt}" keySplines="{sp}" calcMode="spline" dur="{T:.2f}s" fill="freeze"/>')


# ───────────────────────── hero ─────────────────────────
def iso_cube(cx, ty, s, h, col, idx):
    a, b = s * 0.866, s * 0.5
    top, left, right = mix(col, "#ffffff", .32), col, mix(col, "#000000", .42)
    pts = lambda *p: " ".join(f"{x:.1f},{y:.1f}" for x, y in p)
    face_top = pts((cx, ty-b), (cx+a, ty), (cx, ty+b), (cx-a, ty))
    face_l = pts((cx-a, ty), (cx, ty+b), (cx, ty+b+h), (cx-a, ty+h))
    face_r = pts((cx+a, ty), (cx, ty+b), (cx, ty+b+h), (cx+a, ty+h))
    t = idx / 4
    kt = f"0;{max(t-.04,0):.3f};{t:.3f};{min(t+.1,1):.3f};1"
    return (f'<g><animateTransform attributeName="transform" type="translate" values="0 0;0 -7;0 0" keyTimes="0;.5;1" calcMode="spline" keySplines=".45 0 .55 1;.45 0 .55 1" dur="4.4s" begin="{-idx*.9:.1f}s" repeatCount="indefinite"/>'
            f'<polygon points="{face_l}" fill="{left}"/><polygon points="{face_r}" fill="{right}"/>'
            f'<polygon points="{face_top}" fill="{top}"/>'
            f'<polygon points="{face_top}" fill="#fff" opacity="0"><animate attributeName="opacity" values="0;0;.6;0;0" keyTimes="{kt}" dur="8s" repeatCount="indefinite"/></polygon>'
            f'<polyline points="{pts((cx-a, ty), (cx, ty+b), (cx+a, ty))}" fill="none" stroke="#fff" stroke-opacity=".28" stroke-width="1"/>'
            f'<line x1="{cx}" y1="{ty+b}" x2="{cx}" y2="{ty+b+h}" stroke="#fff" stroke-opacity=".18"/></g>')


def hero():
    H = 540
    nodes = [("CloudFront", "edge cache", "#7C5CFF"), ("API Gateway", "routing", "#A663F5"), ("Lambda", "compute", "#D468E0"),
             ("Bedrock", "reasoning", "#FF6EC7"), ("DynamoDB", "storage", "#FFAB78")]
    s, ch, dy = 46, 40, 76
    ox, dx = 520, 76 * 1.732 * 0.5 * 2 / 1.0 * 0.5
    dx = dy / 0.5 * 0.866           # keeps connectors on the isometric axes
    y0 = 128
    pos = [(ox + (dx if i % 2 else 0), y0 + dy * i) for i in range(5)]
    b = s * 0.5
    scene = ""
    # floor tiles + connectors
    for i, (cx, ty) in enumerate(pos):
        a2, b2, c = s * 0.866 * 1.45, s * .5 * 1.45, ty + ch
        pts = lambda yy: f"{cx},{yy-b2} {cx+a2},{yy} {cx},{yy+b2} {cx-a2},{yy}"
        scene += (f'<polygon points="{pts(c+7)}" fill="#05050B"/><polygon points="{pts(c)}" fill="#12121F" stroke="{nodes[i][2]}" stroke-opacity=".55"/>')
    path = "M" + " L".join(f"{cx:.1f} {ty+ch:.1f}" for cx, ty in pos)
    scene += (f'<path d="{path}" fill="none" stroke="{EDGE}" stroke-width="3"/>'
              f'<path d="{path}" fill="none" stroke="url(#au)" stroke-width="2" stroke-dasharray="4 9" stroke-linecap="round"><animate attributeName="stroke-dashoffset" values="0;-26" dur="1.2s" repeatCount="indefinite"/></path>')
    for i, (cx, ty) in enumerate(pos):
        scene += iso_cube(cx, ty, s, ch, nodes[i][2], i)
    scene += (f'<circle r="9" fill="#fff" opacity=".18"><animateMotion dur="8s" repeatCount="indefinite" path="{path}"/></circle>'
              f'<circle r="4.2" fill="#fff"><animateMotion dur="8s" repeatCount="indefinite" path="{path}"/></circle>')
    # right-aligned legend with leaders
    leg = ""
    for i, (nm, role, col) in enumerate(nodes):
        cx, ty = pos[i]
        ly = ty + ch * .55
        leg += (f'<line x1="{cx + s*.866 + 8:.1f}" y1="{ly:.1f}" x2="{W-PAD-92}" y2="{ly:.1f}" stroke="{col}" stroke-opacity=".35" stroke-dasharray="2 5"/>'
                f'<text class="s" x="{W-PAD}" y="{ly-2:.1f}" text-anchor="end" font-size="13.5" font-weight="650" fill="{FG}">{nm}</text>'
                f'<text class="m" x="{W-PAD}" y="{ly+13:.1f}" text-anchor="end" font-size="11" letter-spacing="1.2" fill="{DIM}">{role.upper()}</text>')
    # text column
    wipe = lambda i, y, w, hh, d: (f'<clipPath id="w{i}"><rect x="{PAD-8}" y="{y}" width="{w}" height="{hh}"><animate attributeName="width" values="0;0;{w}" keyTimes="0;{d/(d+1.1):.3f};1" '
                                   f'keySplines="0 0 1 1;.2 .8 .2 1" calcMode="spline" dur="{d+1.1:.2f}s" fill="freeze"/></rect></clipPath>')
    phr = ["Cloud & DevOps engineer", "Full-stack developer", "AI & Data Science student"]
    rot = ""
    for i, ph in enumerate(phr):
        s0, e0, f = i / 3, (i + 1) / 3, .035
        kt = f"0;{s0:.3f};{s0+f:.3f};{e0-f:.3f};{e0:.3f};1"
        rot += (f'<text class="s" x="{PAD+30}" y="408" font-size="24" font-weight="600" fill="{FG}" opacity="{1 if i == 0 else 0}">{esc(ph)}'
                f'<animate attributeName="opacity" values="0;0;1;1;0;0" keyTimes="{kt}" dur="9s" repeatCount="indefinite"/>'
                f'<animate attributeName="y" values="418;418;408;408;398;398" keyTimes="{kt}" dur="9s" repeatCount="indefinite"/></text>')
    defs = (f'<filter id="bl" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="70"/></filter>'
            + wipe(1, 186, 460, 100, .3) + wipe(2, 274, 460, 100, .55)
            + f'<linearGradient id="nm" gradientUnits="userSpaceOnUse" x1="{PAD}" y1="0" x2="{PAD+330}" y2="0" spreadMethod="reflect">'
              f'<stop offset="0" stop-color="{A1}"/><stop offset=".5" stop-color="{A2}"/><stop offset="1" stop-color="{A3}"/>'
              f'<animateTransform attributeName="gradientTransform" type="translate" values="0 0;330 0" dur="7s" repeatCount="indefinite"/></linearGradient>')
    glow = "".join(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{c}" opacity="{o}" filter="url(#bl)">'
                   f'<animateTransform attributeName="transform" type="translate" values="0 0;{ax} {ay};0 0" dur="{d}s" repeatCount="indefinite"/></circle>'
                   for x, y, r, c, o, ax, ay, d in ((660, 330, 130, A1, .34, -40, 30, 14), (760, 470, 110, A2, .24, 30, -40, 17), (110, 70, 100, A3, .10, 40, 30, 19)))
    bar = (f'<rect x="{PAD}" y="30" width="32" height="32" rx="9" fill="url(#au)"/>'
           f'<text class="s" x="{PAD+16}" y="52" text-anchor="middle" font-size="14" font-weight="800" fill="#0A0A12">UJ</text>'
           f'<text class="s" x="{PAD+44}" y="52" font-size="15" font-weight="600" fill="{FG}">umesh jadhav</text>'
           f'<rect x="{W-PAD-148}" y="30" width="148" height="32" rx="16" fill="#ffffff" fill-opacity=".05" stroke="{EDGE}"/>'
           f'<circle cx="{W-PAD-128}" cy="46" r="4.5" fill="{GRN}"><animate attributeName="opacity" values="1;.25;1" dur="2s" repeatCount="indefinite"/></circle>'
           f'<text class="s" x="{W-PAD-114}" y="51" font-size="13" font-weight="600" fill="{FG}">Open to work</text>')
    text = (f'<text class="m" x="{PAD}" y="172" font-size="12.5" letter-spacing="2.4" fill="{MID}">AI &amp; DATA SCIENCE · JIT NASHIK · 2027</text>'
            f'<g clip-path="url(#w1)"><text class="s" x="{PAD-4}" y="262" font-size="94" font-weight="800" letter-spacing="-4" fill="{FG}">Umesh</text></g>'
            f'<g clip-path="url(#w2)"><text class="s" x="{PAD-4}" y="350" font-size="94" font-weight="800" letter-spacing="-4" fill="url(#nm)">Jadhav</text></g>'
            f'<text class="m" x="{PAD}" y="406" font-size="20" fill="url(#au)">→</text>' + rot
            + f'<text class="m" x="{PAD}" y="486" font-size="12.5" letter-spacing="1.4" fill="{DIM}">AWS · LINUX · CI/CD · REACT · PYTHON · C++</text>')
    write("hero.svg", frame(H, glow + bar + scene + leg + text, "Umesh Jadhav: software engineer, cloud and DevOps", defs))


# ───────────────────────── marquee ─────────────────────────
def marquee():
    rows = [(["C++", "Python", "JavaScript", "React", "Node.js", "MySQL", "MongoDB", "Tailwind", "HTML5", "CSS3"], False, 46, 52),
            (["AWS", "EC2", "S3", "IAM", "CloudFront", "API Gateway", "Lambda", "DynamoDB", "Bedrock", "Terraform", "Docker", "Linux", "Git", "CI/CD"], True, 38, 118)]
    body, defs = "", (f'<linearGradient id="fl" x1="0" x2="1"><stop offset="0" stop-color="{BG}"/><stop offset="1" stop-color="{BG}" stop-opacity="0"/></linearGradient>'
                      f'<linearGradient id="fr" x1="1" x2="0"><stop offset="0" stop-color="{BG}"/><stop offset="1" stop-color="{BG}" stop-opacity="0"/></linearGradient>')
    for items, outline, speed, y in rows:
        fs, gap = 30, 54
        ws = [len(t) * fs * 0.6 for t in items]
        period = sum(ws) + gap * len(items)
        def strip(off):
            x, out = off, ""
            for t, w in zip(items, ws):
                st = (f'fill="none" stroke="{DIM}" stroke-width="1.2"' if outline else f'fill="{FG}"')
                out += (f'<text class="s" x="{x:.1f}" y="{y}" font-size="{fs}" font-weight="700" letter-spacing="-.5" textLength="{w:.1f}" lengthAdjust="spacingAndGlyphs" {st}>{esc(t)}</text>'
                        f'<path d="M{x+w+gap/2:.1f} {y-fs*.42:.1f} l5 5 l-5 5 l-5 -5z" fill="url(#au)"/>')
                x += w + gap
            return out
        frm, to = (0, -period) if not outline else (-period, 0)
        body += (f'<g><animateTransform attributeName="transform" type="translate" from="{frm} 0" to="{to} 0" dur="{period/speed:.1f}s" repeatCount="indefinite"/>'
                 f'{strip(PAD)}{strip(PAD + period)}{strip(PAD - period)}</g>')
    body += f'<rect width="110" height="170" fill="url(#fl)"/><rect x="{W-110}" width="110" height="170" fill="url(#fr)"/>'
    write("stack.svg", frame(170, body, "Tech stack marquee", defs))


# ───────────────────────── projects ─────────────────────────
def projects():
    items = [("01", "JalRakshya", "Groundwater monitoring & decision support", "REACT · NODE · MONGODB", "LIVE"),
             ("02", "RCAgen", "Root-cause analysis for AWS failures", "BEDROCK · LAMBDA · DYNAMODB", ""),
             ("03", "IaC Sentinel", "AI-assisted Terraform drift detection", "TERRAFORM · AI · MONITORING", "")]
    top, rh = 100, 108
    body = kicker("SELECTED WORK")
    defs = (f'<clipPath id="lc"><rect x="{PAD}" y="0" width="{W-2*PAD}" height="600"/></clipPath>'
            f'<linearGradient id="sw" x1="0" x2="1"><stop offset="0" stop-color="{A1}" stop-opacity="0"/><stop offset=".5" stop-color="{A2}"/><stop offset="1" stop-color="{A3}" stop-opacity="0"/></linearGradient>')
    for i, (n, name, desc, tech, tag) in enumerate(items):
        y = top + i * rh
        body += (f'<line x1="{PAD}" y1="{y}" x2="{W-PAD}" y2="{y}" stroke="{EDGE}"/>'
                 f'<g clip-path="url(#lc)"><rect x="{PAD-200}" y="{y-1}" width="200" height="2" fill="url(#sw)"><animate attributeName="x" values="{PAD-200};{W-PAD};{W-PAD}" keyTimes="0;.55;1" dur="6s" begin="{i*1.4:.1f}s" repeatCount="indefinite"/></rect></g>'
                 f'<text class="m" x="{PAD}" y="{y+34}" font-size="12.5" letter-spacing="1.6" fill="{DIM}">{n}</text>'
                 f'<text class="s" x="{PAD}" y="{y+74}" font-size="38" font-weight="800" letter-spacing="-1" fill="{FG}">{esc(name)}</text>'
                 f'<text class="s" x="{PAD}" y="{y+98}" font-size="14.5" fill="{MID}">{esc(desc)}</text>'
                 f'<text class="m" x="{W-PAD}" y="{y+74}" text-anchor="end" font-size="12.5" letter-spacing="1.6" fill="{MID}">{tech}</text>')
        if tag:
            body += (f'<circle cx="{W-PAD-52}" cy="{y+30}" r="4" fill="{GRN}"><animate attributeName="opacity" values="1;.25;1" dur="2s" repeatCount="indefinite"/></circle>'
                     f'<text class="m" x="{W-PAD}" y="{y+34}" text-anchor="end" font-size="12" letter-spacing="1.6" fill="{GRN}">{tag}</text>')
    y = top + 3 * rh
    body += f'<line x1="{PAD}" y1="{y}" x2="{W-PAD}" y2="{y}" stroke="{EDGE}"/>'
    write("projects.svg", frame(y + 40, body, "Selected projects: JalRakshya, RCAgen, IaC Sentinel", defs))


# ───────────────────────── journey ─────────────────────────
def journey():
    items = [("2024", ["B.E. begins"], "SPPU · AI & DS"), ("AUG–OCT 2025", ["AWS DevOps", "Engineer"], "Sumago Infotech"),
             ("JAN–FEB 2026", ["DevOps (AWS)", "Intern"], "Arrow Technologies"), ("MAR 2026 →", ["RCAgen +", "JalRakshya"], "Bedrock · React"),
             ("2026", ["TE Topper"], "CGPA 9.86"), ("2027", ["Graduation"], "B.E. AI & DS")]
    ax, colw = 150, (W - 2 * PAD) / 6
    xs = [PAD + colw / 2 + i * colw for i in range(6)]
    nowx = (xs[4] + xs[5]) / 2
    span = nowx - PAD
    body = kicker("JOURNEY") + f'<line x1="{PAD}" y1="{ax}" x2="{W-PAD}" y2="{ax}" stroke="{EDGE}" stroke-width="2"/>'
    body += (f'<line x1="{PAD}" y1="{ax}" x2="{nowx}" y2="{ax}" stroke="url(#au)" stroke-width="3" stroke-linecap="round" stroke-dasharray="{span:.0f}">'
             f'<animate attributeName="stroke-dashoffset" values="{span:.0f};{span:.0f};0" keyTimes="0;.12;1" dur="2.8s" fill="freeze"/></line>')
    D = 5.0
    for i, (date, title, sub) in enumerate(items):
        x, past = xs[i], i < 5
        tp = max(0.0, (x - PAD) / span) * 0.7 * D if past else 0
        body += (f'<circle cx="{x:.1f}" cy="{ax}" r="7" fill="{"url(#au)" if past else BG}" stroke="{"none" if past else DIM}" stroke-width="2"/>')
        if past:
            body += (f'<circle cx="{x:.1f}" cy="{ax}" r="7" fill="none" stroke="{A2}" stroke-width="1.5"><animate attributeName="r" values="7;20;20" keyTimes="0;.35;1" dur="{D}s" begin="{tp:.2f}s" repeatCount="indefinite"/>'
                     f'<animate attributeName="opacity" values=".8;0;0" keyTimes="0;.35;1" dur="{D}s" begin="{tp:.2f}s" repeatCount="indefinite"/></circle>')
        body += f'<text class="m" x="{x:.1f}" y="{ax+40}" text-anchor="middle" font-size="11.5" letter-spacing="1.2" fill="{DIM}">{esc(date)}</text>'
        ty = ax + 66
        for ln in title:
            body += f'<text class="s" x="{x:.1f}" y="{ty}" text-anchor="middle" font-size="16" font-weight="700" fill="{FG}">{esc(ln)}</text>'
            ty += 20
        body += f'<text class="s" x="{x:.1f}" y="{ty+4}" text-anchor="middle" font-size="12.5" fill="{MID}">{esc(sub)}</text>'
    body += (f'<circle cx="{nowx:.1f}" cy="{ax}" r="5.5" fill="{A3}"><animate attributeName="opacity" values="1;.3;1" dur="1.8s" repeatCount="indefinite"/></circle>'
             f'<text class="m" x="{nowx:.1f}" y="{ax-18}" text-anchor="middle" font-size="11.5" font-weight="700" letter-spacing="1.8" fill="{A3}">NOW</text>'
             f'<circle r="9" fill="#fff" opacity="0"><animate attributeName="cx" values="{PAD};{nowx:.1f};{nowx:.1f}" keyTimes="0;.7;1" dur="{D}s" repeatCount="indefinite"/><set attributeName="cy" to="{ax}"/>'
             f'<animate attributeName="opacity" values="0;.18;.18;0;0" keyTimes="0;.04;.66;.7;1" dur="{D}s" repeatCount="indefinite"/></circle>'
             f'<circle r="4" fill="#fff" opacity="0"><animate attributeName="cx" values="{PAD};{nowx:.1f};{nowx:.1f}" keyTimes="0;.7;1" dur="{D}s" repeatCount="indefinite"/><set attributeName="cy" to="{ax}"/>'
             f'<animate attributeName="opacity" values="0;1;1;0;0" keyTimes="0;.04;.66;.7;1" dur="{D}s" repeatCount="indefinite"/></circle>')
    write("journey.svg", frame(300, body, "Timeline of education, internships and projects"))


# ───────────────────────── activity ─────────────────────────
def week_sums(days):
    first = dt.date.fromisoformat(days[0][0])
    fs = first - dt.timedelta(days=(first.weekday() + 1) % 7)
    n = ((dt.date.fromisoformat(days[-1][0]) - fs).days // 7) + 1
    sums = [0] * n
    for ds, c in days:
        sums[(dt.date.fromisoformat(ds) - fs).days // 7] += c
    return sums


def activity(days, lc):
    days = days[-365:]
    total = sum(c for _, c in days)
    longest = run = 0
    for _, c in days:
        run = run + 1 if c > 0 else 0
        longest = max(longest, run)
    active = sum(1 for _, c in days if c > 0)
    stats = [(total, "COMMITS · 12 MONTHS"), (longest, "BEST STREAK · DAYS"), (active, "ACTIVE DAYS")]
    if lc:
        stats.append((lc["solved"].get("All", 0), "LEETCODE SOLVED"))
    else:
        stats.append((max(week_sums(days)), "BUSIEST WEEK"))
    body = kicker("ACTIVITY · LAST 12 MONTHS", right=f"SYNCED {SYNC}")
    colw = (W - 2 * PAD) / 4
    for i, (v, lab) in enumerate(stats):
        fill = "url(#au)" if i == 0 else FG
        body += (f'<text class="s" x="{PAD + i*colw:.1f}" y="150" font-size="58" font-weight="800" letter-spacing="-2" fill="{fill}">{v}</text>'
                 f'<text class="m" x="{PAD + i*colw:.1f}" y="176" font-size="11.5" letter-spacing="1.5" fill="{DIM}">{lab}</text>')
    weeks = week_sums(days)
    mx = max(weeks) or 1
    step = (W - 2 * PAD) / len(weeks)
    bw, base = step - 4.2, 336
    dim_bars = bright = ""
    for i, v in enumerate(weeks):
        h = 7 + 112 * (v / mx) ** 0.7 if v else 4
        x = PAD + i * step
        g = grow(0.15 + i * 0.03, h, base)
        dim_bars += f'<rect x="{x:.1f}" y="{base-h:.1f}" width="{bw:.1f}" height="{h:.1f}" rx="3" fill="{"url(#au)" if v else "#23233B"}" fill-opacity="{.30 if v else 1}">{g}</rect>'
        if v:
            bright += f'<rect x="{x:.1f}" y="{base-h:.1f}" width="{bw:.1f}" height="{h:.1f}" rx="3" fill="url(#au)">{g}</rect>'
    defs = (f'<linearGradient id="fd" x1="0" x2="1"><stop offset="0" stop-color="#000"/><stop offset=".5" stop-color="#fff"/><stop offset="1" stop-color="#000"/></linearGradient>'
            f'<mask id="mk" maskUnits="userSpaceOnUse" x="0" y="0" width="{W}" height="400"><rect y="0" width="240" height="400" fill="url(#fd)">'
            f'<animate attributeName="x" values="-240;{W};{W}" keyTimes="0;.8;1" dur="5.5s" begin="2.4s" repeatCount="indefinite"/></rect></mask>')
    body += dim_bars + f'<g mask="url(#mk)">{bright}</g>'
    body += (f'<text class="m" x="{PAD}" y="364" font-size="11" letter-spacing="1.4" fill="{DIM}">12 MONTHS AGO</text>'
             f'<text class="m" x="{W-PAD}" y="364" text-anchor="end" font-size="11" letter-spacing="1.4" fill="{DIM}">TODAY</text>')
    write("activity.svg", frame(396, body, f"{total} contributions in the last 12 months", defs))



# ───────────────────────── the loop ─────────────────────────
def devops_loop():
    import math
    H, cx, cy, a, DUR = 420, W / 2, 232, 300, 14.0

    def P(t):
        d = 1 + math.sin(t) ** 2
        return cx + a * math.cos(t) / d, cy + a * math.sin(t) * math.cos(t) / d

    M = 480
    pts = [P(2 * math.pi * i / M) for i in range(M + 1)]
    cum = [0.0]
    for i in range(1, len(pts)):
        cum.append(cum[-1] + math.dist(pts[i], pts[i - 1]))
    frac = lambda t: cum[min(M, int(round(t / (2 * math.pi) * M)))] / cum[-1]
    d_path = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + "Z"
    pi = math.pi
    stages = [("Plan", 5 * pi / 8), ("Code", 7 * pi / 8), ("Build", 9 * pi / 8), ("Test", 11 * pi / 8),
              ("Release", 13 * pi / 8), ("Deploy", 15 * pi / 8), ("Operate", pi / 8), ("Monitor", 3 * pi / 8)]
    col = lambda k: mix(A1, A2, k / 3.5) if k <= 3.5 else mix(A2, A3, (k - 3.5) / 3.5)
    body = kicker("THE LOOP · HOW I THINK ABOUT DELIVERY", right="CI/CD · AUTOMATION")
    body += (f'<text class="s" x="{cx-168}" y="{cy+26}" text-anchor="middle" font-size="76" font-weight="800" letter-spacing="2" fill="none" stroke="{DIM}" stroke-opacity=".55" stroke-width="1.2">DEV</text>'
             f'<text class="s" x="{cx+168}" y="{cy+26}" text-anchor="middle" font-size="76" font-weight="800" letter-spacing="2" fill="none" stroke="{DIM}" stroke-opacity=".55" stroke-width="1.2">OPS</text>')
    body += (f'<path d="{d_path}" fill="none" stroke="{EDGE}" stroke-width="5" stroke-linejoin="round"/>'
             f'<path d="{d_path}" fill="none" stroke="url(#au)" stroke-opacity=".55" stroke-width="2" stroke-dasharray="2 9" stroke-linecap="round"><animate attributeName="stroke-dashoffset" values="0;-22" dur="1.4s" repeatCount="indefinite"/></path>')
    for k, (name, t) in enumerate(stages):
        x, y = P(t)
        c = col(k)
        f = frac(t)
        # flow order index: Plan=1 ... Monitor=8
        up = y < cy
        ny, iy = (y - 20, y - 38) if up else (y + 32, y + 48)
        body += (f'<circle cx="{x:.1f}" cy="{y:.1f}" r="7.5" fill="{BG}" stroke="{c}" stroke-width="2"/>'
                 f'<circle cx="{x:.1f}" cy="{y:.1f}" r="7.5" fill="{c}" opacity="0"><animate attributeName="opacity" values="1;.35;0;0" keyTimes="0;.18;.5;1" dur="{DUR}s" begin="{f*DUR:.2f}s" repeatCount="indefinite"/></circle>'
                 f'<circle cx="{x:.1f}" cy="{y:.1f}" r="7.5" fill="none" stroke="{c}" stroke-width="1.6" opacity="0"><animate attributeName="r" values="7.5;26;26" keyTimes="0;.12;1" dur="{DUR}s" begin="{f*DUR:.2f}s" repeatCount="indefinite"/>'
                 f'<animate attributeName="opacity" values=".9;0;0" keyTimes="0;.12;1" dur="{DUR}s" begin="{f*DUR:.2f}s" repeatCount="indefinite"/></circle>'
                 f'<text class="m" x="{x:.1f}" y="{iy:.1f}" text-anchor="middle" font-size="11" letter-spacing="1.4" fill="{DIM}">0{k+1}</text>'
                 f'<text class="s" x="{x:.1f}" y="{ny:.1f}" text-anchor="middle" font-size="15.5" font-weight="700" fill="{FG}">{name}</text>')
    # comet
    trail = "".join(f'<circle r="{max(5.2-i*.33,.8):.2f}" fill="{A2 if i % 2 else A1}" opacity="{.65*(1-i/16):.2f}"><animateMotion dur="{DUR}s" repeatCount="indefinite" path="{d_path}" begin="{-i*.075:.3f}s"/></circle>' for i in range(1, 16))
    comet = (trail + f'<circle r="16" fill="#fff" opacity=".22" filter="url(#cb)"><animateMotion dur="{DUR}s" repeatCount="indefinite" path="{d_path}"/></circle>'
             f'<circle r="5.5" fill="#fff"><animateMotion dur="{DUR}s" repeatCount="indefinite" path="{d_path}"/></circle>')
    defs = '<filter id="cb" x="-200%" y="-200%" width="500%" height="500%"><feGaussianBlur stdDeviation="5"/></filter>'
    write("loop.svg", frame(H, body + comet, "The DevOps loop: plan, code, build, test, release, deploy, operate, monitor", defs))


if __name__ == "__main__":
    hero()
    marquee()
    projects()
    journey()
    devops_loop()
    if cache.get("calendar"):
        activity(cache["calendar"], cache.get("leetcode"))

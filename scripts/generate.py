#!/usr/bin/env python3
"""
Builds every graphic used by README.md as a self-contained SVG, in a dark and a
light variant (README.md swaps them with <picture>):  assets/dark/*.svg, assets/light/*.svg

  hero, link-*, toolbox, work-*, btn-*, experience, activity, footer

Static: no animation, no third-party image services. Icons are vendored in
scripts/icons (brand icons: simple-icons CC0 + devicon MIT, UI icons: Lucide ISC,
AWS services: AWS Architecture Icons, used here only to name the services I work with).

Data sources
  * GitHub contributions : GraphQL (needs GITHUB_TOKEN), falls back to the public calendar page
  * LeetCode (optional)  : public GraphQL. Shown only when data is available.
If a source fails, the last good copy in data/cache.json is used.

Edit copy, colours or the grid here, push, and the workflow redraws everything.
"""
import datetime as dt
import html
import json
import os
import re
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


def get_leetcode():
    q = """query u($username:String!){matchedUser(username:$username){profile{ranking}
      submitStatsGlobal{acSubmissionNum{difficulty count}}}}"""
    body = json.dumps({"query": q, "variables": {"username": LC_USER}}).encode()
    d = json.loads(http("https://leetcode.com/graphql", body, {
        "Content-Type": "application/json", "Referer": f"https://leetcode.com/u/{LC_USER}/"}))["data"]
    if not d.get("matchedUser"):
        raise RuntimeError("leetcode user not found")
    solved = {x["difficulty"]: x["count"] for x in d["matchedUser"]["submitStatsGlobal"]["acSubmissionNum"]}
    return {"solved": solved.get("All", 0), "ranking": d["matchedUser"]["profile"]["ranking"]}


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

# ───────────────────────── design system ─────────────────────────
# One grid, one accent, one icon style (monochrome, drawn in the text colour).
import base64

THEMES = {
    "dark":  dict(card="#0D1117", tile="#161B22", fg="#E6EDF3", mid="#9DA7B3", dim="#6E7781",
                  line="#30363D", acc="#C6FF3D", acc_text="#C6FF3D", on_acc="#0D1117"),
    "light": dict(card="#FFFFFF", tile="#F3F5F8", fg="#1F2328", mid="#59636E", dim="#818B98",
                  line="#D1D9E0", acc="#5B9A00", acc_text="#3F7A00", on_acc="#FFFFFF"),
}
SANS = "-apple-system, 'Segoe UI', 'Helvetica Neue', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"
G, P = 6, 32                       # transparent gutter around every card / inner padding
COL = 842 / 6                      # grid unit: 6 columns, so rows of 1, 2, 3 and 6 cards align exactly
FULL, HALF, THIRD, SIXTH = (COL * n - 2 * G for n in (6, 3, 2, 1))
ICONS = ROOT / "scripts" / "icons"
AVATAR = base64.b64encode((ROOT / "assets" / "avatar.png").read_bytes()).decode()
OUT = {}                           # theme -> output dir


# ── icons ──
_cache = {}


def _load(spec):
    if spec in _cache:
        return _cache[spec]
    kind, name = spec.split(":")
    raw = (ICONS / kind / f"{name}.svg").read_text()
    vb = float(re.search(r'viewBox="[\d.]+ [\d.]+ ([\d.]+) [\d.]+"', raw).group(1))
    if kind == "lu":     # stroke icon
        inner = re.sub(r"<!--.*?-->", "", raw, flags=re.S)
        inner = inner[inner.index(">") + 1:inner.rindex("</svg>")]
        res = (vb, "stroke", inner.strip())
    elif kind == "aws":  # keep only the white glyph, drop the coloured tile
        paths = re.findall(r"<path[^>]*>", raw)[1:]
        res = (vb, "fill", "".join(re.sub(r'\s*fill="[^"]*"', "", p) for p in paths))
    else:                # simple-icons / devicon: filled paths
        paths = re.findall(r"<path[^>]*>", raw)
        res = (vb, "fill", "".join(re.sub(r'\s*fill="[^"]*"', "", p) for p in paths))
    _cache[spec] = res
    return res


def icon(spec, x, y, size, color):
    vb, mode, inner = _load(spec)
    if spec.startswith("aws:"):        # glyphs sit inside a padded 64px tile: enlarge so they match the other icons
        x, y, size = x - size * .21, y - size * .21, size * 1.42
    sc = size / vb
    if mode == "stroke":
        return (f'<g transform="translate({x:.1f} {y:.1f}) scale({sc:.4f})" fill="none" stroke="{color}" '
                f'stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">{inner}</g>')
    return f'<g transform="translate({x:.1f} {y:.1f}) scale({sc:.4f})" fill="{color}">{inner}</g>'


# ── primitives ──
def esc_(s):
    return esc(s)


def txt(x, y, s, t, c="fg", size=15, weight=400, anchor="start", mono=False, ls=0, extra=""):
    fam = MONO if mono else SANS
    return (f'<text font-family="{fam}" x="{x:.1f}" y="{y}" font-size="{size}" font-weight="{weight}" '
            f'letter-spacing="{ls}" text-anchor="{anchor}" fill="{t[c]}" {extra}>{esc(s)}</text>')


def card(t, w, h, body, title, rx=14, defs=""):
    w = round(w, 3)
    cw, ch = round(w + 2 * G, 3), h + 2 * G
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{cw}" height="{ch}" viewBox="0 0 {cw} {ch}" role="img" aria-label="{esc(title)}">'
            f'<title>{esc(title)}</title><defs><clipPath id="r"><rect width="{w}" height="{h}" rx="{rx}"/></clipPath>{defs}</defs>'
            f'<g transform="translate({G} {G})"><g clip-path="url(#r)"><rect width="{w}" height="{h}" fill="{t["card"]}"/>{body}</g>'
            f'<rect x=".5" y=".5" width="{w-1}" height="{h-1}" rx="{rx}" fill="none" stroke="{t["line"]}"/></g></svg>')


def head(t, w, ic, label, right=""):
    r = txt(w - P, 43, right, t, "dim", 10.5, anchor="end", mono=True, ls=1.4) if right else ""
    return (icon(ic, P, 28, 18, t["acc_text"]) + txt(P + 28, 42, label, t, "mid", 11.5, 600, mono=True, ls=1.8) + r
            + f'<line x1="{P}" y1="66" x2="{w-P}" y2="66" stroke="{t["line"]}"/>')


def emit(name, make):
    for th, t in THEMES.items():
        (ASSETS / th).mkdir(exist_ok=True)
        (ASSETS / th / f"{name}.svg").write_text(make(t), encoding="utf-8")
    print("wrote", name)


def wrap(s, n):
    words, lines, cur = s.split(), [], ""
    for wd in words:
        if cur and len(cur) + 1 + len(wd) > n:
            lines.append(cur)
            cur = wd
        else:
            cur = f"{cur} {wd}".strip()
    return lines + [cur]


# ── 1. hero ──
def hero(t):
    w, h = FULL, 332
    facts = [("map-pin", "LOCATION", "Nashik, India"), ("graduation-cap", "EDUCATION", "B.E. AI & Data Science"),
             ("layers", "FOCUS", "Cloud · DevOps · Backend"), ("users", "COMMUNITY", "GDG Nashik")]
    xs = [P, P + 154, P + 372, P + 594]
    body = icon("lu:terminal", P, 24, 18, t["acc_text"]) + txt(P + 28, 38, "DEVUMESHH / PROFILE", t, "mid", 11.5, 600, mono=True, ls=1.8)
    # status pill (static)
    body += (f'<rect x="{w-P-142}" y="18" width="142" height="30" rx="15" fill="{t["acc"]}" fill-opacity=".12" stroke="{t["acc"]}" stroke-opacity=".5"/>'
             f'<circle cx="{w-P-142+18}" cy="33" r="4" fill="{t["acc"]}"/>' + txt(w - P - 142 + 32, 38, "Open to work", t, "fg", 13, 600))
    body += f'<line x1="{P}" y1="66" x2="{w-P}" y2="66" stroke="{t["line"]}"/>'
    # identity
    cx, cy, r = P + 58, 148, 58
    body += (f'<clipPath id="av"><circle cx="{cx}" cy="{cy}" r="{r}"/></clipPath>'
             f'<image x="{cx-r}" y="{cy-r}" width="{2*r}" height="{2*r}" href="data:image/png;base64,{AVATAR}" clip-path="url(#av)"/>'
             f'<circle cx="{cx}" cy="{cy}" r="{r+7}" fill="none" stroke="{t["line"]}"/>')
    tx = P + 148
    body += (txt(tx, 134, "Umesh Jadhav", t, "fg", 46, 800, ls=-1.8)
             + txt(tx, 166, "Cloud Native Software Engineer", t, "acc_text", 20, 650)
             + txt(tx, 198, "Final-year B.E. student, AI & Data Science · JIT Nashik (SPPU) · 2027.", t, "mid", 15)
             + txt(tx, 220, "Building cloud-native apps on AWS, with a focus on DevOps and automation.", t, "mid", 15))
    body += f'<line x1="{P}" y1="248" x2="{w-P}" y2="248" stroke="{t["line"]}"/>'
    for x, (ic, k, v) in zip(xs, facts):
        body += (f'<rect x="{x}" y="268" width="36" height="36" rx="9" fill="{t["tile"]}" stroke="{t["line"]}"/>'
                 + icon(f"lu:{ic}", x + 9, 277, 18, t["acc_text"])
                 + txt(x + 48, 281, k, t, "dim", 10, mono=True, ls=1.4) + txt(x + 48, 300, v, t, "fg", 13.5, 550))
    return card(t, w, h, body, "Umesh Jadhav, Cloud Native Software Engineer, open to work")


# ── 2. link tiles ──
def tiles(cal, lc):
    total = numbers(cal)[1] if cal else None
    items = [("linkedin", "dv:linkedin", "LinkedIn", "in/umeshjadhav09"),
             ("leetcode", "si:leetcode", "LeetCode", "DevUmeshh" + (f" · {lc['solved']} solved" if lc else "")),
             ("hackerrank", "si:hackerrank", "HackerRank", "umeshjadhav09"),
             ("github", "si:github", "GitHub", "@DevUmeshh" + (f" · {total} contributions" if total else "")),
             ("portfolio", "lu:globe", "Portfolio", "umeshportfolio-theta.vercel.app"),
             ("email", "lu:mail", "Email", "umeshrajput24196@gmail.com")]
    for key, ic, name, handle in items:
        def make(t, ic=ic, name=name, handle=handle):
            w, h = THIRD, 116
            b = (f'<rect x="22" y="20" width="40" height="40" rx="10" fill="{t["tile"]}" stroke="{t["line"]}"/>'
                 + icon(ic, 32, 30, 20, t["fg"])
                 + icon("lu:arrow-up-right", w - 42, 24, 20, t["acc_text"])
                 + txt(22, 86, name, t, "fg", 16.5, 650) + txt(22, 105, handle, t, "mid", 11, mono=True))
            return card(t, w, h, b, f"{name}: {handle}", rx=12)
        emit(f"link-{key}", make)


# ── 3. toolbox ──
TOOLS = [("LANGUAGES", [("C++", "si:cplusplus"), ("Python", "si:python"), ("JavaScript", "si:javascript"), ("SQL", "lu:database")]),
         ("FRONTEND", [("HTML5", "si:html5"), ("CSS3", "si:css"), ("React.js", "si:react"), ("Tailwind CSS", "si:tailwindcss")]),
         ("BACKEND & DATA", [("Node.js", "si:nodedotjs"), ("Express", "si:express"), ("MySQL", "si:mysql"), ("MongoDB", "si:mongodb")]),
         ("CLOUD", [("EC2", "aws:amazon-ec2"), ("S3", "aws:amazon-simple-storage-service"), ("IAM", "aws:aws-identity-and-access-management"),
                    ("CloudFront", "aws:amazon-cloud-front"), ("API Gateway", "aws:amazon-api-gateway"), ("Lambda", "aws:aws-lambda"),
                    ("DynamoDB", "aws:amazon-dynamo-db"), ("Bedrock", "aws:amazon-bedrock"), ("CloudFormation", "aws:aws-cloud-formation"),
                    ("Vercel", "si:vercel")]),
         ("DEVOPS & TOOLS", [("Linux", "si:linux"), ("Bash", "si:gnubash"), ("Git & GitHub", "si:github"), ("CI/CD", "lu:workflow"),
                             ("Docker", "si:docker"), ("Terraform", "si:terraform"), ("VS Code", "dv:vscode")])]


def chip_w(label):
    return 10 + 16 + 8 + len(label) * 7.7 + 12


def toolbox(t):
    w, y0, labw = FULL, 90, 150
    x0, maxx, gap, ch = P + labw, FULL - P, 8, 32
    body, y = head(t, w, "lu:boxes", "TOOLBOX", "BY LAYER"), y0
    for i, (label, items) in enumerate(TOOLS):
        x, lines = x0, 1
        chips = ""
        ty = y
        for name, ic in items:
            cw = chip_w(name)
            if x + cw > maxx:
                x, lines, ty = x0, lines + 1, ty + ch + gap
            chips += (f'<rect x="{x:.1f}" y="{ty}" width="{cw:.1f}" height="{ch}" rx="8" fill="{t["tile"]}" stroke="{t["line"]}"/>'
                      + icon(ic, x + 10, ty + 8, 16, t["fg"]) + txt(x + 34, ty + 21, name, t, "fg", 13, 500))
            x += cw + gap
        body += txt(P, y + 21, label, t, "mid", 10.5, 600, mono=True, ls=1.5) + chips
        y += lines * (ch + gap) - gap + 22
        if i < len(TOOLS) - 1:
            body += f'<line x1="{P}" y1="{y-4}" x2="{w-P}" y2="{y-4}" stroke="{t["line"]}"/>'
            y += 18
    return card(t, w, y + 16, body, "Toolbox grouped by layer, with icons")


# ── 4. selected work ──
PROJECTS = [("01", "JalRakshya", "Groundwater monitoring and decision support platform.", True,
             [("si:react", ""), ("si:nodedotjs", ""), ("si:mongodb", "")], "REACT / NODE.JS / MONGODB"),
            ("02", "RCAgen", "Root-cause analysis for AWS failures, powered by Amazon Bedrock.", False,
             [("aws:amazon-cloud-front", ""), ("aws:amazon-api-gateway", ""), ("aws:aws-lambda", ""), ("aws:amazon-bedrock", ""), ("aws:amazon-dynamo-db", "")],
             "CLOUDFRONT / API GATEWAY / LAMBDA / BEDROCK / DYNAMODB"),
            ("03", "IaC Sentinel", "AI-assisted Terraform drift detection with human-approved fixes.", False,
             [("si:terraform", ""), ("lu:sparkles", ""), ("lu:activity", "")], "TERRAFORM / AI / MONITORING")]


def work():
    for idx, name, desc, live, techs, cap in PROJECTS:
        def make(t, idx=idx, name=name, desc=desc, live=live, techs=techs, cap=cap):
            w, h = THIRD, 280
            b = txt(P - 8, 44, idx, t, "dim", 12, mono=True, ls=1.4)
            if live:
                b += (f'<rect x="{w-P-58}" y="28" width="58" height="22" rx="11" fill="{t["acc"]}" fill-opacity=".12" stroke="{t["acc"]}" stroke-opacity=".5"/>'
                      f'<circle cx="{w-P-58+14}" cy="39" r="3.5" fill="{t["acc"]}"/>' + txt(w - P - 58 + 24, 43, "LIVE", t, "acc_text", 10, 600, mono=True, ls=1.2))
            b += txt(P - 8, 92, name, t, "fg", 24, 750, ls=-.6)
            for j, ln in enumerate(wrap(desc, 31)):
                b += txt(P - 8, 120 + j * 21, ln, t, "mid", 14)
            b += f'<line x1="{P-8}" y1="176" x2="{w-P+8}" y2="176" stroke="{t["line"]}"/>'
            for j, (ic, _) in enumerate(techs):
                x = P - 8 + j * 40
                b += (f'<rect x="{x}" y="190" width="32" height="32" rx="8" fill="{t["tile"]}" stroke="{t["line"]}"/>' + icon(ic, x + 8, 198, 16, t["fg"]))
            for j, ln in enumerate(wrap(cap.replace(" / ", " / "), 34)[:2]):
                b += txt(P - 8, 244 + j * 14, ln, t, "dim", 9.5, mono=True, ls=.9)
            return card(t, w, h, b, f"{name}: {desc}")
        emit(f"work-{name.lower().replace(' ', '')}", make)


def buttons():
    items = [("jalrakshya-live", SIXTH, "JALRAKSHYA", "Live demo"), ("jalrakshya-code", SIXTH, "JALRAKSHYA", "Source code"),
             ("rcagen-case", THIRD, "RCAGEN", "Case study"), ("iac-code", THIRD, "IAC SENTINEL", "Source code")]
    for key, w, proj, action in items:
        def make(t, w=w, proj=proj, action=action):
            b = (txt(20, 24, proj, t, "dim", 9.5, mono=True, ls=1.3) + txt(20, 44, action, t, "fg", 14, 650)
                 + icon("lu:arrow-up-right", w - 32, 12, 16, t["acc_text"]))
            return card(t, w, 58, b, f"{proj.title()}: {action}", rx=12)
        emit(f"btn-{key}", make)


# ── 5. experience ──
def experience(t):
    w, ax = FULL, 128
    items = [("AUG – OCT 2025", ["AWS DevOps", "Engineer"], "Sumago Infotech", "lu:briefcase"),
             ("JAN – FEB 2026", ["DevOps (AWS)", "Intern"], "Arrow Technologies", "lu:briefcase"),
             ("MAR 2026", ["RCAgen +", "JalRakshya"], "Bedrock · Lambda · React", "lu:code-xml"),
             ("DEC 2026 · NOW", ["Open to work"], "Cloud native roles", "lu:sparkles")]
    col = (w - 2 * P) / 4
    body = head(t, w, "lu:briefcase", "EXPERIENCE", "AUG 2025 → NOW")
    body += f'<line x1="{P}" y1="{ax}" x2="{w-P}" y2="{ax}" stroke="{t["line"]}" stroke-width="2"/>'
    body += f'<line x1="{P}" y1="{ax}" x2="{P+3*col:.1f}" y2="{ax}" stroke="{t["mid"]}" stroke-width="2"/>'
    for i, (date, title, sub, ic) in enumerate(items):
        x, now = P + i * col, i == 3
        body += (f'<circle cx="{x+17:.1f}" cy="{ax}" r="17" fill="{t["acc"] if now else t["card"]}" stroke="{t["acc"] if now else t["mid"]}" stroke-width="2"/>'
                 + icon(ic, x + 8, ax - 9, 18, t["on_acc"] if now else t["fg"])
                 + txt(x, ax + 48, date, t, "acc_text" if now else "dim", 10.5, mono=True, ls=1.3))
        for j, ln in enumerate(title):
            body += txt(x, ax + 76 + j * 22, ln, t, "fg", 17, 650)
        body += txt(x, ax + 142, sub, t, "mid", 13.5)
    return card(t, w, ax + 176, body, "Experience timeline")


# ── 6. activity ──
def week_sums(days):
    first = dt.date.fromisoformat(days[0][0])
    start = first - dt.timedelta(days=(first.weekday() + 1) % 7)  # weeks start on Sunday
    n = ((dt.date.fromisoformat(days[-1][0]) - start).days // 7) + 1
    sums = [0] * n
    for ds, c in days:
        sums[(dt.date.fromisoformat(ds) - start).days // 7] += c
    return start, sums


def numbers(days):
    days = days[-365:]
    total = sum(c for _, c in days)
    longest = run = 0
    for _, c in days:
        run = run + 1 if c > 0 else 0
        longest = max(longest, run)
    return days, total, longest, sum(1 for _, c in days if c > 0)


def compact(n):
    return f"{n/1000:.0f}K" if n >= 100000 else f"{n:,}"


def activity(cal, lc):
    days, total, longest, active = numbers(cal)
    stats = [(f"{total:,}", "CONTRIBUTIONS", True), (longest, "BEST STREAK", False), (active, "ACTIVE DAYS", False)]
    if lc:
        stats += [(lc["solved"], "LEETCODE SOLVED", False)]
        if lc.get("ranking"):
            stats += [(compact(lc["ranking"]), "LEETCODE RANK", False)]

    def make(t):
        w, h = FULL, 322
        b = head(t, w, "lu:activity", "ACTIVITY · LAST 12 MONTHS", f"SYNCED {SYNC}")
        for i, (v, lab, acc) in enumerate(stats):
            x = P + i * 158
            b += (txt(x, 124, v, t, "acc_text" if acc else "fg", 38, 750, ls=-1.4) + txt(x, 146, lab, t, "dim", 10, mono=True, ls=1.3))
        start, weeks = week_sums(days)
        n, mx = len(weeks), (max(weeks) or 1)
        step = (w - 2 * P) / n
        base, top = 262, 174
        for i, v in enumerate(weeks):
            hh = 3 if v == 0 else 6 + (base - top - 6) * (v / mx) ** 0.65
            fill, op = (t["acc"], 0.35 + 0.65 * v / mx) if v else (t["line"], 1)
            b += f'<rect x="{P + i*step:.2f}" y="{base-hh:.1f}" width="{step-3:.2f}" height="{hh:.1f}" rx="1.5" fill="{fill}" fill-opacity="{op:.2f}"/>'
        last_m, last_x = None, -99
        for i in range(n):
            d = start + dt.timedelta(days=7 * i)
            x = P + i * step
            if d.month != last_m and x - last_x > 40:
                b += txt(x, base + 30, d.strftime("%b").upper(), t, "dim", 10, mono=True, ls=1.2)
                last_x = x
            last_m = d.month
        b += f'<line x1="{P}" y1="{base+9}" x2="{w-P}" y2="{base+9}" stroke="{t["line"]}"/>'
        return card(t, w, h, b, f"{total} GitHub contributions in the last 12 months")
    emit("activity", make)


# ── 7. footer ──
def footer(t):
    w = FULL
    b = (txt(P, 36, "Clean code, curious mind, and always building.", t, "mid", 14, extra='font-style="italic"')
         + txt(w - P, 35, f"UPDATED {SYNC} · REFRESHED DAILY", t, "dim", 10.5, anchor="end", mono=True, ls=1.3))
    return card(t, w, 62, b, "Clean code, curious mind, and always building.")


if __name__ == "__main__":
    cal, lc = cache.get("calendar"), cache.get("leetcode")
    if not cal:
        raise SystemExit("no contribution data available")
    emit("hero", hero)
    tiles(cal, lc)
    emit("toolbox", toolbox)
    work()
    buttons()
    emit("experience", experience)
    activity(cal, lc)
    emit("footer", footer)

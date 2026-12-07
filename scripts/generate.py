#!/usr/bin/env python3
"""
Builds every visual card in /assets as a self-contained SVG (no third-party
image services). Run daily by .github/workflows/refresh.yml.

Data sources
  * GitHub contributions : GraphQL (needs GITHUB_TOKEN) -> falls back to public page
  * LeetCode             : public GraphQL
If a source fails, the last good copy in data/cache.json is used.

Look: "control room" - warm black, acid lime = running, signal orange = pending.
Edit colours / copy only in this file, push, and the workflow redraws every card.
"""
import datetime as dt
import html
import json
import math
import os
import random
import re
import zlib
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

# ───────────────────────── design system ─────────────────────────
BG, SURF = "#0C0D0A", "#141611"
FG, MID, DIM, EDGE = "#F2EFE4", "#B6B8A8", "#6C705F", "#262A20"
LIME, ORG = "#C6FF3D", "#FF5A24"
W, PAD = 830, 48
SANS = "-apple-system, 'Segoe UI', 'Helvetica Neue', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"
CSS = f".s{{font-family:{SANS}}} .m{{font-family:{MONO}}}"
DOTS = ('<pattern id="dots" width="22" height="22" patternUnits="userSpaceOnUse">'
        '<circle cx="1.5" cy="1.5" r="1" fill="#fff" fill-opacity=".055"/></pattern>')


def mix(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def perimeter(w, h, rx):
    return 2 * (w - 2 * rx) + 2 * (h - 2 * rx) + 2 * math.pi * rx


def runner(w, h, rx, color, dur=9, seg=.09, begin=0):
    """A short bright dash that circles the card border forever."""
    p = perimeter(w - 1, h - 1, rx)
    return (f'<rect x=".5" y=".5" width="{w-1}" height="{h-1}" rx="{rx}" fill="none" stroke="{color}" stroke-width="1.7" '
            f'stroke-linecap="round" stroke-dasharray="{p*seg:.1f} {p*(1-seg):.1f}">'
            f'<animate attributeName="stroke-dashoffset" values="0;{-p:.1f}" dur="{dur}s" begin="{begin}s" repeatCount="indefinite"/></rect>')


def frame(h, body, title, defs="", rx=22, color=LIME):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}" role="img" aria-label="{esc(title)}">
<title>{esc(title)}</title>
<defs><clipPath id="r"><rect width="{W}" height="{h}" rx="{rx}"/></clipPath>{DOTS}{defs}</defs>
<style>{CSS}</style>
<g clip-path="url(#r)"><rect width="{W}" height="{h}" fill="{BG}"/><rect width="{W}" height="{h}" fill="url(#dots)"/>{body}</g>
<rect x=".5" y=".5" width="{W-1}" height="{h-1}" rx="{rx}" fill="none" stroke="{EDGE}"/>
{runner(W, h, rx, color)}
</svg>"""


def write(name, svg):
    (ASSETS / name).write_text(svg, encoding="utf-8")
    print("wrote", name)


def kicker(text, y=62, right=""):
    r = (f'<text class="m" x="{W-PAD}" y="{y}" text-anchor="end" font-size="12" letter-spacing="1.6" fill="{DIM}">{esc(right)}</text>' if right else "")
    cx, cy = PAD + 5, y - 4.5
    return (f'<rect x="{PAD}" y="{y-9.5}" width="10" height="10" fill="{LIME}"><animateTransform attributeName="transform" type="rotate" '
            f'from="0 {cx} {cy}" to="360 {cx} {cy}" dur="6s" repeatCount="indefinite"/></rect>'
            f'<text class="m" x="{PAD+22}" y="{y}" font-size="12.5" letter-spacing="2.4" fill="{MID}">{esc(text)}</text>{r}')


def pulse(cx, cy, r, color, dur=2):
    return (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{color}"><animate attributeName="opacity" values="1;.25;1" dur="{dur}s" repeatCount="indefinite"/></circle>'
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{color}"><animate attributeName="r" values="{r};{r*3.2:.1f};{r*3.2:.1f}" keyTimes="0;.6;1" dur="{dur}s" repeatCount="indefinite"/>'
            f'<animate attributeName="opacity" values=".7;0;0" keyTimes="0;.6;1" dur="{dur}s" repeatCount="indefinite"/></circle>')


def reveal(attr, to, delay, dur=.7, frm=0, spline=".2 .8 .2 1"):
    """SMIL tween whose resting state is the final value, so it still renders if animation is off."""
    T = delay + dur
    return (f'<animate attributeName="{attr}" values="{frm};{frm};{to}" keyTimes="0;{delay/T:.3f};1" keySplines="0 0 1 1;{spline}" '
            f'calcMode="spline" dur="{T:.2f}s" fill="freeze"/>')


def fade_in(delay, dur=.6):
    return reveal("opacity", 1, delay, dur)


def typed(x, y, text, size, delay, step=.045, fill=FG, cls="m", cw=None, extra=""):
    """Typewriter: a clip window that opens one character at a time + a blinking caret."""
    cw = cw or size * 0.6
    n = len(text)
    wtot = n * cw
    vals = ";".join(f"{i*cw:.1f}" for i in range(n + 1))
    cvals = ";".join(f"{x+i*cw:.1f}" for i in range(n + 1))
    cid = f"t{zlib.crc32(f'{x}{y}{text}'.encode()) % 99999}"
    dur = n * step
    return (f'<clipPath id="{cid}"><rect x="{x}" y="{y-size-2}" width="0" height="{size*1.6:.0f}"><animate attributeName="width" values="{vals}" calcMode="discrete" dur="{dur:.2f}s" begin="{delay}s" fill="freeze"/></rect></clipPath>'
            f'<g clip-path="url(#{cid})"><text class="{cls}" x="{x}" y="{y}" font-size="{size}" fill="{fill}" textLength="{wtot:.1f}" lengthAdjust="spacing" {extra}>{esc(text)}</text></g>'
            f'<rect x="{x}" y="{y-size+1}" width="{cw*.8:.1f}" height="{size}" fill="{LIME}" opacity="0">'
            f'<animate attributeName="x" values="{cvals}" calcMode="discrete" dur="{dur:.2f}s" begin="{delay}s" fill="freeze"/>'
            f'<set attributeName="opacity" to="1" begin="{delay}s"/>'
            f'<animate attributeName="opacity" values="1;0;1" dur=".9s" begin="{delay+dur}s" repeatCount="indefinite"/></rect>')


# ───────────────────────── hero ─────────────────────────
# 5x7 block lettering, drawn by hand so the name never depends on an installed font.
FONT = {
    "U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "J": ["00111", "00010", "00010", "00010", "00010", "10010", "01100"],
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
    "V": ["10001", "10001", "10001", "10001", "10001", "01010", "00100"],
}


def word_cells(word):
    out, x = [], 0
    for ch in word:
        for r, row in enumerate(FONT[ch]):
            for c, v in enumerate(row):
                if v == "1":
                    out.append((x + c, r))
        x += 6
    return out


def hero():
    H, P, S = 646, 20, 17
    rnd = random.Random(11)
    lines = [("UMESH", 142), ("JADHAV", 302)]
    base = scan = glitch = ""
    allc = []
    for li, (word, y0) in enumerate(lines):
        for c, r in word_cells(word):
            cx, cy = PAD + c * P + S / 2, y0 + r * P + S / 2
            allc.append((cx, cy))
            d = 0.45 + li * .6 + c * .03 + r * .05 + rnd.random() * .25
            T = d + .95
            kt = f"0;{d/T:.3f};{(d+.4)/T:.3f};1"
            h = S / 2
            base += (f'<g transform="translate({cx:.1f} {cy:.1f})"><g>'
                     f'<animateTransform attributeName="transform" type="scale" values="0;0;1.2;1" keyTimes="{kt}" dur="{T:.2f}s" fill="freeze"/>'
                     f'<rect x="{-h}" y="{-h}" width="{S}" height="{S}" rx="4" fill="{LIME}">'
                     f'<animate attributeName="fill" values="{ORG};{ORG};{ORG};{LIME}" keyTimes="{kt}" dur="{T:.2f}s" fill="freeze"/></rect>'
                     f'<rect x="{-h+3}" y="{-h+3}" width="{S-6}" height="2.6" rx="1.3" fill="{BG}" fill-opacity=".3"/></g></g>')
            scan += (f'<rect x="{cx-h:.1f}" y="{cy-h:.1f}" width="{S}" height="{S}" rx="4" fill="{FG}"/>'
                     f'<rect x="{cx-h+3:.1f}" y="{cy-h+3:.1f}" width="{S-6}" height="2.6" rx="1.3" fill="{BG}" fill-opacity=".3"/>')
    for cx, cy in rnd.sample(allc, 12):                      # "pods" that randomly restart
        dur, b = rnd.uniform(4.5, 8), rnd.uniform(4, 9)
        glitch += (f'<rect x="{cx-S/2:.1f}" y="{cy-S/2:.1f}" width="{S}" height="{S}" rx="4" fill="{ORG}" opacity="0">'
                   f'<animate attributeName="opacity" values="0;0;1;0;1;0;0" keyTimes="0;.55;.58;.62;.66;.72;1" dur="{dur:.1f}s" begin="{b:.1f}s" repeatCount="indefinite"/></rect>')

    defs = (f'<linearGradient id="sg" x1="0" x2="1"><stop offset="0" stop-color="#000"/><stop offset=".5" stop-color="#fff"/><stop offset="1" stop-color="#000"/></linearGradient>'
            f'<mask id="sm" maskUnits="userSpaceOnUse" x="0" y="0" width="{W}" height="{H}"><rect x="-260" y="100" width="240" height="360" fill="url(#sg)" transform="skewX(-18)">'
            f'<animate attributeName="x" values="-260;{W+140};{W+140}" keyTimes="0;.5;1" dur="7s" begin="3.6s" repeatCount="indefinite"/></rect></mask>')

    # top bar
    bar = (f'<rect x="{PAD}" y="28" width="34" height="34" rx="9" fill="{LIME}"/>'
           f'<text class="s" x="{PAD+17}" y="51" text-anchor="middle" font-size="15" font-weight="900" fill="{BG}">UJ</text>'
           f'<text class="m" x="{PAD+48}" y="50" font-size="14" letter-spacing="1" fill="{FG}">@DevUmeshh</text>'
           f'<rect x="{W-PAD-170}" y="28" width="170" height="34" rx="17" fill="{LIME}" fill-opacity=".08" stroke="{LIME}" stroke-opacity=".6"/>'
           + pulse(W - PAD - 146, 45, 4.5, LIME) +
           f'<text class="m" x="{W-PAD-130}" y="50" font-size="12.5" font-weight="700" letter-spacing="1.8" fill="{LIME}">OPEN TO WORK</text>')

    # terminal line
    term = (f'<text class="m" x="{PAD}" y="116" font-size="14" fill="{LIME}">$</text>'
            + typed(PAD + 18, 116, "systemctl status umesh", 14, .25, .05, MID, cw=8.4)
            + f'<g opacity="0">{pulse(W-PAD-160, 111, 3.5, LIME, 2.4)}'
              f'<text class="m" x="{W-PAD}" y="116" text-anchor="end" font-size="12.5" letter-spacing="1.2" fill="{LIME}">active (running)</text>'
              f'<set attributeName="opacity" to="1" begin="1.7s"/></g>')

    # orbit instrument in the empty corner next to "UMESH"
    ox, oy = 716, 208
    orb = f'<g opacity="0"><set attributeName="opacity" to="1" begin="1.2s"/>'
    for r, col, dur, rev in ((64, LIME, 9, 1), (44, ORG, 6, -1), (25, FG, 3.6, 1)):
        orb += (f'<circle cx="{ox}" cy="{oy}" r="{r}" fill="none" stroke="{DIM}" stroke-opacity=".55" stroke-dasharray="2 6"/>'
                f'<g><animateTransform attributeName="transform" type="rotate" from="0 {ox} {oy}" to="{360*rev} {ox} {oy}" dur="{dur}s" repeatCount="indefinite"/>'
                f'<rect x="{ox+r-4}" y="{oy-4}" width="8" height="8" rx="2" fill="{col}"/></g>')
    orb += (f'<rect x="{ox-7}" y="{oy-7}" width="14" height="14" rx="3" fill="{LIME}"><animate attributeName="opacity" values="1;.35;1" dur="1.6s" repeatCount="indefinite"/></rect>'
            f'<text class="m" x="{ox}" y="{oy+92}" text-anchor="middle" font-size="10.5" letter-spacing="2" fill="{DIM}">CLOUD NATIVE</text></g>')

    # role: highlighter block + words
    role = (f'<rect x="{PAD}" y="466" width="284" height="54" rx="6" fill="{LIME}">' + reveal("width", 284, 2.5, .6) + '</rect>'
            f'<text class="s" x="{PAD+14}" y="503" font-size="36" font-weight="900" letter-spacing="-.5" textLength="256" lengthAdjust="spacingAndGlyphs" fill="{BG}" opacity="0">Cloud Native' + fade_in(2.9, .3) + '</text>'
            f'<text class="s" x="{PAD+302}" y="503" font-size="36" font-weight="900" letter-spacing="-.5" textLength="368" lengthAdjust="spacingAndGlyphs" fill="{FG}" opacity="0">Software Engineer' + fade_in(3.1, .5) +
            f'<animate attributeName="x" values="{PAD+320};{PAD+302}" dur=".5s" begin="3.1s" fill="freeze"/></text>')

    # stack tokens that light up one by one
    toks = ["AWS", "LINUX", "CI/CD", "TERRAFORM", "DOCKER", "PYTHON", "REACT", "C++"]
    x, tk = PAD, ""
    for i, t in enumerate(toks):
        w = len(t) * 8.6
        a = i * .11 + .02
        tk += (f'<text class="m" x="{x:.1f}" y="560" font-size="12.5" letter-spacing="1.2" textLength="{w:.1f}" lengthAdjust="spacing" fill="{DIM}">{esc(t)}'
               f'<animate attributeName="fill" values="{DIM};{DIM};{LIME};{DIM};{DIM}" keyTimes="0;{a:.3f};{a+.04:.3f};{a+.11:.3f};1" dur="6s" begin="3.5s" repeatCount="indefinite"/></text>')
        x += w + 20
        if i < len(toks) - 1:
            tk += f'<text class="m" x="{x-14:.1f}" y="560" font-size="12.5" fill="{EDGE}">/</text>'

    # heartbeat
    pts, x0 = [f"M{PAD} 604"], PAD
    for gap in (110, 130, 90, 120):
        pts.append(f"H{x0+gap}")
        x0 += gap
        pts.append("l8 -7 l8 7 l6 0 l8 -30 l12 50 l8 -26 l8 6 l6 0")
        x0 += 64
    pts.append(f"H{W-PAD}")
    hb = " ".join(pts)
    beat = (f'<path d="{hb}" fill="none" stroke="{EDGE}" stroke-width="2" stroke-linejoin="round"/>'
            f'<path d="{hb}" pathLength="1000" fill="none" stroke="{LIME}" stroke-opacity=".28" stroke-width="7" stroke-linejoin="round" stroke-linecap="round" stroke-dasharray="90 910"><animate attributeName="stroke-dashoffset" values="90;-1000" dur="3.4s" repeatCount="indefinite"/></path>'
            f'<path d="{hb}" pathLength="1000" fill="none" stroke="{LIME}" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round" stroke-dasharray="90 910"><animate attributeName="stroke-dashoffset" values="90;-1000" dur="3.4s" repeatCount="indefinite"/></path>'
            f'<text class="m" x="{PAD}" y="632" font-size="10.5" letter-spacing="2" fill="{DIM}">ALL SYSTEMS NOMINAL</text>'
            f'<text class="m" x="{W-PAD}" y="632" text-anchor="end" font-size="10.5" letter-spacing="2" fill="{DIM}">NASHIK · IN · OPEN TO WORK</text>')

    scanline = (f'<rect x="0" y="0" width="{W}" height="2" fill="{LIME}" opacity=".07"><animate attributeName="y" values="-4;{H};{H}" keyTimes="0;.7;1" dur="8s" repeatCount="indefinite"/></rect>')
    body = (scanline + bar + term + orb + base + f'<g mask="url(#sm)">{scan}</g>' + glitch + role + tk + beat)
    write("hero.svg", frame(H, body, "Umesh Jadhav, Cloud Native Software Engineer", defs))


# ───────────────────────── stack: crossing caution tapes ─────────────────────────
def stack():
    H, cx, cy = 232, W / 2, 120
    A = ["AWS", "EC2", "S3", "IAM", "CLOUDFRONT", "API GATEWAY", "LAMBDA", "DYNAMODB", "BEDROCK", "TERRAFORM", "DOCKER", "LINUX", "GIT", "CI/CD"]
    B = ["C++", "PYTHON", "JAVASCRIPT", "REACT", "NODE.JS", "MYSQL", "MONGODB", "TAILWIND", "HTML5", "CSS3"]
    defs = '<filter id="sh" x="-5%" y="-40%" width="110%" height="190%"><feDropShadow dx="0" dy="7" stdDeviation="6" flood-color="#000" flood-opacity=".55"/></filter>'
    out = ""

    def tape(tid, items, angle, col, direction, speed, shadow):
        nonlocal defs
        fs, gap = 22, 44
        ws = [len(t) * fs * .64 for t in items]
        period = sum(ws) + gap * len(items)
        x0 = -W / 2 - 160
        defs += (f'<pattern id="hz{tid}" width="14" height="14" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="7" height="14" fill="{BG}"/><rect x="7" width="7" height="14" fill="{col}"/></pattern>'
                 f'<clipPath id="tc{tid}"><rect x="{x0}" y="-30" width="{W+320}" height="60"/></clipPath>')

        def strip(off):
            x, s = x0 + off, ""
            for t, w in zip(items, ws):
                s += (f'<text class="s" x="{x:.1f}" y="8" font-size="{fs}" font-weight="900" letter-spacing="1" textLength="{w:.1f}" lengthAdjust="spacingAndGlyphs" fill="{BG}">{esc(t)}</text>'
                      f'<path d="M{x+w+gap/2:.1f} -7 l3.2 7 l7 3.2 l-7 3.2 l-3.2 7 l-3.2 -7 l-7 -3.2 l7 -3.2z" fill="{BG}"/>')
                x += w + gap
            return s
        a, b = (0, -period) if direction < 0 else (-period, 0)
        shf = ' filter="url(#sh)"' if shadow else ''
        return (f'<g transform="translate({cx} {cy}) rotate({angle})"{shf}>'
                f'<rect x="{x0}" y="-29" width="{W+320}" height="58" fill="{col}"/>'
                f'<rect x="{x0}" y="-29" width="{W+320}" height="7" fill="url(#hz{tid})"/><rect x="{x0}" y="22" width="{W+320}" height="7" fill="url(#hz{tid})"/>'
                f'<g clip-path="url(#tc{tid})"><g><animateTransform attributeName="transform" type="translate" from="{a} 0" to="{b} 0" dur="{period/speed:.1f}s" repeatCount="indefinite"/>'
                f'{strip(0)}{strip(period)}{strip(-period)}</g></g></g>')

    out += tape("a", A, -4.2, LIME, -1, 46, False)
    out += tape("b", B, 4.2, ORG, 1, 40, True)
    out = kicker("TOOLBOX", 40, "CLOUD · BACKEND · FRONTEND") + out
    write("stack.svg", frame(H, out, "Tech stack: AWS, Terraform, Docker, Linux, CI/CD, Python, React, C++", defs, color=ORG))


# ───────────────────────── projects ─────────────────────────
def projects():
    items = [("01", "JalRakshya", "Groundwater monitoring & decision support", ["REACT", "NODE", "MONGODB"], "LIVE", LIME),
             ("02", "RCAgen", "Root-cause analysis for AWS failures", ["BEDROCK", "LAMBDA", "DYNAMODB"], "", ORG),
             ("03", "IaC Sentinel", "AI-assisted Terraform drift detection", ["TERRAFORM", "AI", "MONITORING"], "", LIME)]
    top, rh = 96, 138
    body = kicker("SELECTED WORK", 62, "THINGS I SHIPPED")
    defs = f'<clipPath id="lc"><rect x="0" y="0" width="{W}" height="700"/></clipPath>'
    for i, (n, name, desc, tech, tag, col) in enumerate(items):
        y = top + i * rh
        body += (f'<line x1="{PAD}" y1="{y}" x2="{W-PAD}" y2="{y}" stroke="{EDGE}"/>'
                 f'<rect x="{PAD-14}" y="{y+2}" width="{W-2*PAD+28}" height="{rh-4}" rx="10" fill="{FG}" opacity="0"><animate attributeName="opacity" values="0;0;.045;0;0" keyTimes="0;{(i*1.3)/7:.3f};{(i*1.3+.8)/7:.3f};{(i*1.3+1.8)/7:.3f};1" dur="7s" repeatCount="indefinite"/></rect>'
                 f'<g clip-path="url(#lc)"><rect x="{PAD-220}" y="{y-1}" width="220" height="2" fill="{col}" opacity=".9"><animate attributeName="x" values="{PAD-220};{W-PAD};{W-PAD}" keyTimes="0;.5;1" dur="7s" begin="{i*1.3:.1f}s" repeatCount="indefinite"/></rect></g>'
                 f'<text class="s" x="{PAD}" y="{y+96}" font-size="76" font-weight="900" letter-spacing="-3" fill="none" stroke="{col}" stroke-width="1.3" stroke-opacity=".85">{n}'
                 f'<animate attributeName="stroke-opacity" values=".85;.3;.85" dur="{3+i}s" repeatCount="indefinite"/></text>'
                 f'<text class="s" x="{PAD+118}" y="{y+62}" font-size="40" font-weight="900" letter-spacing="-1.2" fill="{FG}">{esc(name)}</text>'
                 f'<text class="s" x="{PAD+119}" y="{y+86}" font-size="14.5" fill="{MID}">{esc(desc)}</text>')
        cx = PAD + 119
        for k, t in enumerate(tech):
            w = len(t) * 7.4 + 22
            a = (k * .55 + i * .3) / 5
            body += (f'<rect x="{cx:.1f}" y="{y+99}" width="{w:.1f}" height="23" rx="11.5" fill="none" stroke="{EDGE}"/>'
                     f'<rect x="{cx:.1f}" y="{y+99}" width="{w:.1f}" height="23" rx="11.5" fill="{col}" opacity="0"><animate attributeName="opacity" values="0;0;.95;0;0" keyTimes="0;{a:.3f};{a+.05:.3f};{a+.16:.3f};1" dur="5s" repeatCount="indefinite"/></rect>'
                     f'<text class="m" x="{cx+11:.1f}" y="{y+114.5}" font-size="11" letter-spacing=".8" textLength="{w-22:.1f}" lengthAdjust="spacing" fill="{MID}">{t}'
                     f'<animate attributeName="fill" values="{MID};{MID};{BG};{MID};{MID}" keyTimes="0;{a:.3f};{a+.03:.3f};{a+.16:.3f};1" dur="5s" repeatCount="indefinite"/></text>')
            cx += w + 8
        if tag:
            body += pulse(W - PAD - 54, y + 34, 4, col) + f'<text class="m" x="{W-PAD}" y="{y+38}" text-anchor="end" font-size="12" font-weight="700" letter-spacing="1.8" fill="{col}">{tag}</text>'
        ax, ay = W - PAD - 34, y + 88
        body += (f'<g><animateTransform attributeName="transform" type="translate" values="0 0;5 -5;0 0" dur="2.2s" begin="{i*.4:.1f}s" repeatCount="indefinite" calcMode="spline" keySplines=".4 0 .2 1;.4 0 .2 1" keyTimes="0;.5;1"/>'
                 f'<path d="M{ax} {ay} L{ax+30} {ay-30} M{ax+8} {ay-30} H{ax+30} V{ay-8}" fill="none" stroke="{col}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/></g>')
    y = top + 3 * rh
    body += f'<line x1="{PAD}" y1="{y}" x2="{W-PAD}" y2="{y}" stroke="{EDGE}"/>'
    write("projects.svg", frame(y + 34, body, "Selected work: JalRakshya, RCAgen, IaC Sentinel", defs, color=ORG))


# ───────────────────────── journey ─────────────────────────
def journey():
    items = [("AUG - OCT 2025", ["AWS DevOps", "Engineer"], "Sumago Infotech"),
             ("JAN - FEB 2026", ["DevOps (AWS)", "Intern"], "Arrow Technologies"),
             ("MAR 2026", ["RCAgen +", "JalRakshya"], "Bedrock · Lambda · React"),
             ("DEC 2026 · NOW", ["Open to work"], "Cloud native roles")]
    H, ax = 292, 150
    colw = (W - 2 * PAD) / 4
    xs = [PAD + colw / 2 + i * colw for i in range(4)]
    x1 = xs[-1]
    span = x1 - PAD
    D = 6.0
    ticks = "".join(f"M{x:.0f} {ax-5} v10" for x in range(PAD, int(x1) + 1, 14))
    body = kicker("JOURNEY", 62, "PIPELINE · PASSING")
    body += (f'<line x1="{PAD}" y1="{ax}" x2="{W-PAD}" y2="{ax}" stroke="{EDGE}" stroke-width="2"/>'
             f'<path d="{ticks}" stroke="{DIM}" stroke-opacity=".55" stroke-width="1"/>'
             f'<line x1="{PAD}" y1="{ax}" x2="{x1}" y2="{ax}" stroke="{LIME}" stroke-width="3.5" stroke-linecap="round" stroke-dasharray="{span:.0f}">'
             f'<animate attributeName="stroke-dashoffset" values="{span:.0f};{span:.0f};0" keyTimes="0;.1;1" dur="2.6s" fill="freeze"/></line>')
    for i, (date, title, sub) in enumerate(items):
        x, last = xs[i], i == 3
        col = ORG if last else LIME
        tp = max(0.0, (x - PAD) / span) * .72 * D
        body += (f'<g transform="translate({x:.1f} {ax}) rotate(45)"><rect x="-8" y="-8" width="16" height="16" rx="3" fill="{col}">'
                 f'<animate attributeName="opacity" values="1;.35;1" dur="1.8s" repeatCount="indefinite"/></rect></g>' if last else
                 f'<g transform="translate({x:.1f} {ax}) rotate(45)"><rect x="-8" y="-8" width="16" height="16" rx="3" fill="{col}"/></g>')
        body += (
                 f'<circle cx="{x:.1f}" cy="{ax}" r="10" fill="none" stroke="{col}" stroke-width="1.5" opacity="0"><animate attributeName="r" values="10;32;32" keyTimes="0;.35;1" dur="{D}s" begin="{tp:.2f}s" repeatCount="indefinite"/>'
                 f'<animate attributeName="opacity" values=".8;0;0" keyTimes="0;.35;1" dur="{D}s" begin="{tp:.2f}s" repeatCount="indefinite"/></circle>')
        body += f'<text class="m" x="{x:.1f}" y="{ax-30}" text-anchor="middle" font-size="11.5" letter-spacing="1.4" font-weight="{700 if last else 400}" fill="{ORG if last else DIM}">{esc(date)}</text>'
        ty = ax + 46
        for ln in title:
            body += f'<text class="s" x="{x:.1f}" y="{ty}" text-anchor="middle" font-size="19" font-weight="900" letter-spacing="-.3" fill="{FG}">{esc(ln)}</text>'
            ty += 23
        body += f'<text class="s" x="{x:.1f}" y="{ty+4}" text-anchor="middle" font-size="12.5" fill="{MID}">{esc(sub)}</text>'
    body += (f'<g><animateMotion dur="{D}s" repeatCount="indefinite" path="M{PAD} {ax} H{x1:.1f}" keyPoints="0;1;1" keyTimes="0;.72;1" calcMode="linear"/>'
             f'<circle r="12" fill="{LIME}" opacity=".25"/><circle r="4.5" fill="{FG}"/><animate attributeName="opacity" values="1;1;0;0" keyTimes="0;.7;.74;1" dur="{D}s" repeatCount="indefinite"/></g>')
    write("journey.svg", frame(H, body, "Timeline: DevOps engineer, DevOps intern, RCAgen and JalRakshya, open to work", color=ORG))


# ───────────────────────── activity ─────────────────────────
def grow(i_delay, h, base):
    T = i_delay + .7
    kt = f"0;{i_delay/T:.3f};1"
    sp = "0 0 1 1;.2 .8 .2 1"
    return (f'<animate attributeName="height" values="0;0;{h:.1f}" keyTimes="{kt}" keySplines="{sp}" calcMode="spline" dur="{T:.2f}s" fill="freeze"/>'
            f'<animate attributeName="y" values="{base};{base};{base-h:.1f}" keyTimes="{kt}" keySplines="{sp}" calcMode="spline" dur="{T:.2f}s" fill="freeze"/>')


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
    stats.append((lc["solved"].get("All", 0), "LEETCODE SOLVED") if lc else (max(week_sums(days)), "BUSIEST WEEK"))
    body = kicker("ACTIVITY · LAST 12 MONTHS", 62, f"SYNCED {SYNC}")
    colw = (W - 2 * PAD) / 4
    for i, (v, lab) in enumerate(stats):
        body += (f'<text class="s" x="{PAD + i*colw:.1f}" y="152" font-size="60" font-weight="900" letter-spacing="-2.5" fill="{LIME if i == 0 else FG}">{v}</text>'
                 f'<text class="m" x="{PAD + i*colw:.1f}" y="178" font-size="11.5" letter-spacing="1.5" fill="{DIM}">{lab}</text>')
    weeks = week_sums(days)
    mx = max(weeks) or 1
    pk = weeks.index(mx)
    step = (W - 2 * PAD) / len(weeks)
    bw, base = step - 4.2, 338
    dim_bars = bright = ""
    for i, v in enumerate(weeks):
        h = 7 + 112 * (v / mx) ** .7 if v else 4
        x = PAD + i * step
        g = grow(.15 + i * .03, h, base)
        c = ORG if i == pk else LIME
        dim_bars += f'<rect x="{x:.1f}" y="{base-h:.1f}" width="{bw:.1f}" height="{h:.1f}" rx="3" fill="{c if v else "#1D2018"}" fill-opacity="{.34 if v else 1}">{g}</rect>'
        if v:
            bright += f'<rect x="{x:.1f}" y="{base-h:.1f}" width="{bw:.1f}" height="{h:.1f}" rx="3" fill="{c}">{g}</rect>'
    defs = (f'<linearGradient id="fd" x1="0" x2="1"><stop offset="0" stop-color="#000"/><stop offset=".5" stop-color="#fff"/><stop offset="1" stop-color="#000"/></linearGradient>'
            f'<mask id="mk" maskUnits="userSpaceOnUse" x="0" y="0" width="{W}" height="400"><rect y="0" width="240" height="400" fill="url(#fd)">'
            f'<animate attributeName="x" values="-240;{W};{W}" keyTimes="0;.8;1" dur="5.5s" begin="2.4s" repeatCount="indefinite"/></rect></mask>')
    body += dim_bars + f'<g mask="url(#mk)">{bright}</g>'
    body += (f'<text class="m" x="{PAD}" y="366" font-size="11" letter-spacing="1.4" fill="{DIM}">12 MONTHS AGO</text>'
             f'<text class="m" x="{W-PAD}" y="366" text-anchor="end" font-size="11" letter-spacing="1.4" fill="{DIM}">TODAY</text>')
    write("activity.svg", frame(398, body, f"{total} contributions in the last 12 months", defs))


# ───────────────────────── the loop ─────────────────────────
def devops_loop():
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
    col = lambda k: mix(LIME, ORG, k / 7)
    body = kicker("THE LOOP · HOW I THINK ABOUT DELIVERY", 62, "CI/CD · AUTOMATION")
    for tx, word in ((cx - 168, "DEV"), (cx + 168, "OPS")):
        body += f'<text class="s" x="{tx}" y="{cy+26}" text-anchor="middle" font-size="76" font-weight="900" letter-spacing="2" fill="none" stroke="{DIM}" stroke-opacity=".5" stroke-width="1.2">{word}</text>'
    body += (f'<path d="{d_path}" fill="none" stroke="{EDGE}" stroke-width="5" stroke-linejoin="round"/>'
             f'<path d="{d_path}" fill="none" stroke="{LIME}" stroke-opacity=".5" stroke-width="2" stroke-dasharray="2 9" stroke-linecap="round"><animate attributeName="stroke-dashoffset" values="0;-22" dur="1.4s" repeatCount="indefinite"/></path>')
    for k, (name, t) in enumerate(stages):
        x, y = P(t)
        c, f = col(k), frac(t)
        up = y < cy
        ny, iy = (y - 20, y - 38) if up else (y + 32, y + 48)
        body += (f'<rect x="{x-7:.1f}" y="{y-7:.1f}" width="14" height="14" rx="3" fill="{BG}" stroke="{c}" stroke-width="2"/>'
                 f'<rect x="{x-7:.1f}" y="{y-7:.1f}" width="14" height="14" rx="3" fill="{c}" opacity="0"><animate attributeName="opacity" values="1;.35;0;0" keyTimes="0;.18;.5;1" dur="{DUR}s" begin="{f*DUR:.2f}s" repeatCount="indefinite"/></rect>'
                 f'<circle cx="{x:.1f}" cy="{y:.1f}" r="8" fill="none" stroke="{c}" stroke-width="1.6" opacity="0"><animate attributeName="r" values="8;28;28" keyTimes="0;.12;1" dur="{DUR}s" begin="{f*DUR:.2f}s" repeatCount="indefinite"/>'
                 f'<animate attributeName="opacity" values=".9;0;0" keyTimes="0;.12;1" dur="{DUR}s" begin="{f*DUR:.2f}s" repeatCount="indefinite"/></circle>'
                 f'<text class="m" x="{x:.1f}" y="{iy:.1f}" text-anchor="middle" font-size="11" letter-spacing="1.4" fill="{DIM}">0{k+1}</text>'
                 f'<text class="s" x="{x:.1f}" y="{ny:.1f}" text-anchor="middle" font-size="15.5" font-weight="800" fill="{FG}">{name}</text>')
    trail = "".join(f'<circle r="{max(5.2-i*.33,.8):.2f}" fill="{ORG if i % 2 else LIME}" opacity="{.7*(1-i/16):.2f}"><animateMotion dur="{DUR}s" repeatCount="indefinite" path="{d_path}" begin="{-i*.075:.3f}s"/></circle>' for i in range(1, 16))
    comet = (trail + f'<circle r="16" fill="{LIME}" opacity=".25" filter="url(#cb)"><animateMotion dur="{DUR}s" repeatCount="indefinite" path="{d_path}"/></circle>'
             f'<circle r="5.5" fill="{FG}"><animateMotion dur="{DUR}s" repeatCount="indefinite" path="{d_path}"/></circle>')
    defs = '<filter id="cb" x="-200%" y="-200%" width="500%" height="500%"><feGaussianBlur stdDeviation="5"/></filter>'
    write("loop.svg", frame(H, body + comet, "The DevOps loop: plan, code, build, test, release, deploy, operate, monitor", defs, color=ORG))


# ───────────────────────── socials ─────────────────────────
TW, TH = 264, 150


def hexpts(cx, cy, r, rot=30):
    return " ".join(f"{cx + r*math.cos(math.radians(rot + 60*k)):.1f},{cy + r*math.sin(math.radians(rot + 60*k)):.1f}" for k in range(6))


def art_linkedin(c):
    cx, cy = 198, 52
    nodes = [(150, 26), (244, 24), (148, 76), (242, 80)]
    s = ""
    for i, (x, y) in enumerate(nodes):
        s += (f'<line x1="{cx}" y1="{cy}" x2="{x}" y2="{y}" stroke="{DIM}" stroke-opacity=".7"/>'
              f'<circle r="2.6" fill="{FG}"><animateMotion dur="2.2s" begin="{i*.55:.2f}s" repeatCount="indefinite" path="M{cx} {cy} L{x} {y}"/></circle>'
              f'<circle cx="{x}" cy="{y}" r="6" fill="{SURF}" stroke="{FG}" stroke-width="1.6"><animate attributeName="stroke" values="{FG};{FG};{ORG};{FG}" keyTimes="0;.35;.5;1" dur="2.2s" begin="{i*.55:.2f}s" repeatCount="indefinite"/></circle>')
    s += (f'<circle cx="{cx}" cy="{cy}" r="17" fill="{c}"/><circle cx="{cx}" cy="{cy}" r="17" fill="none" stroke="{c}"><animate attributeName="r" values="17;36;36" keyTimes="0;.6;1" dur="2.2s" repeatCount="indefinite"/>'
          f'<animate attributeName="opacity" values=".8;0;0" keyTimes="0;.6;1" dur="2.2s" repeatCount="indefinite"/></circle>'
          f'<text class="s" x="{cx}" y="{cy+6.5}" text-anchor="middle" font-size="19" font-weight="900" fill="{BG}">in</text>')
    return s


def art_leetcode(c):
    s = ""
    for i, (lab, col, hi) in enumerate((("E", LIME, 94), ("M", ORG, 62), ("H", FG, 30))):
        y = 28 + i * 21
        w = 86
        s += (f'<text class="m" x="132" y="{y+9.5}" font-size="10" fill="{DIM}">{lab}</text>'
              f'<rect x="146" y="{y}" width="{w}" height="12" rx="6" fill="#1D2018"/>'
              f'<rect x="146" y="{y}" width="{w*hi/100:.0f}" height="12" rx="6" fill="{col}">'
              f'<animate attributeName="width" values="{w*.1:.0f};{w*hi/100:.0f};{w*hi/100:.0f};{w*.1:.0f}" keyTimes="0;.45;.85;1" calcMode="spline" keySplines=".2 .8 .2 1;0 0 1 1;.6 0 .4 1" dur="4s" begin="{i*.35:.2f}s" repeatCount="indefinite"/></rect>')
    s += (f'<text class="m" x="244" y="20" text-anchor="end" font-size="13" font-weight="700" fill="{c}">{{ }}<animate attributeName="opacity" values="1;.3;1" dur="1.4s" repeatCount="indefinite"/></text>')
    return s


def art_hackerrank(c):
    cx, cy = 198, 52
    s = ""
    for i in range(3):
        s += (f'<g transform="translate({cx} {cy})"><g><animateTransform attributeName="transform" type="scale" values="1;2.6;2.6" keyTimes="0;.7;1" dur="3s" begin="{i}s" repeatCount="indefinite"/>'
              f'<polygon points="{hexpts(0,0,20)}" fill="none" stroke="{c}" stroke-width="1.6"><animate attributeName="opacity" values=".9;0;0" keyTimes="0;.7;1" dur="3s" begin="{i}s" repeatCount="indefinite"/>'
              f'<animate attributeName="stroke-width" values="1.6;.5;.5" keyTimes="0;.7;1" dur="3s" begin="{i}s" repeatCount="indefinite"/></polygon></g></g>')
    s += (f'<polygon points="{hexpts(cx,cy,22)}" fill="{c}"/>'
          f'<text class="m" x="{cx}" y="{cy+5.5}" text-anchor="middle" font-size="15" font-weight="900" fill="{BG}">&lt;/&gt;</text>'
          f'<g><animateTransform attributeName="transform" type="rotate" from="0 {cx} {cy}" to="360 {cx} {cy}" dur="8s" repeatCount="indefinite"/><rect x="{cx+36}" y="{cy-3}" width="6" height="6" rx="1.5" fill="{ORG}"/></g>')
    return s


def art_github(c, days):
    rnd = random.Random(5)
    allv = [d[1] for d in (days or [])]
    if len(allv) >= 55:
        best = max(range(len(allv) - 54), key=lambda i: sum(allv[i:i + 55]))
        vals = allv[best:best + 55]
    else:
        vals = [rnd.choice([0, 1, 2, 3, 5, 8]) for _ in range(55)]
    pal = ["#1D2018", "#34430F", "#6B8E1A", "#A4DA2B", LIME]
    lvl = lambda v: 0 if v == 0 else 1 if v <= 2 else 2 if v <= 5 else 3 if v <= 9 else 4
    s = ""
    for i, v in enumerate(vals):
        col, row = i // 5, i % 5
        x, y = 128 + col * 11.2, 18 + row * 11.2
        L = lvl(v)
        d = (col * .09 + row * .03)
        T = d + .5
        s += (f'<rect x="{x:.1f}" y="{y:.1f}" width="8.6" height="8.6" rx="2" fill="{pal[L]}" opacity="0"><animate attributeName="opacity" values="0;0;1" keyTimes="0;{d/T:.3f};1" dur="{T:.2f}s" fill="freeze"/></rect>')
    s += (f'<defs><linearGradient id="gg" x1="0" x2="1"><stop offset="0" stop-color="#000"/><stop offset=".5" stop-color="#fff"/><stop offset="1" stop-color="#000"/></linearGradient>'
          f'<mask id="gm"><rect x="0" y="0" width="38" height="150" fill="url(#gg)"><animate attributeName="x" values="110;250;250" keyTimes="0;.6;1" dur="3.2s" begin="1.2s" repeatCount="indefinite"/></rect></mask></defs>'
          f'<g mask="url(#gm)">')
    for i, v in enumerate(vals):
        if v:
            col, row = i // 5, i % 5
            s += f'<rect x="{128+col*11.2:.1f}" y="{18+row*11.2:.1f}" width="8.6" height="8.6" rx="2" fill="{FG}"/>'
    s += '</g>'
    return s


def art_portfolio(c):
    s = (f'<rect x="130" y="14" width="118" height="72" rx="8" fill="#10120D" stroke="{EDGE}" stroke-width="1.4"/>'
         f'<line x1="130" y1="28" x2="248" y2="28" stroke="{EDGE}"/>'
         f'<circle cx="140" cy="21" r="2.4" fill="{ORG}"/><circle cx="148" cy="21" r="2.4" fill="{c}"/><circle cx="156" cy="21" r="2.4" fill="{DIM}"/>'
         f'<rect x="140" y="36" width="60" height="22" rx="4" fill="{c}"><animate attributeName="width" values="8;60;60;8" keyTimes="0;.3;.85;1" dur="5s" repeatCount="indefinite"/></rect>'
         f'<rect x="206" y="36" width="32" height="10" rx="3" fill="{FG}" fill-opacity=".25"/><rect x="206" y="50" width="32" height="8" rx="3" fill="{FG}" fill-opacity=".14"/>'
         f'<rect x="140" y="64" width="26" height="14" rx="3" fill="{FG}" fill-opacity=".18"/><rect x="170" y="64" width="26" height="14" rx="3" fill="{FG}" fill-opacity=".18"/><rect x="200" y="64" width="38" height="14" rx="3" fill="{ORG}" fill-opacity=".9"><animate attributeName="opacity" values=".3;1;.3" dur="5s" repeatCount="indefinite"/></rect>'
         f'<g><animateMotion dur="5s" repeatCount="indefinite" path="M150 82 L176 48 L218 70 L218 70" keyTimes="0;.4;.8" calcMode="linear" keyPoints="0;.5;1"/>'
         f'<polygon points="0,0 0,13 3.6,10 6.2,16 8.4,15 5.8,9 10.5,9" fill="{FG}" stroke="{BG}" stroke-width="1"/></g>'
         f'<circle cx="218" cy="70" r="3" fill="none" stroke="{ORG}" opacity="0"><animate attributeName="r" values="3;14;14" keyTimes="0;.3;1" dur="5s" begin="3.6s" repeatCount="indefinite"/>'
         f'<animate attributeName="opacity" values=".9;0;0" keyTimes="0;.3;1" dur="5s" begin="3.6s" repeatCount="indefinite"/></circle>')
    return s


def art_email(c):
    kt = "0;.12;.14;.8;.82;1"
    s = (f'<polygon points="138,40 246,40 192,10" fill="#1D2118" stroke="{c}" stroke-width="1.6" stroke-linejoin="round" opacity="0">'
         f'<animate attributeName="opacity" values="0;0;1;1;0;0" keyTimes="{kt}" dur="4.5s" repeatCount="indefinite"/></polygon>'
         f'<g><animateTransform attributeName="transform" type="translate" values="0 0;0 0;0 -22;0 -22;0 0" keyTimes="0;.2;.5;.8;1" dur="4.5s" repeatCount="indefinite" calcMode="spline" keySplines="0 0 1 1;.3 0 .2 1;0 0 1 1;.6 0 .4 1"/>'
         f'<rect x="156" y="36" width="72" height="44" rx="4" fill="{FG}"/><rect x="164" y="44" width="40" height="4" rx="2" fill="{BG}" fill-opacity=".7"/><rect x="164" y="53" width="56" height="3" rx="1.5" fill="{BG}" fill-opacity=".3"/><rect x="164" y="60" width="50" height="3" rx="1.5" fill="{BG}" fill-opacity=".3"/></g>'
         f'<path d="M138 42 L192 74 L246 42 V84 a6 6 0 0 1 -6 6 H144 a6 6 0 0 1 -6 -6 Z" fill="#171A12" stroke="{c}" stroke-width="1.6" stroke-linejoin="round"/>'
         f'<polygon points="138,40 246,40 192,74" fill="#1D2118" stroke="{c}" stroke-width="1.6" stroke-linejoin="round">'
         f'<animate attributeName="opacity" values="1;1;0;0;1;1" keyTimes="{kt}" dur="4.5s" repeatCount="indefinite"/></polygon>'
         f'<text class="m" x="130" y="30" font-size="15" font-weight="900" fill="{ORG}" opacity="0">@<animate attributeName="opacity" values="0;0;1;0" keyTimes="0;.5;.7;1" dur="4.5s" repeatCount="indefinite"/><animate attributeName="y" values="40;40;14" keyTimes="0;.5;1" dur="4.5s" repeatCount="indefinite"/></text>')
    return s


def tile(slug, idx, name, handle, art, color, runcol, href_note=""):
    defs = f'<clipPath id="r"><rect width="{TW}" height="{TH}" rx="18"/></clipPath>{DOTS}'
    hw = min(len(handle) * 6.9, 218)
    arrow = (f'<circle cx="238" cy="104" r="13" fill="none" stroke="{EDGE}" stroke-width="1.4"/>'
             f'<g><animateTransform attributeName="transform" type="translate" values="0 0;2.5 -2.5;0 0" dur="1.8s" begin="{idx*.25:.2f}s" repeatCount="indefinite"/>'
             f'<path d="M233 109 L243 99 M236 99 H243 V106" fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></g>')
    sheen = (f'<rect x="-60" y="0" width="40" height="{TH}" fill="{FG}" opacity=".05" transform="skewX(-18)"><animate attributeName="x" values="-60;{TW+80};{TW+80}" keyTimes="0;.35;1" dur="6s" begin="{idx*.8:.1f}s" repeatCount="indefinite"/></rect>')
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{TW}" height="{TH}" viewBox="0 0 {TW} {TH}" role="img" aria-label="{esc(name)}: {esc(handle)}">
<title>{esc(name)}: {esc(handle)}</title>
<defs>{defs}</defs><style>{CSS}</style>
<g clip-path="url(#r)"><rect width="{TW}" height="{TH}" fill="{SURF}"/><rect width="{TW}" height="{TH}" fill="url(#dots)"/>
<text class="m" x="22" y="32" font-size="11" letter-spacing="2" fill="{DIM}">0{idx}</text>
<rect x="22" y="40" width="14" height="2" fill="{color}"><animate attributeName="width" values="14;30;14" dur="3s" repeatCount="indefinite"/></rect>
{art}
<text class="s" x="22" y="110" font-size="25" font-weight="900" letter-spacing="-.6" fill="{FG}">{esc(name)}</text>
<text class="m" x="22" y="132" font-size="11.5" textLength="{hw:.1f}" lengthAdjust="spacing" fill="{MID}">{esc(handle)}</text>
{arrow}{sheen}</g>
<rect x=".5" y=".5" width="{TW-1}" height="{TH-1}" rx="18" fill="none" stroke="{EDGE}"/>
{runner(TW, TH, 18, runcol, 7, .16, idx * .9)}
</svg>"""


def socials_head():
    H = 150
    body = kicker("FIND ME", 56, "6 CHANNELS · 1 INBOX")
    body += (f'<text class="s" x="{PAD-2}" y="124" font-size="68" font-weight="900" letter-spacing="-3" fill="{FG}">Let\'s build</text>'
             f'<rect x="{PAD+392}" y="76" width="30" height="48" rx="3" fill="{ORG}"><animate attributeName="opacity" values="1;1;0;0" keyTimes="0;.5;.5;1" dur="1.1s" repeatCount="indefinite"/></rect>')
    for i in range(3):
        y = 84 + i * 15
        body += (f'<path d="M{W-PAD-30} {y} l12 10 l12 -10" fill="none" stroke="{LIME}" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round" opacity=".15">'
                 f'<animate attributeName="opacity" values=".15;1;.15;.15" keyTimes="0;.2;.45;1" dur="1.5s" begin="{i*.22:.2f}s" repeatCount="indefinite"/></path>')
    body += f'<text class="m" x="{W-PAD-44}" y="108" text-anchor="end" font-size="11.5" letter-spacing="1.6" fill="{DIM}">PICK ONE</text>'
    write("socials-head.svg", frame(H, body, "Find me online: LinkedIn, LeetCode, HackerRank, GitHub, portfolio, email", color=ORG))


def socials(cache):
    socials_head()
    lc = cache.get("leetcode") or {}
    solved = (lc.get("solved") or {}).get("All")
    lc_handle = f"DevUmeshh · {solved} solved" if solved else "DevUmeshh"
    cal = cache.get("calendar") or []
    gh_handle = f"@DevUmeshh · {sum(c for _, c in cal[-365:])} commits" if cal else "@DevUmeshh"
    spec = [("linkedin", "LinkedIn", "in/umeshjadhav09", art_linkedin(LIME), LIME, ORG),
            ("leetcode", "LeetCode", lc_handle, art_leetcode(ORG), ORG, LIME),
            ("hackerrank", "HackerRank", "umeshjadhav09", art_hackerrank(LIME), LIME, ORG),
            ("github", "GitHub", gh_handle, art_github(LIME, cache.get("calendar")), LIME, ORG),
            ("portfolio", "Portfolio", "umeshportfolio-theta.vercel.app", art_portfolio(ORG), ORG, LIME),
            ("email", "Email", "umeshrajput24196@gmail.com", art_email(LIME), LIME, ORG)]
    for i, (slug, name, handle, art, col, rc) in enumerate(spec, 1):
        write(f"social-{slug}.svg", tile(slug, i, name, handle, art, col, rc))


if __name__ == "__main__":
    hero()
    stack()
    projects()
    journey()
    devops_loop()
    if cache.get("calendar"):
        activity(cache["calendar"], cache.get("leetcode"))
    socials(cache)

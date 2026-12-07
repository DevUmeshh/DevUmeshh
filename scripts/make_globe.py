#!/usr/bin/env python3
"""Run ONCE locally (needs: pip install global-land-mask). Writes assets/globe.svg.
Half-width card (409 x 372) that sits next to activity.svg. A dotted Earth rotating about
its polar axis, with a pulsing pin on Nashik and a satellite orbit."""
import math
from pathlib import Path
from global_land_mask import globe

OUT = Path(__file__).resolve().parent.parent / "assets" / "globe.svg"
G = 6                                   # same transparent gutter as every other card
W, H, PAD = 409, 372, 40
BG, FG, MID, DIM, EDGE = "#0C0D0A", "#F2EFE4", "#B6B8A8", "#6C705F", "#262A20"
LIME, ORG = "#C6FF3D", "#FF5A24"
SANS = "-apple-system, 'Segoe UI', 'Helvetica Neue', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"
R, CX, CY, F, DUR = 100, W / 2, 196, 36, 40
NASHIK = (19.9975, 73.7898)

land, ga, N = [], math.pi * (3 - math.sqrt(5)), 2300
for i in range(N):
    y = 1 - 2 * (i + .5) / N
    lat = math.degrees(math.asin(y))
    lon = (math.degrees(ga * i) + 180) % 360 - 180
    if globe.is_land(lat, lon):
        land.append((lat, lon))


def frames(lat, lon):
    xs, zs = [], []
    for k in range(F + 1):
        lam = math.radians(lon - (73.8 - 360 * k / F))
        xs.append(CX + R * math.cos(math.radians(lat)) * math.sin(lam))
        zs.append(math.cos(math.radians(lat)) * math.cos(lam))
    return xs, zs


def op(z):
    return 0 if z <= 0 else min(1, z ** 0.5) * 0.95


circles = []
for lat, lon in land:
    xs, zs = frames(lat, lon)
    cy = CY - R * math.sin(math.radians(lat))
    circles.append(
        f'<circle cx="{xs[0]:.1f}" cy="{cy:.1f}" r="1.45" fill="#DDE8B8" opacity="{op(zs[0]):.2f}">'
        f'<animate attributeName="cx" values="{";".join(f"{x:.1f}" for x in xs)}" dur="{DUR}s" repeatCount="indefinite"/>'
        f'<animate attributeName="opacity" values="{";".join(f"{op(z):.2f}" for z in zs)}" dur="{DUR}s" repeatCount="indefinite"/></circle>')

nx, nz = frames(*NASHIK)
ny = CY - R * math.sin(math.radians(NASHIK[0]))
vals = lambda arr, f=lambda v: f"{v:.1f}": ";".join(f(v) for v in arr)
pin = (
    f'<g>'
    f'<circle cx="{nx[0]:.1f}" cy="{ny:.1f}" r="5" fill="none" stroke="{ORG}" stroke-width="1.6" opacity="0">'
    f'<animate attributeName="cx" values="{vals(nx)}" dur="{DUR}s" repeatCount="indefinite"/>'
    f'<animate attributeName="r" values="3;18;18" keyTimes="0;.5;1" dur="2.4s" repeatCount="indefinite"/>'
    f'<animate attributeName="opacity" values="{vals([0.9*op(z) for z in nz], lambda v: f"{v:.2f}")}" dur="{DUR}s" repeatCount="indefinite"/></circle>'
    f'<circle cx="{nx[0]:.1f}" cy="{ny:.1f}" r="4.5" fill="{ORG}">'
    f'<animate attributeName="cx" values="{vals(nx)}" dur="{DUR}s" repeatCount="indefinite"/>'
    f'<animate attributeName="opacity" values="{vals([op(z) for z in nz], lambda v: f"{v:.2f}")}" dur="{DUR}s" repeatCount="indefinite"/></circle>'
    f'<text x="{nx[0]+11:.1f}" y="{ny-10:.1f}" font-family="{MONO}" font-size="10.5" letter-spacing="1.4" font-weight="700" fill="{ORG}" opacity="{op(nz[0]):.2f}">NASHIK'
    f'<animate attributeName="x" values="{vals([x+11 for x in nx])}" dur="{DUR}s" repeatCount="indefinite"/>'
    f'<animate attributeName="opacity" values="{vals([op(z) for z in nz], lambda v: f"{v:.2f}")}" dur="{DUR}s" repeatCount="indefinite"/></text></g>')

lat_lines = "".join(
    f'<line x1="{CX - R*math.cos(math.radians(l)):.1f}" x2="{CX + R*math.cos(math.radians(l)):.1f}" y1="{CY - R*math.sin(math.radians(l)):.1f}" y2="{CY - R*math.sin(math.radians(l)):.1f}" stroke="{DIM}" stroke-opacity=".28" stroke-dasharray="2 6"/>'
    for l in (-60, -30, 0, 30, 60))

rx, ry, tilt = R * 1.38, R * 0.34, -22
orb_back = f'M{CX+rx} {CY} A{rx} {ry} 0 0 0 {CX-rx} {CY}'
orb_front = f'M{CX-rx} {CY} A{rx} {ry} 0 0 0 {CX+rx} {CY}'
orb_full = f'M{CX+rx} {CY} A{rx} {ry} 0 0 1 {CX-rx} {CY} A{rx} {ry} 0 0 1 {CX+rx} {CY}'
sat = lambda front: (f'<circle r="4" fill="#fff" opacity="{1 if front else 0}"><animateMotion dur="10s" repeatCount="indefinite" path="{orb_full}"/>'
                     f'<animate attributeName="opacity" values="{"1;0" if front else "0;1"}" keyTimes="0;.5" calcMode="discrete" dur="10s" repeatCount="indefinite"/></circle>'
                     f'<circle r="10" fill="{LIME}" opacity="0"><animateMotion dur="10s" repeatCount="indefinite" path="{orb_full}"/>'
                     f'<animate attributeName="opacity" values="{".3;0" if front else "0;.3"}" keyTimes="0;.5" calcMode="discrete" dur="10s" repeatCount="indefinite"/></circle>')

per = 2 * (W - 1 - 44) + 2 * (H - 1 - 44) + 2 * math.pi * 22
run = per * .09
kick = (f'<rect x="{PAD}" y="52.5" width="10" height="10" fill="{LIME}"><animateTransform attributeName="transform" type="rotate" from="0 {PAD+5} 57.5" to="360 {PAD+5} 57.5" dur="6s" repeatCount="indefinite"/></rect>'
        f'<text font-family="{MONO}" x="{PAD+22}" y="62" font-size="12.5" letter-spacing="2.4" fill="{MID}">HOME BASE</text>'
        f'<text font-family="{MONO}" x="{W-PAD}" y="62" text-anchor="end" font-size="12" letter-spacing="1.6" fill="{DIM}">IST · UTC+5:30</text>')
foot = (f'<text font-family="{SANS}" x="{PAD-1}" y="348" font-size="26" font-weight="900" letter-spacing="-.8" fill="{FG}">Nashik, <tspan fill="{LIME}">India</tspan></text>'
        f'<text font-family="{MONO}" x="{W-PAD}" y="347" text-anchor="end" font-size="11" letter-spacing="1.2" fill="{DIM}">20.00° N · 73.79° E</text>')

svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W+2*G}" height="{H+2*G}" viewBox="0 0 {W+2*G} {H+2*G}" role="img" aria-label="Rotating globe with a pin on Nashik, India">
<title>Rotating globe with a pin on Nashik, India</title>
<defs>
<clipPath id="r"><rect width="{W}" height="{H}" rx="22"/></clipPath>
<pattern id="dots" width="22" height="22" patternUnits="userSpaceOnUse"><circle cx="1.5" cy="1.5" r="1" fill="#fff" fill-opacity=".055"/></pattern>
<linearGradient id="rim" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{LIME}"/><stop offset=".6" stop-color="{LIME}" stop-opacity=".5"/><stop offset="1" stop-color="{ORG}" stop-opacity=".7"/></linearGradient>
<radialGradient id="halo" cx=".5" cy=".5" r=".5"><stop offset=".6" stop-color="{LIME}" stop-opacity=".22"/><stop offset="1" stop-color="{LIME}" stop-opacity="0"/></radialGradient>
<radialGradient id="ball" cx=".38" cy=".32" r=".8"><stop offset="0" stop-color="#181B12"/><stop offset="1" stop-color="#0A0B08"/></radialGradient>
</defs>
<g transform="translate({G} {G})">
<g clip-path="url(#r)">
<rect width="{W}" height="{H}" fill="{BG}"/><rect width="{W}" height="{H}" fill="url(#dots)"/>
<circle cx="{CX}" cy="{CY}" r="{R*1.55}" fill="url(#halo)"><animate attributeName="opacity" values=".8;1;.8" dur="6s" repeatCount="indefinite"/></circle>
<g transform="rotate({tilt} {CX} {CY})"><path d="{orb_back}" fill="none" stroke="{DIM}" stroke-opacity=".45" stroke-dasharray="3 6"/>{sat(False)}</g>
<circle cx="{CX}" cy="{CY}" r="{R}" fill="url(#ball)" stroke="url(#rim)" stroke-width="1.5"/>
{lat_lines}
{''.join(circles)}
{pin}
<g transform="rotate({tilt} {CX} {CY})"><path d="{orb_front}" fill="none" stroke="url(#rim)" stroke-opacity=".8" stroke-dasharray="3 6"/>{sat(True)}</g>
{kick}{foot}
</g>
<rect x=".5" y=".5" width="{W-1}" height="{H-1}" rx="22" fill="none" stroke="{EDGE}"/>
<rect x=".5" y=".5" width="{W-1}" height="{H-1}" rx="22" fill="none" stroke="{LIME}" stroke-width="1.7" stroke-linecap="round" stroke-dasharray="{run:.1f} {per-run:.1f}"><animate attributeName="stroke-dashoffset" values="0;{-per:.1f}" dur="9s" repeatCount="indefinite"/></rect>
</g>
</svg>"""
OUT.write_text(svg, encoding="utf-8")
print("dots:", len(land), "| size KB:", round(len(svg) / 1024))

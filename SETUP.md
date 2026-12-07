# Setup (2 minutes) — delete this file after

1. Repo name must be exactly `DevUmeshh` (same as your username), public.
2. Upload everything in this folder to the repo root, keeping the folder structure
   (`.github/workflows/`, `scripts/`, `assets/`, `data/`, `README.md`).
3. Repo → **Settings → Actions → General → Workflow permissions → Read and write** → Save.
4. Repo → **Actions → refresh-profile → Run workflow**. This fills the LeetCode count on the
   LeetCode tile and refreshes the activity card + GitHub tile. After that it refreshes every day at 07:00 IST.

Edit text/colours only in `scripts/generate.py`, then push; the workflow redraws every card
(hero, socials, stack, projects, link buttons, journey, loop, activity, footer).

Layout rule: every card has a 6px transparent gutter, so a row of n cards is exactly 842/n wide and all edges line up.
In README.md keep the `<div>` free of blank lines and keep `align="top"` on the images, otherwise GitHub adds uneven gaps.
`assets/avatar.png` is your profile picture; `assets/avatar.gif` is the animated one.

Note: `assets/globe.svg` is generated once by `scripts/make_globe.py` (needs `pip install global-land-mask`)
and is committed as a static file, so the daily workflow never has to rebuild it.

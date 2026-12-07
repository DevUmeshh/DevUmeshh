# Setup (2 minutes) — delete this file after

1. Repo name must be exactly `DevUmeshh` (same as your username), public.
2. Upload everything in this folder to the repo root, keeping the folder structure
   (`.github/workflows/`, `scripts/`, `assets/`, `data/`, `README.md`).
3. Repo → **Settings → Actions → General → Workflow permissions → Read and write** → Save.
4. Repo → **Actions → refresh-profile → Run workflow**. This fills the LeetCode card and
   upgrades the languages card to "bytes of code". After that it refreshes every day at 07:00 IST.

Everything else (sparkline and commit stats) already contains your real GitHub data.
Edit text/colours only in `scripts/generate.py`, then push; the workflow redraws all cards.

Note: `assets/globe.svg` is generated once by `scripts/make_globe.py` (needs `pip install global-land-mask`)
and is committed as a static file, so the daily workflow never has to rebuild it.

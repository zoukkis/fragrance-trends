# Scent Index: Fragrance Trends

Live at **https://zoukkis.github.io/fragrance-trends/**

A search-first site tracking Google Trends search interest for ~2,000 popular (mostly men's) fragrances. It shows which ones are popular right now, which are rising or falling, and five years of history. It also includes a searchable database of ~59,000 fragrances with their notes, accords and perfumers.

- **Leaderboard**: current interest (last 4 weeks), change vs 3 months ago and vs 1 year ago, 5-year peak, and a 12-month sparkline. You can sort, search and filter by brand.
- **Compare chart**: click rows to plot up to 8 fragrances over 90 days (daily), 1 year or 5 years (weekly).
- **Highlights**: most searched now, hottest 3-month riser, biggest year-over-year gainer and biggest decliner.
- **Database** (`database.html`): search ~59k fragrances by name, brand, perfumer or note. Filter by accord, note and year, and open any entry to see its top/heart/base notes. Tracked fragrances link to their trend chart.

## How it works

`fetch_trends.py` uses [pytrends](https://github.com/GeneralMills/pytrends) to pull data from Google Trends. It runs **a small slice at a time, every 4 hours**. Each run fetches the fragrances whose data is oldest, up to 12 requests spaced 8–15 s apart (~70 a day in total), so every fragrance is refreshed about weekly without bursts that get blocked. Results build up in a store (`.store/store.json`), which is kept between runs in the GitHub Actions cache.

Trends compares at most 5 terms per request and scales each request 0–100, rounded to whole numbers. Comparing every fragrance against one big anchor would round small fragrances to 0, so the fetcher uses a **ladder of anchors**: `Bleu de Chanel` → `Parfums de Marly Layton` (~1/8) → `Parfums de Marly Herod` (~1/40). The ladder is calibrated every run (`[L0, L1]`, `[L1, L2]`). Each fragrance is fetched next to the rung closest to its own popularity and rescaled onto one common scale. It moves up or down a rung automatically if it measured too high or too low.

`select_tracked.py` builds the tracked list: the 152 hand-picked fragrances plus the most popular others from the database (by Parfumo rating count, which is used for selection only and never published). The dataset has no gender field, so it skips names with feminine cues and fragrances whose main accord is Floral or Powdery. Review `candidates.csv` and add anything unwanted to `exclude.txt`.

The site (`docs/`) is static HTML/JS with no build step and no third-party requests or cookies. `assets/scent-bg.js` draws the animated WebGL background, which shifts colour with a fragrance's accords. `assets/frag.js` holds the shared search, fragrance detail view and similar-fragrance matching. GitHub Pages serves it, deployed by the workflow below.

`build_database.py` builds `docs/data/fragrances-db.json` from the [TidyTuesday Parfumo dataset](https://github.com/rfordatascience/tidytuesday/tree/main/data/2024/2024-12-10). It cleans up variant names, drops user ratings, and flags/adds the tracked fragrances. Repeated strings are stored once and referenced by index, so the file is ~7 MB (~1.8 MB gzipped). The dataset is a 2024 snapshot, so you only rerun this when you change `fragrances.json`.

The GitHub Action `.github/workflows/site.yml` runs every 4 hours: restore the store from cache → fetch today's slice → rebuild `docs/data/trends.json` → deploy to Pages. Trend data is **not committed**, so the repo doesn't grow every day. The committed `trends.json` is only a seed in case the cache is ever lost. Each push to `main` redeploys the site with the latest cached data. You can also run it by hand from the Actions tab (with a custom request budget).

## Run locally

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python build_database.py           # fragrance database (once)
.venv/bin/python fetch_trends.py --max-requests 20   # fetch a small slice (worldwide)
.venv/bin/python fetch_trends.py --build-only        # rebuild trends.json from .store/ without fetching
python -m http.server -d docs 8000          # open http://localhost:8000
```

Tests (no network; a fake Google stands in): `.venv/bin/pip install pytest && .venv/bin/python -m pytest tests`

## Editing the list

Edit `fragrances.json` (or rerun `select_tracked.py --total N`). `query` is the exact search term sent to Google Trends. Keep the ladder terms in the list. If a fragrance is listed under a different name or brand in the database, set `db_name` / `db_brand`. Then rerun `build_database.py` and trigger the Action.

## Caveats

- Google Trends values are relative, not absolute search volumes. With the ladder, fragrances down to roughly 1/300 of Bleu de Chanel are measured. Below that they're flagged as low-precision.
- Fragrances are refreshed on different days, so the newest week can be missing for some. The site measures "now" from each fragrance's latest point.
- Google rate-limits unofficial clients. On repeated HTTP 429 errors a run stops early and keeps its progress; the next day continues from there.
- Google also "soft-blocks": it answers with every value 0, or no rows, instead of a 429. Stored, that would rescale every fragrance on the site, so anchor data is checked first (the top anchor must peak near 100) and the ladder is recalibrated all-or-nothing. A soft block stops the run like a 429 and leaves the stored data untouched.
- [pytrends](https://github.com/GeneralMills/pytrends) was archived in April 2025 and gets no fixes when Google changes its endpoints. Google's official [Trends API](https://developers.google.com/search/blog/2025/07/trends-api) (alpha, by application) is the long-term replacement; all Google calls go through `Fetcher.get`, so switching means replacing that one method.
- The auto-selected list is a heuristic and can contain some women's fragrances. Use `exclude.txt`.
- Some names are ambiguous ("Polo", "Y", "Explorer"), so their queries include the brand.

## Compliance & legal

See [COMPLIANCE.md](COMPLIANCE.md). Code is MIT licensed. Data sources: Google Trends (relative interest indices, used with attribution), and a community Parfumo dataset for the fragrance database (see COMPLIANCE.md for the licensing caveat).
This is an independent project, not affiliated with, sponsored or endorsed by Google, Parfumo or any fragrance brand. All product names and brands are trademarks of their respective owners and are used only to identify the products.

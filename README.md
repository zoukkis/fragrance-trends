# Men's Fragrance Trends

A dashboard tracking Google Trends search interest for ~150 popular men's fragrances. It shows which ones are popular right now, which are rising or falling, and five years of history. It also includes a searchable database of ~59,000 fragrances with their notes, accords and perfumers.

- **Leaderboard**: current interest (last 4 weeks), change vs 3 months ago and vs 1 year ago, 5-year peak, and a 12-month sparkline. You can sort, search and filter by brand.
- **Compare chart**: click rows to plot up to 8 fragrances over 90 days (daily), 1 year or 5 years (weekly).
- **Highlights**: most searched now, hottest 3-month riser, biggest year-over-year gainer and biggest decliner.
- **Database** (`database.html`): search ~59k fragrances by name, brand, perfumer or note. Filter by accord, note and year, and open any entry to see its top/heart/base notes. Tracked fragrances link to their trend chart.

## How it works

`fetch_trends.py` uses [pytrends](https://github.com/GeneralMills/pytrends) to pull data from Google Trends. Trends compares at most 5 terms per request and scales each request to 0–100 separately. To make all 50 comparable, every batch includes the same anchor term (`Bleu de Chanel`), and each batch is rescaled so its anchor matches the first batch. The output goes to `docs/data/trends.json`.

The site (`docs/`) is static HTML/JS with no build step and no third-party requests or cookies. `assets/scent-bg.js` draws the animated WebGL background, which shifts colour with a fragrance's accords. `assets/frag.js` holds the shared search, fragrance detail view and similar-fragrance matching. It's served by GitHub Pages from `/docs`.

`build_database.py` builds `docs/data/fragrances-db.json` from the [TidyTuesday Parfumo dataset](https://github.com/rfordatascience/tidytuesday/tree/main/data/2024/2024-12-10). It cleans up variant names, drops user ratings, and flags/adds the tracked fragrances. Repeated strings are stored once and referenced by index, so the file is ~7 MB (~1.8 MB gzipped). The dataset is a 2024 snapshot, so you only rerun this when you change `fragrances.json`.

A GitHub Action (`.github/workflows/update-trends.yml`) refreshes the data every Monday. You can also run it by hand from the Actions tab.

## Run locally

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python build_database.py           # fragrance database (once)
.venv/bin/python fetch_trends.py            # worldwide
.venv/bin/python fetch_trends.py --geo US   # or a single country
python -m http.server -d docs 8000          # open http://localhost:8000
```

## Editing the list

Edit `fragrances.json`. `query` is the exact search term sent to Google Trends. Keep the anchor term in the list. If a fragrance is listed under a different name or brand in the database, set `db_name` / `db_brand`. Then rerun `build_database.py` and trigger the Action.

## Caveats

- Google Trends values are relative, not absolute search volumes. Terms much smaller than the anchor get rounded and can show as 0.
- Google rate-limits unofficial clients. The script retries with backoff. If the scheduled Action gets blocked (HTTP 429), run the fetch locally and push the JSON.
- Some names are ambiguous ("Polo", "Y", "Explorer"), so their queries include the brand.

## Compliance & legal

See [COMPLIANCE.md](COMPLIANCE.md). Code is MIT licensed. Data sources: Google Trends (relative interest indices, used with attribution), and a community Parfumo dataset for the fragrance database (see COMPLIANCE.md for the licensing caveat).
This is an independent project, not affiliated with, sponsored or endorsed by Google, Parfumo or any fragrance brand. All product names and brands are trademarks of their respective owners and are used only to identify the products.

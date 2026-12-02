# Compliance check

Reviewed 2026-12-02. This is a practical review, not legal advice.

| Area | Status | Notes |
|---|---|---|
| Code license | ✅ | Repo is MIT (`LICENSE`). |
| Dependency licenses | ✅ | pytrends (Apache-2.0), pandas, numpy and lxml (BSD), requests (Apache-2.0), Chart.js 4.4.1 (MIT, notice in `docs/vendor/Chart.js-LICENSE.txt`), and the Cormorant Garamond font (SIL OFL 1.1, self-hosted, license in `docs/assets/fonts/OFL.txt`). All are permissive and compatible with MIT. |
| Google Trends data source | ⚠️ Acceptable, but unofficial | See below. |
| Fragrance database (Parfumo data) | ⚠️ **Licensing unclear** | See below. |
| Data attribution | ✅ | The dashboard footer says "Data source: Google Trends" with a link, as Google asks. |
| Trademarks | ✅ | Brand and product names are used only to identify products (nominative use). There are no logos or bottle images. A non-affiliation disclaimer is in the footer and README. |
| Personal data / GDPR | ✅ | Trends data is aggregated and anonymized. The page sets no cookies and has no analytics. Fonts and Chart.js are self-hosted, so visitors' IPs aren't sent to Google Fonts or a CDN (see the LG München ruling, 3 O 17493/20). GitHub Pages itself logs visitor IPs under [GitHub's privacy statement](https://docs.github.com/site-policy/privacy-policies/github-general-privacy-statement). |
| Secrets | ✅ | The repo has no API keys or tokens. The workflow uses only the built-in `GITHUB_TOKEN`, limited to `contents: write`. |
| Author privacy | ✅ | Commits use the GitHub noreply address, not a personal email. |
| Claims / accuracy | ✅ | The page states that values are relative indices, not search volumes, and are for information only. |

## Google Trends: details

- `pytrends` calls Google Trends' internal web endpoints (`/trends/api/...`). It is **not an official API**, and Google can change or block it at any time.
- `robots.txt` on trends.google.com disallows only `/explore?` and `/trends/explore?`. The endpoints pytrends uses aren't disallowed.
- Google's Terms of Service forbid abusive automated access. The fetcher keeps the load small and steady: at most ~70 requests a day in total (6 runs of 12 requests), 8–15 s apart. It backs off on HTTP 429 and **stops for the day** if Google keeps refusing. It does not rotate IPs or use proxies or VPNs to get around rate limits; spreading requests over the week is the only scaling method.
- Trends values may be shown and published with attribution. Google's own guidance asks you to cite "Google Trends" as the source.
- **Recommendation:** if this becomes commercial or high-volume, switch to the official Google Trends API (alpha, access by application) or a licensed data provider.

## Fragrance database: details

- The source is the [TidyTuesday 2024-12-10 dataset](https://github.com/rfordatascience/tidytuesday/tree/main/data/2024/2024-12-10), a community scrape of parfumo.com (~59k entries). Neither TidyTuesday nor Parfumo publishes an explicit license for this data.
- **Risk:** in the EU, the *sui generis* database right (Directive 96/9/EC; in Finland, Copyright Act section 49) protects databases that took substantial investment, and it covers extracting or reusing a *substantial part* of one. Republishing ~59k Parfumo entries publicly could be seen that way, even though the individual facts (name, brand, year, notes) aren't copyrightable.
- Parfumo rating counts are used **only** to choose which fragrances to track (`select_tracked.py`). They are never published.
- **Mitigations in place:**
  - Only factual fields are kept. Parfumo's user ratings, reviews, descriptions and images are dropped.
  - Every entry links back to its Parfumo source page.
  - The source is attributed on the page and in the README, and there's a non-affiliation disclaimer.
  - Nothing is scraped from Parfumo directly; the project only uses an already-public dataset.
- **If Parfumo objects, or the project goes commercial:** remove `docs/data/fragrances-db.json`, or limit it to the tracked fragrances, or replace it with data you have a license for (e.g. Wikidata, CC0).
- This was the owner's informed choice (2026-12-02) over a smaller, legally clean catalog.

## Optional hardening

- Pin GitHub Actions to commit SHAs instead of version tags, to protect against supply-chain changes.
- GitHub turns off scheduled workflows in public repos after 60 days with no activity. Re-enable it in the Actions tab if that happens.

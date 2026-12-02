# Compliance check

Reviewed 2026-12-02. This is a practical review, not legal advice.

| Area | Status | Notes |
|---|---|---|
| Code license | ✅ | Repo is MIT (`LICENSE`). |
| Dependency licenses | ✅ | pytrends (Apache-2.0), pandas, numpy and lxml (BSD), requests (Apache-2.0), Chart.js 4.4.1 (MIT, notice in `docs/vendor/Chart.js-LICENSE.txt`). All are permissive and compatible with MIT. |
| Google Trends data source | ⚠️ Acceptable, but unofficial | See below. |
| Data attribution | ✅ | The dashboard footer says "Data source: Google Trends" with a link, as Google asks. |
| Trademarks | ✅ | Brand and product names are used only to identify products (nominative use). There are no logos or bottle images. A non-affiliation disclaimer is in the footer and README. |
| Personal data / GDPR | ✅ | Trends data is aggregated and anonymized. The page sets no cookies and has no analytics. Fonts and Chart.js are self-hosted, so visitors' IPs aren't sent to Google Fonts or a CDN (see the LG München ruling, 3 O 17493/20). GitHub Pages itself logs visitor IPs under [GitHub's privacy statement](https://docs.github.com/site-policy/privacy-policies/github-general-privacy-statement). |
| Secrets | ✅ | The repo has no API keys or tokens. The workflow uses only the built-in `GITHUB_TOKEN`, limited to `contents: write`. |
| Author privacy | ✅ | Commits use the GitHub noreply address, not a personal email. |
| Claims / accuracy | ✅ | The page states that values are relative indices, not search volumes, and are for information only. |

## Google Trends: details

- `pytrends` calls Google Trends' internal web endpoints (`/trends/api/...`). It is **not an official API**, and Google can change or block it at any time.
- `robots.txt` on trends.google.com disallows only `/explore?` and `/trends/explore?`. The endpoints pytrends uses aren't disallowed.
- Google's Terms of Service forbid abusive automated access. The fetcher keeps the load small: 26 requests a week, 4–8 s apart, with exponential backoff on HTTP 429.
- Trends values may be shown and published with attribution. Google's own guidance asks you to cite "Google Trends" as the source.
- **Recommendation:** if this becomes commercial or high-volume, switch to the official Google Trends API (alpha, access by application) or a licensed data provider.

## Optional hardening

- Pin GitHub Actions to commit SHAs instead of version tags, to protect against supply-chain changes.
- GitHub turns off scheduled workflows in public repos after 60 days with no activity. Re-enable it in the Actions tab if that happens.

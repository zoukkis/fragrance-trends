"""Fetch Google Trends data for the fragrances in fragrances.json.

Google Trends compares at most 5 terms per request and scales each request
to its own 0-100 range. To make all 50 fragrances comparable we put the same
ANCHOR term in every batch (anchor + 4 others), then rescale each batch so the
anchor lines up with the anchor in the first batch.

Outputs docs/data/trends.json, which the dashboard (docs/index.html) reads.

Usage:
    python fetch_trends.py                # worldwide
    python fetch_trends.py --geo US       # a single country
"""
from __future__ import annotations

import argparse
import json
import random
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from pytrends.request import TrendReq

pd.set_option("future.no_silent_downcasting", True)

ROOT = Path(__file__).parent
ANCHOR = "Bleu de Chanel"  # mid-high popularity: keeps small terms from rounding to 0
BATCH = 4
TIMEFRAMES = {
    "history": "today 5-y",  # weekly points, 5 years
    "recent": "today 3-m",   # daily points, ~90 days
}


def fetch_batch(py: TrendReq, terms: list[str], timeframe: str, geo: str, retries: int = 6) -> pd.DataFrame:
    for attempt in range(retries):
        try:
            py.build_payload(terms, timeframe=timeframe, geo=geo)
            df = py.interest_over_time()
            if df.empty:
                return pd.DataFrame(columns=terms)
            return df.drop(columns=["isPartial"], errors="ignore").astype(float)
        except Exception as e:  # 429s are common; back off and retry
            wait = 20 * (attempt + 1) + random.uniform(0, 10)
            print(f"    ! {type(e).__name__}: {e} -> retry in {wait:.0f}s")
            time.sleep(wait)
    raise RuntimeError(f"Failed to fetch {terms} after {retries} attempts")


def fetch_normalized(py: TrendReq, queries: list[str], timeframe: str, geo: str) -> pd.DataFrame:
    others = [q for q in queries if q != ANCHOR]
    batches = [others[i:i + BATCH] for i in range(0, len(others), BATCH)]
    ref_anchor = None
    frames = []
    for n, batch in enumerate(batches, 1):
        print(f"  [{timeframe}] batch {n}/{len(batches)}: {batch}")
        df = fetch_batch(py, [ANCHOR] + batch, timeframe, geo)
        if ANCHOR not in df or df[ANCHOR].sum() == 0:
            raise RuntimeError("Anchor returned no data; pick a different ANCHOR")
        if ref_anchor is None:
            ref_anchor = df[ANCHOR]
            frames.append(df[[ANCHOR]])
        scale = ref_anchor.sum() / df[ANCHOR].sum()
        frames.append(df[batch] * scale)
        time.sleep(random.uniform(4, 8))
    out = pd.concat(frames, axis=1)
    out = out * (100.0 / out.to_numpy().max())  # global max = 100
    return out.round(2)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--geo", default="", help="ISO country code, empty = worldwide")
    args = ap.parse_args()

    fragrances = json.loads((ROOT / "fragrances.json").read_text())
    queries = [f["query"] for f in fragrances]
    assert ANCHOR in queries, "ANCHOR must be one of the fragrance queries"

    py = TrendReq(hl="en-US", tz=0, timeout=(10, 30))
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "geo": args.geo or "Worldwide",
        "anchor": ANCHOR,
        "fragrances": fragrances,
        "series": {},
    }
    for key, tf in TIMEFRAMES.items():
        df = fetch_normalized(py, queries, tf, args.geo)
        result["series"][key] = {
            "dates": [d.strftime("%Y-%m-%d") for d in df.index],
            "values": {q: df[q].tolist() for q in queries if q in df},
        }

    out = ROOT / "docs" / "data" / "trends.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, separators=(",", ":")))
    print(f"Wrote {out} ({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()

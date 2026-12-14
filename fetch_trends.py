"""Incremental Google Trends fetcher for the fragrances in fragrances.json.

Instead of fetching everything in one burst (which Google rate-limits), each run fetches a
slice: the fragrances whose data is oldest, up to a request budget (default 70). Run it daily
and every fragrance is refreshed about once a week. Results accumulate in a store
(.store/store.json), persisted between GitHub Actions runs via the Actions cache, and
docs/data/trends.json is rebuilt from it on every run.

Making ~2000 terms comparable
-----------------------------
Google Trends compares at most 5 terms per request and scales each request 0-100 to its own
peak, rounding to integers. One fixed anchor makes small fragrances round to 0, so we use a
LADDER of anchors, each roughly 5-10x less searched than the one above:

    Bleu de Chanel  ->  Parfums de Marly Layton  ->  Parfums de Marly Herod

Each run calibrates the ladder ([L0, L1], [L1, L2] ...) and every fragrance is fetched together
with the rung closest to its own popularity, then rescaled onto L0's scale (L0's 5-year peak =
100). The rung is re-chosen from the fragrance's measured level; values too close to 0 are
re-fetched one rung lower next time.

Usage:
    python fetch_trends.py                    # one daily slice (worldwide)
    python fetch_trends.py --max-requests 20  # smaller slice
    python fetch_trends.py --build-only       # just rebuild docs/data/trends.json from the store
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
from pytrends.exceptions import TooManyRequestsError
from pytrends.request import TrendReq

pd.set_option("future.no_silent_downcasting", True)

ROOT = Path(__file__).parent
STORE = ROOT / ".store" / "store.json"
OUT = ROOT / "docs" / "data" / "trends.json"
LADDER = ["Bleu de Chanel", "Parfums de Marly Layton", "Parfums de Marly Herod"]
TIMEFRAMES = {"history": ("today 5-y", 7), "recent": ("today 3-m", 1)}  # name: (timeframe, days per point)
RECENT_TOP = 150      # daily 90-day series only for the most searched fragrances
REFRESH_DAYS = 7      # a series younger than this is not refetched
BATCH = 4             # terms per request besides the anchor
OUT_WEEKS, OUT_DAYS = 262, 92


class Blocked(Exception):
    """Google keeps refusing requests: stop for today and keep what we have."""


class Budget(Exception):
    pass


# Google sometimes "soft-blocks": HTTP 200 with every value 0, or no rows at all,
# instead of a 429. Stored, that would silently rescale every fragrance on the
# site, so anchor data is checked before anything is written.
L0_MIN_PEAK = 50  # in [L0, L1], L0 is the bigger term, so its peak should be 100


# ---------------------------------------------------------------- store helpers
def load_store() -> dict:
    if STORE.exists():
        return json.loads(STORE.read_text())
    store = {"ladder": LADDER, "terms": {}}
    seed_from_output(store)
    return store


def save_store(store: dict) -> None:
    STORE.parent.mkdir(exist_ok=True)
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(store, separators=(",", ":")))
    tmp.replace(STORE)


def seed_from_output(store: dict) -> None:
    """Start from the published trends.json (if any) so a lost cache doesn't mean starting over."""
    if not OUT.exists():
        return
    d = json.loads(OUT.read_text())
    gen = d.get("generated_at", "2000-01-01")[:10]
    anchor = d.get("anchor", LADDER[0])
    for key in TIMEFRAMES:
        s = d.get("series", {}).get(key)
        if not s or anchor not in s["values"]:
            continue
        a = [x for x in s["values"][anchor] if x is not None]
        k = 100.0 / max(a) if a and max(a) > 0 else 1.0  # old global scale -> "L0 peak = 100"
        for q, vals in s["values"].items():
            pts = {s["dates"][i]: v * k for i, v in enumerate(vals) if v is not None}
            if pts:
                t = store["terms"].setdefault(q, {})
                t[key] = to_series(pts)
                t[key + "_at"] = d.get("updated", {}).get(q, gen) if key == "history" else gen
    print(f"Seeded store from {OUT.name}: {len(store['terms'])} terms")


def to_series(points: dict[str, float]) -> dict | None:
    """{date: value} -> {"start": first date, "step": days, "v": [...]} (consecutive dates)."""
    if not points:
        return None
    ds = sorted(points)
    step = (date.fromisoformat(ds[1]) - date.fromisoformat(ds[0])).days if len(ds) > 1 else 7
    start = date.fromisoformat(ds[0])
    n = (date.fromisoformat(ds[-1]) - start).days // step + 1
    v = [None] * n
    for d_, x in points.items():
        v[(date.fromisoformat(d_) - start).days // step] = round(x, 4)
    return {"start": ds[0], "step": step, "v": v}


def points(series: dict | None) -> dict[str, float]:
    if not series:
        return {}
    start, step = date.fromisoformat(series["start"]), series["step"]
    return {(start + timedelta(days=i * step)).isoformat(): x for i, x in enumerate(series["v"]) if x is not None}


def overlap_ratio(ref: dict[str, float], new: dict[str, float]) -> float | None:
    common = [d for d in new if d in ref]
    a, b = sum(ref[d] for d in common), sum(new[d] for d in common)
    return a / b if common and b > 0 else None


def level(store: dict, q: str) -> float | None:
    p = points(store["terms"].get(q, {}).get("history"))
    if not p:
        return None
    vals = [p[d] for d in sorted(p)[-52:]]
    return sum(vals) / len(vals)


# ---------------------------------------------------------------- fetching
class Fetcher:
    def __init__(self, geo: str, max_requests: int):
        self.py = TrendReq(hl="en-US", tz=0, timeout=(10, 30))
        self.geo, self.left, self.used = geo, max_requests, 0

    def get(self, terms: list[str], timeframe: str) -> dict[str, dict[str, float]]:
        if self.left <= 0:
            raise Budget()
        for attempt in range(3):
            try:
                self.py.build_payload(terms, timeframe=timeframe, geo=self.geo)
                df = self.py.interest_over_time()
                self.left -= 1; self.used += 1
                time.sleep(random.uniform(8, 15))
                if df.empty:
                    return {t: {} for t in terms}
                df = df.drop(columns=["isPartial"], errors="ignore").astype(float)
                return {t: {d.strftime("%Y-%m-%d"): float(x) for d, x in df[t].items()} if t in df else {} for t in terms}
            except TooManyRequestsError:
                if attempt == 2:
                    raise Blocked()
                wait = 90 * (attempt + 1) + random.uniform(0, 30)
                print(f"    ! 429 from Google, waiting {wait:.0f}s", flush=True)
                time.sleep(wait)
            except Exception as e:  # network hiccups etc.
                if attempt == 2:
                    raise
                print(f"    ! {type(e).__name__}: {e}; retrying", flush=True)
                time.sleep(20)
        raise Blocked()


def calibrate(f: Fetcher, store: dict, key: str, today: str) -> None:
    """Measure the ladder: L0 as returned by [L0, L1] (its peak is ~100), then each lower rung
    relative to the rung above it.

    All or nothing: the new ladder is built aside and only written to the store once every
    rung checks out, so a block halfway through leaves the previous calibration intact.
    """
    tf = TIMEFRAMES[key][0]
    L = store["ladder"]
    res = f.get(L[:2], tf)
    peak = max(res[L[0]].values(), default=0)
    if peak < L0_MIN_PEAK or not res[L[1]]:
        raise Blocked(f"implausible anchor data: {L[0]!r} peaked at {peak:g} (expected ~100)")
    new = {L[0]: res[L[0]], L[1]: res[L[1]]}
    for k in range(1, len(L) - 1):
        res = f.get([L[k], L[k + 1]], tf)
        r = overlap_ratio(new[L[k]], res[L[k]])
        if r is None or not res[L[k + 1]]:
            raise Blocked(f"ladder rung {L[k]!r} returned no usable data")
        for t in (L[k], L[k + 1]):  # the upper rung is sharper here, so keep this version of it
            new[t] = {d: x * r for d, x in res[t].items()}
    for t, pts in new.items():
        entry = store["terms"].setdefault(t, {})
        entry[key] = to_series(pts)
        entry[key + "_at"] = today
    print(f"  [{key}] ladder calibrated: " + ", ".join(f"{t} ~{level(store, t) or 0:.2f}" for t in L), flush=True)


def tier_for(store: dict, q: str) -> int:
    t = store["terms"].get(q, {})
    if "tier" in t:
        return t["tier"]
    lv = level(store, q)
    L = store["ladder"]
    if lv is None or lv <= 0:
        return 1 if len(L) > 1 else 0
    lvls = [max(level(store, a) or 1e-9, 1e-9) for a in L]
    return min(range(len(L)), key=lambda k: abs(math.log(lv) - math.log(lvls[k])))


def fetch_batch(f: Fetcher, store: dict, key: str, k: int, terms: list[str], today: str) -> None:
    L = store["ladder"]
    anchor = L[k]
    res = f.get([anchor] + terms, TIMEFRAMES[key][0])
    a = res[anchor]
    amean = sum(a.values()) / max(len(a), 1)
    if amean == 0 and k == 0:
        # The top anchor is the most searched term there is: all zeros means a soft block.
        raise Blocked(f"top anchor {anchor!r} came back all zeros")
    if amean < 0.5 and k > 0:
        # The anchor rounded to ~0: these terms are much bigger. Retry them one rung up next time.
        for t in terms:
            store["terms"].setdefault(t, {})["tier"] = k - 1
        print(f"    anchor {anchor!r} too small for {terms}; moving them up a rung", flush=True)
        return
    r = overlap_ratio(points(store["terms"][anchor][key]), a)
    if r is None:
        return
    for t in terms:
        raw = res[t]
        entry = store["terms"].setdefault(t, {})
        entry[key] = to_series({d: x * r for d, x in raw.items()}) if raw else entry.get(key)
        entry[key + "_at"] = today
        if key == "history":
            peak = max(raw.values()) if raw else 0
            if peak < 4 and k < len(L) - 1:
                entry["tier"] = k + 1           # too close to 0 at this rung: go lower next time
            elif peak >= 100 and k > 0 and sum(raw.values()) / max(len(raw), 1) > 3 * amean:
                entry["tier"] = k - 1           # far above the anchor: go higher next time
            else:
                entry.pop("tier", None)         # fine; recompute from level
            entry["lowprec"] = peak < 4 and k == len(L) - 1


def plan(store: dict, tracked: list[str], today: date) -> list[tuple[str, int, list[str]]]:
    """Batches of the stalest series, grouped by timeframe and ladder rung."""
    def due(q, key):
        at = store["terms"].get(q, {}).get(key + "_at")
        return at is None or (today - date.fromisoformat(at)).days >= REFRESH_DAYS
    def age(q, key):
        at = store["terms"].get(q, {}).get(key + "_at")
        return -1e9 if at is None else date.fromisoformat(at).toordinal()
    ladder = set(store["ladder"])
    by_level = sorted(tracked, key=lambda q: -(level(store, q) or 0))
    jobs = {"history": [q for q in tracked if q not in ladder and due(q, "history")],
            "recent": [q for q in by_level[:RECENT_TOP] if q not in ladder and due(q, "recent")]}
    batches = []
    for key, qs in jobs.items():
        qs.sort(key=lambda q: age(q, key))
        groups: dict[int, list[str]] = {}
        for q in qs:
            groups.setdefault(tier_for(store, q), []).append(q)
        for k, g in groups.items():
            for i in range(0, len(g), BATCH):
                batches.append((key, k, g[i:i + BATCH]))
    # stalest first overall, history before recent at equal age
    batches.sort(key=lambda b: (min(age(q, b[0]) for q in b[2]), b[0] != "history"))
    return batches


# ---------------------------------------------------------------- output
def build_output(store: dict, fragrances: list[dict], geo: str) -> None:
    L0 = store["ladder"][0]
    out_series = {}
    for key, (_, step) in TIMEFRAMES.items():
        last = max((max(points(t.get(key)), default="") for t in store["terms"].values()), default="")
        if not last:
            continue
        n = OUT_WEEKS if key == "history" else OUT_DAYS
        end = date.fromisoformat(last)
        dates = [(end - timedelta(days=step * (n - 1 - i))).isoformat() for i in range(n)]
        vals = {}
        for f in fragrances:
            p = points(store["terms"].get(f["query"], {}).get(key))
            if p:
                vals[f["query"]] = [p.get(d) for d in dates]
        out_series[key] = {"dates": dates, "values": vals}
    # One global scale: the highest weekly point of any fragrance = 100.
    top = max((x for v in out_series.get("history", {}).get("values", {}).values() for x in v if x), default=1)
    k = 100.0 / top
    def rnd(x):
        if x is None:
            return None
        x *= k
        return round(x, 1) if x >= 10 else round(x, 2) if x >= 1 else float(f"{x:.2g}")
    for s in out_series.values():
        s["values"] = {q: [rnd(x) for x in v] for q, v in s["values"].items()}
    have = set(out_series.get("history", {}).get("values", {}))
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "geo": geo or "Worldwide",
        "anchor": L0,
        "ladder": store["ladder"],
        "fragrances": [{k_: v for k_, v in f.items() if k_ not in ("db_name", "db_brand")} for f in fragrances if f["query"] in have],
        "updated": {q: store["terms"][q].get("history_at") for q in have},
        "series": out_series,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, separators=(",", ":"), ensure_ascii=False))
    print(f"Wrote {OUT} ({OUT.stat().st_size // 1024} KB): {len(have)}/{len(fragrances)} fragrances have data")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--geo", default="", help="ISO country code, empty = worldwide")
    ap.add_argument("--max-requests", type=int, default=int(os.environ.get("TRENDS_MAX_REQUESTS", 70)))
    ap.add_argument("--build-only", action="store_true")
    args = ap.parse_args()

    fragrances = json.loads((ROOT / "fragrances.json").read_text())
    tracked = [f["query"] for f in fragrances]
    store = load_store()
    for q in store["ladder"]:
        assert q in tracked, f"ladder term {q!r} must be in fragrances.json"

    if not args.build_only:
        today = datetime.now(timezone.utc).date()
        f = Fetcher(args.geo, args.max_requests)
        batches = plan(store, tracked, today)
        print(f"{len(batches)} batches due; budget {args.max_requests} requests", flush=True)
        calibrated = set()
        done = 0
        try:
            for key, k, terms in batches:
                if key not in calibrated:
                    calibrate(f, store, key, today.isoformat()); calibrated.add(key); save_store(store)
                print(f"  [{key}] rung {k}: {terms}", flush=True)
                fetch_batch(f, store, key, k, terms, today.isoformat())
                save_store(store); done += 1
        except Budget:
            print("Request budget used up for today.")
        except Blocked as e:
            why = f" ({e})" if str(e) else " (429)"
            print(f"Google is blocking requests{why}. Stopping early; progress is saved.")
        print(f"Done: {done}/{len(batches)} batches, {f.used} requests.")
        save_store(store)
    build_output(store, fragrances, args.geo)


if __name__ == "__main__":
    main()

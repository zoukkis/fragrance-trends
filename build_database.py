"""Build the browsable fragrance database (docs/data/fragrances-db.json).

Source: the Parfumo dataset published by TidyTuesday (2024-12-10), a community
scrape of parfumo.com (~59k fragrances). License of the underlying data is
unclear; see COMPLIANCE.md. We keep only factual fields (name, brand, year,
concentration, accords, notes, perfumers) plus a link back to the source page,
and drop Parfumo's user ratings.

Fragrances from fragrances.json (the Google-Trends-tracked list) are flagged and
added if the dataset is missing them (`db_name` / `db_brand` override the name/brand used for matching).
Tracked fragrances without a `family` get one derived from their top two accords,
written back to fragrances.json.

Usage:
    python build_database.py              # downloads source CSV (cached in .cache/)
"""
from __future__ import annotations

import json
import re
import unicodedata
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent
SRC_URL = ("https://raw.githubusercontent.com/rfordatascience/tidytuesday/main/"
           "data/2024/2024-12-10/parfumo_data_clean.csv")
SRC_CACHE = ROOT / ".cache" / "parfumo_data_clean.csv"
OUT = ROOT / "docs" / "data" / "fragrances-db.json"

NON_FRAGRANCE = re.compile(r"shave|rasage|body|deodorant|hair|cheveux|balm|lotion|soap|shower", re.I)


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def clean_name(name: str, brand: str, year: str | None, conc: str | None) -> str:
    """Variant rows (those with a Concentration) are named '<Name> <Brand> [<Year>] <Concentration>',
    e.g. 'Bleu de Chanel Chanel 2010 Eau de Toilette'. Strip that suffix. Rows without a
    Concentration already hold the plain name and are left alone."""
    if not conc or not name.endswith(" " + conc):
        return name
    n = name[: -len(conc) - 1]
    if year and n.endswith(" " + year):
        n = n[: -len(year) - 1]
    if n.endswith(" " + brand) and n[: -len(brand) - 1].strip():
        n = n[: -len(brand) - 1]
    return n.strip()


def split_list(v) -> list[str]:
    if not isinstance(v, str) or not v.strip():
        return []
    return [x.strip() for x in v.split(",") if x.strip()]


def load_source() -> pd.DataFrame:
    if not SRC_CACHE.exists():
        SRC_CACHE.parent.mkdir(exist_ok=True)
        print(f"Downloading {SRC_URL}")
        urllib.request.urlretrieve(SRC_URL, SRC_CACHE)
    return pd.read_csv(SRC_CACHE, dtype=str)


def main() -> None:
    df = load_source()
    tracked = json.loads((ROOT / "fragrances.json").read_text())

    df = df[df.Name.notna() & df.Brand.notna()]
    records = []
    for r in df.itertuples(index=False):
        year = str(int(float(r.Release_Year))) if isinstance(r.Release_Year, str) else None
        conc = r.Concentration.strip() if isinstance(r.Concentration, str) else None
        name = clean_name(r.Name.strip(), r.Brand.strip(), year, conc)
        year = int(year) if year else None
        records.append({
            "n": name,
            "b": r.Brand.strip(),
            "y": year,
            "c": conc,
            "a": split_list(r.Main_Accords),
            "t": split_list(r.Top_Notes),
            "m": split_list(r.Middle_Notes),
            "s": split_list(r.Base_Notes),  # base notes
            "p": [p.split(" / ")[0].strip() for p in split_list(r.Perfumers)],
            "u": r.URL.replace("https://www.parfumo.com/Perfumes/", "") if isinstance(r.URL, str) else None,
        })

    # Dedupe on name+brand+year+concentration, keeping the most complete record.
    def score(x):
        return len(x["a"]) + len(x["t"]) + len(x["m"]) + len(x["s"]) + len(x["p"]) + bool(x["y"])
    best: dict[tuple, dict] = {}
    for rec in records:
        k = (norm(rec["n"]), norm(rec["b"]), rec["y"], rec["c"])
        if k not in best or score(rec) > score(best[k]):
            best[k] = rec
    records = list(best.values())

    # Flag tracked fragrances: best-matching record = same brand, exact normalized name,
    # preferring the original release year. Add a stub if the dataset lacks it.
    added = families_filled = 0
    by_name: dict[str, list[dict]] = {}
    for r in records:
        by_name.setdefault(norm(r["n"]), []).append(r)
    for f in tracked:
        fn, fb = norm(f.get("db_name", f["name"])), norm(f.get("db_brand", f["brand"]))
        cands = [r for r in by_name.get(fn, []) if fb in norm(r["b"]) or norm(r["b"]) in fb]
        cands.sort(key=lambda r: (bool(NON_FRAGRANCE.search(r["c"] or "")), not (r["t"] or r["m"] or r["s"]), r["y"] != f.get("year"), -score(r)))
        if cands:
            cands[0]["q"] = f["query"]
            if not f.get("family") and cands[0]["a"]:
                f["family"] = " ".join(cands[0]["a"][:2])  # e.g. "Woody Spicy"
                families_filled += 1
            cands[0]["f"] = f.get("family")
        else:
            records.append({"n": f["name"], "b": f["brand"], "y": f.get("year"), "c": None,
                            "a": [], "t": [], "m": [], "s": [], "p": [], "u": None,
                            "q": f["query"], "f": f.get("family")})
            added += 1

    if families_filled:  # write derived families back so the trends dashboard can show them
        (ROOT / "fragrances.json").write_text(
            "[\n" + ",\n".join("  " + json.dumps(f, ensure_ascii=False) for f in tracked) + "\n]\n")

    records.sort(key=lambda r: (norm(r["b"]), norm(r["n"]), r["y"] or 0))

    # Intern repeated strings: brands, concentrations, accords/notes and perfumers
    # become indexes into lookup tables, which shrinks the file several times over.
    tables: dict[str, dict[str, int]] = {"brands": {}, "conc": {}, "terms": {}, "perfumers": {}}
    def idx(table: str, v: str) -> int:
        t = tables[table]
        return t.setdefault(v, len(t))
    slim = []
    for r in records:
        o = {"n": r["n"], "b": idx("brands", r["b"])}
        if r["y"]: o["y"] = r["y"]
        if r["c"]: o["c"] = idx("conc", r["c"])
        for k in "atms":
            if r[k]: o[k] = [idx("terms", x) for x in r[k]]
        if r["p"]: o["p"] = [idx("perfumers", x) for x in r["p"]]
        for k in ("u", "q", "f"):
            if r.get(k): o[k] = r[k]
        slim.append(o)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "source": "Parfumo dataset via TidyTuesday 2024-12-10 (scraped from parfumo.com)",
        "source_url": SRC_URL,
        "count": len(slim),
        **{k: list(v) for k, v in tables.items()},
        "fragrances": slim,
    }, ensure_ascii=False, separators=(",", ":")))
    print(f"{len(slim)} fragrances, {len(tables['brands'])} brands; "
          f"tracked matched {len(tracked) - added}/{len(tracked)}, added {added} stubs")
    print(f"Wrote {OUT} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()

"""Grow the Google-Trends-tracked list (fragrances.json) with popular fragrances from the database.

The source dataset has no gender field, so "men's" is approximated:
  - names with feminine cues (pour Femme, for Her, Donna, Lady, Girl, ...) are skipped,
  - fragrances whose main accord is Floral or Powdery are skipped (mostly feminine in practice),
  - anything listed in exclude.txt (one "Brand | Name" per line) is skipped.
Popularity = Parfumo rating count summed over a fragrance's concentrations. It is used only to
choose the list and is never published.

The hand-curated entries already in fragrances.json are kept first. Added entries get "auto": true.
A review file candidates.csv lists what was added and why.

Usage:
    python select_tracked.py            # grow to 2000 tracked fragrances
    python select_tracked.py --total 1000
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path

from build_database import NON_FRAGRANCE, clean_name, load_source, norm, split_list

ROOT = Path(__file__).parent
FEMININE = re.compile(
    r"\b(femme|donna|woman|women|her|she|lady|ladies|girl|girls|mademoiselle|madame|miss|elle|fille|"
    r"signora|princess|queen|belle|bella|feminin|féminin|pour elle|for her|bloom|blossom)\b", re.I)
# Shorter brand names people actually type into Google.
BRAND_SHORT = {
    "Yves Saint Laurent": "YSL", "Maison Francis Kurkdjian": "Kurkdjian", "Jean Paul Gaultier": "Gaultier",
    "Giorgio Armani": "Armani", "Emporio Armani": "Armani", "Dolce & Gabbana": "Dolce Gabbana",
    "Viktor & Rolf": "Viktor Rolf", "Abercrombie & Fitch": "Abercrombie", "Maison Margiela": "Margiela",
    "Hugo Boss": "Boss", "By Kilian": "Kilian", "Kilian Paris": "Kilian", "Frédéric Malle": "Frederic Malle",
    "Editions de Parfums Frédéric Malle": "Frederic Malle", "Hermès": "Hermes", "Roja Parfums": "Roja",
    "Roja Dove": "Roja", "Paco Rabanne": "Paco Rabanne", "Rabanne": "Rabanne", "Christian Dior": "Dior",
    "Guerlain": "Guerlain", "Bvlgari": "Bvlgari", "Bulgari": "Bvlgari", "Carolina Herrera": "Carolina Herrera",
    "Al Haramain / الحرمين": "Al Haramain",
}


def ascii_fold(s: str) -> str:
    import unicodedata
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().strip()


def short_brand(brand: str) -> str:
    b = brand.split(" / ")[0]
    b = re.sub(r"\s*\(.*?\)", "", b).strip()
    return BRAND_SHORT.get(brand, BRAND_SHORT.get(b, b))


def make_query(name: str, brand: str) -> str:
    b = short_brand(brand)
    n = name.replace(" - ", " ")
    q = n if norm(b) in norm(n) or norm(n).startswith(norm(b)) else f"{b} {n}"
    q = re.sub(r"[“”\"*]", "", ascii_fold(q))
    return re.sub(r"\s+", " ", q).strip()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--total", type=int, default=2000)
    args = ap.parse_args()

    tracked = json.loads((ROOT / "fragrances.json").read_text())
    curated = [f for f in tracked if not f.get("auto")]
    have = {(norm(f.get("db_name", f["name"])), norm(f.get("db_brand", f["brand"]))) for f in curated}
    queries = {f["query"].lower() for f in curated}
    excl_path = ROOT / "exclude.txt"
    exclude = set()
    if excl_path.exists():
        for line in excl_path.read_text().splitlines():
            if "|" in line and not line.strip().startswith("#"):
                b, n = (x.strip() for x in line.split("|", 1))
                exclude.add((norm(n), norm(b)))

    # Group concentrations of the same fragrance and sum their rating counts.
    groups: dict[tuple, dict] = {}
    df = load_source()
    df = df[df.Name.notna() & df.Brand.notna()]
    for r in df.itertuples(index=False):
        conc = r.Concentration.strip() if isinstance(r.Concentration, str) else None
        if conc and NON_FRAGRANCE.search(conc):
            continue
        year = str(int(float(r.Release_Year))) if isinstance(r.Release_Year, str) else None
        name = clean_name(r.Name.strip(), r.Brand.strip(), year, conc)
        key = (norm(name), norm(r.Brand))
        g = groups.setdefault(key, {"name": name, "brand": r.Brand.strip(), "year": None, "ratings": 0, "accords": []})
        g["ratings"] += int(float(r.Rating_Count)) if isinstance(r.Rating_Count, str) else 0
        if year and (g["year"] is None or int(year) < g["year"]):
            g["year"] = int(year)
        if not g["accords"]:
            g["accords"] = split_list(r.Main_Accords)

    picked, skipped = [], {"feminine name": 0, "floral/powdery": 0, "excluded": 0, "already tracked": 0}
    for key, g in sorted(groups.items(), key=lambda kv: -kv[1]["ratings"]):
        if len(curated) + len(picked) >= args.total or g["ratings"] == 0:
            break
        if key in have:
            skipped["already tracked"] += 1; continue
        if key in exclude:
            skipped["excluded"] += 1; continue
        if FEMININE.search(g["name"]):
            skipped["feminine name"] += 1; continue
        if g["accords"] and g["accords"][0] in ("Floral", "Powdery"):
            skipped["floral/powdery"] += 1; continue
        q = make_query(g["name"], g["brand"])
        if q.lower() in queries or len(q) < 4:
            continue
        queries.add(q.lower())
        picked.append({"name": g["name"], "brand": g["brand"], "query": q, "year": g["year"],
                       "db_name": g["name"], "db_brand": g["brand"], "auto": True, "_ratings": g["ratings"]})

    with open(ROOT / "candidates.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["rank", "brand", "name", "query", "year", "popularity (rating count)"])
        for i, p in enumerate(picked, 1):
            w.writerow([i, p["brand"], p["name"], p["query"], p["year"] or "", p["_ratings"]])
    for p in picked:
        del p["_ratings"]
    out = curated + picked
    (ROOT / "fragrances.json").write_text("[\n" + ",\n".join("  " + json.dumps(f, ensure_ascii=False) for f in out) + "\n]\n")
    print(f"{len(curated)} curated + {len(picked)} added = {len(out)} tracked. Skipped: {skipped}")
    print("Review the additions in candidates.csv; add unwanted ones to exclude.txt as 'Brand | Name' and rerun.")


if __name__ == "__main__":
    main()

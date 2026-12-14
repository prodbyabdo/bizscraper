"""
import_gmaps.py - clean the Google Maps list-scraper CSV export(s).

The export is the raw results list (class-name columns like xxVWCe / W4Efsd / UsdlK),
where fields shift between columns. This picks each field by what it looks like.

Usage:
  python import_gmaps.py "D:/new backup/google-2026-12-09.csv" [more.csv ...]
  python import_gmaps.py "D:/new backup/*.csv"

Output: data/gmaps_places.csv (appends + de-duplicates across runs)
"""
import csv
import glob
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import (classify_category, classify_link, domain_of, governorate_of,
                    in_bbox, normalize_phone, norm_name, owner_from_name)

from settings import DATA
OUT = DATA / "gmaps_places.csv"
FIELDS = ["place_key", "name", "category", "sector", "subsector", "address", "governorate",
          "lat", "lon", "phone", "website", "domain", "facebook", "instagram", "whatsapp",
          "linkedin", "rating", "reviews", "owner_hint", "sponsored", "maps_url", "source_file"]

_STATUS = re.compile(r"^(open|closed|closes|opens|open 24|temporarily|permanently|·)", re.I)


def _looks_like_address(v: str) -> bool:
    v = (v or "").strip()
    return bool(v) and not _STATUS.match(v) and v not in ("·",) and not v.startswith("·")


def parse_row(r: dict, src: str) -> dict | None:
    name = (r.get("xxVWCe") or r.get("qBF1Pd") or "").strip()
    href = r.get("hfpxzc href", "")
    if not name or "/maps/place/" not in href:
        return None
    m = re.search(r"!3d(-?[\d.]+)!4d(-?[\d.]+)", href)
    lat, lon = (m.group(1), m.group(2)) if m else ("", "")
    pid = re.search(r"!1s(0x[0-9a-f]+:0x[0-9a-f]+)", href)
    place_key = pid.group(1) if pid else norm_name(name) + "|" + lat[:7] + "|" + lon[:7]

    # address: first address-looking value among the W4Efsd slots after the category
    address = ""
    for k in ("W4Efsd (3)", "W4Efsd (4)", "W4Efsd (5)"):
        v = (r.get(k) or "").strip().lstrip("·").strip()
        if _looks_like_address(v) and not re.match(r"^\d{1,2}:\d{2}", v):
            address = v
            break

    category = (r.get("W4Efsd") or "").strip()
    sector, subsector = classify_category(category, name)

    links = {"website": "", "facebook": "", "instagram": "", "whatsapp": "", "linkedin": ""}
    sponsored = (r.get("jHLihd") or "").strip().lower() == "sponsored"
    for k in ("lcr4fd href", "bm892c href"):
        kind, url = classify_link(r.get(k, ""))
        if kind in links and not links[kind]:
            links[kind] = url

    rating = (r.get("MW4etd") or "").strip()
    reviews = re.sub(r"[^\d]", "", r.get("UY7F9") or "")

    return {
        "place_key": place_key,
        "name": name,
        "category": category,
        "sector": sector,
        "subsector": subsector,
        "address": address,
        "governorate": governorate_of(lat, lon, address),
        "lat": lat, "lon": lon,
        "phone": normalize_phone(r.get("UsdlK", "")),
        "website": links["website"],
        "domain": domain_of(links["website"]),
        "facebook": links["facebook"],
        "instagram": links["instagram"],
        "whatsapp": links["whatsapp"],
        "linkedin": links["linkedin"],
        "rating": rating,
        "reviews": reviews,
        "owner_hint": owner_from_name(name),
        "sponsored": "yes" if sponsored else "",
        "maps_url": href.split("?")[0],
        "source_file": Path(src).name,
    }


def _score(row: dict) -> int:
    return sum(1 for v in row.values() if v)


def main(paths: list[str]):
    files = [f for p in paths for f in (glob.glob(p) or [p])]
    existing = {}
    if OUT.exists():
        with open(OUT, encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                existing[row["place_key"]] = row

    added = updated = skipped = 0
    for fp in files:
        with open(fp, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                row = parse_row(r, fp)
                if not row:
                    skipped += 1
                    continue
                if row["lat"] and not in_bbox(row["lat"], row["lon"]):
                    skipped += 1
                    continue
                old = existing.get(row["place_key"])
                if old is None:
                    existing[row["place_key"]] = row
                    added += 1
                elif _score(row) > _score(old):
                    existing[row["place_key"]] = row
                    updated += 1

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(existing.values())

    rows = list(existing.values())
    n = len(rows) or 1
    print(f"files: {len(files)}  added: {added}  updated: {updated}  skipped: {skipped}  total: {len(rows)}")
    for col in ("sector", "address", "phone", "website", "facebook", "instagram", "owner_hint"):
        filled = sum(1 for r in rows if r.get(col))
        print(f"  {col:12} {filled:5} / {len(rows)}  ({filled * 100 // n}%)")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])

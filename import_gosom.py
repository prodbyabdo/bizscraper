"""
import_gosom.py - merge gosom/google-maps-scraper CSV output into data/gmaps_places.csv
(same schema and de-duplication as import_gmaps.py, so both sources share one file).

Usage:
  python import_gosom.py data/raw/gosom_p1.csv [more.csv ...]
"""
import csv
import glob
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import (classify_category, classify_link, domain_of, governorate_of, in_bbox,
                    normalize_phone, norm_name, owner_from_name)
from import_gmaps import FIELDS, OUT, _score

csv.field_size_limit(10_000_000)

EMAIL_RX = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
BAD_EMAIL = re.compile(r"\.(png|jpe?g|gif|webp|svg)$|@(sentry|example|domain|email)\.|wixpress|u003e", re.I)


def _emails(raw: str) -> list[str]:
    out = []
    for e in EMAIL_RX.findall(raw or ""):
        e = e.lower().strip(".")
        if not BAD_EMAIL.search(e) and e not in out:
            out.append(e)
    return out


def _owner(raw: str, title: str) -> str:
    try:
        o = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        return ""
    name = (o.get("name") or "").strip() if isinstance(o, dict) else ""
    name = re.sub(r"\s*\((owner|المالك)\)\s*$", "", name, flags=re.I).strip()
    # Google's "owner" is the listing account; often just the business name again
    if name and norm_name(name) != norm_name(title) and norm_name(name) not in norm_name(title):
        return name
    return ""


def _address(r: dict) -> str:
    addr = (r.get("address") or "").strip()
    if addr:
        return addr
    try:
        ca = json.loads(r.get("complete_address") or "{}")
        return ", ".join(v for v in (ca.get("street"), ca.get("borough"), ca.get("city")) if v)
    except json.JSONDecodeError:
        return ""


def parse_row(r: dict, src: str) -> dict | None:
    title = (r.get("title") or "").strip()
    if not title:
        return None
    lat, lon = (r.get("latitude") or "").strip(), (r.get("longitude") or "").strip()
    place_key = (r.get("data_id") or "").strip() or (r.get("cid") or "").strip() \
        or f"{norm_name(title)}|{lat[:7]}|{lon[:7]}"

    tag = (r.get("input_id") or "").split("|")  # sector|subsector|area|governorate from our queries
    category = (r.get("category") or "").strip()
    sector, subsector = classify_category(category, title)
    if not sector and len(tag) >= 2:
        sector, subsector = tag[0], tag[1]

    links = {"website": "", "facebook": "", "instagram": "", "whatsapp": "", "linkedin": ""}
    kind, url = classify_link(r.get("website", ""))
    if kind in links:
        links[kind] = url

    address = _address(r)
    emails = _emails(r.get("emails", ""))
    owner = owner_from_name(title) or _owner(r.get("owner", ""), title)

    return {
        "place_key": place_key,
        "name": title,
        "category": category,
        "sector": sector,
        "subsector": subsector,
        "address": address,
        "governorate": governorate_of(lat, lon, address) or (tag[3] if len(tag) > 3 else ""),
        "lat": lat, "lon": lon,
        "phone": normalize_phone(r.get("phone", "")),
        "website": links["website"],
        "domain": domain_of(links["website"]),
        "facebook": links["facebook"],
        "instagram": links["instagram"],
        "whatsapp": links["whatsapp"],
        "linkedin": links["linkedin"],
        "rating": r.get("review_rating", ""),
        "reviews": r.get("review_count", ""),
        "owner_hint": owner,
        "sponsored": "",
        "maps_url": (r.get("link") or "").split("?")[0],
        "source_file": Path(src).name,
        "emails": ";".join(emails),
        "status": r.get("status", ""),
        "area": tag[2] if len(tag) > 2 else "",
    }


ALL_FIELDS = FIELDS + [f for f in ("emails", "status", "area") if f not in FIELDS]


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
                if not row or (row["lat"] and not in_bbox(row["lat"], row["lon"])):
                    skipped += 1
                    continue
                old = existing.get(row["place_key"])
                if old is None:
                    existing[row["place_key"]] = row
                    added += 1
                else:
                    merged = {**row, **{k: v for k, v in old.items() if v and not row.get(k)}}
                    if _score(merged) > _score(old):
                        existing[row["place_key"]] = merged
                        updated += 1

    with open(OUT, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=ALL_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(existing.values())

    rows = list(existing.values())
    n = len(rows) or 1
    print(f"files: {len(files)}  added: {added}  updated: {updated}  skipped: {skipped}  total: {len(rows)}")
    by_sector = {}
    for r in rows:
        by_sector[r.get("sector") or "(none)"] = by_sector.get(r.get("sector") or "(none)", 0) + 1
    print("  by sector:", by_sector)
    for col in ("phone", "website", "emails", "facebook", "instagram", "owner_hint", "address"):
        filled = sum(1 for r in rows if r.get(col))
        print(f"  {col:12} {filled:5} / {len(rows)}  ({filled * 100 // n}%)")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])

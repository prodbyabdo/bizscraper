"""
seed_overture.py - turn the Cairo/Giza slice of Overture Maps Places into sector rows.

Input : data/overture_cairo.parquet   (made once from the public S3 release)
Output: data/overture_places.csv       (same columns as gmaps_places.csv)

Re-download the slice (about 4 minutes):
  python seed_overture.py --download
"""
import csv
import sys
from collections import Counter
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).parent))
from common import (BBOX, classify_category, classify_link, domain_of, governorate_of,
                    normalize_phone, norm_name, owner_from_name)
from import_gosom import ALL_FIELDS

from settings import DATA, OVERTURE_PARQUET as PARQUET
OUT = DATA / "overture_places.csv"
RELEASE = "2026-11-18.0"

# Big-retail subsectors that are mostly small shops: keep only chain-like rows
CHAIN_ONLY = {"Fashion", "Electronics", "Mobile Phones", "Pharmacy", "Grocery (small)",
              "Home Improvement", "Furniture", "Home Goods", "Sporting Goods", "Baby & Kids",
              "Home Appliances"}


def download():
    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2';")
    src = f"s3://overturemaps-us-west-2/release/{RELEASE}/theme=places/type=place/*.parquet"
    lon0, lat0, lon1, lat1 = BBOX
    con.execute(f"""COPY (SELECT * FROM read_parquet('{src}')
        WHERE bbox.xmin BETWEEN {lon0} AND {lon1} AND bbox.ymin BETWEEN {lat0} AND {lat1})
        TO '{PARQUET.as_posix()}' (FORMAT parquet)""")


def main():
    con = duckdb.connect()
    rows = con.execute(f"""
        SELECT id,
               names.primary AS name,
               basic_category,
               taxonomy.primary AS tax_primary,
               array_to_string(taxonomy.hierarchy, ' ') AS tax_path,
               websites, emails, socials, phones,
               brand.names.primary AS brand,
               addresses[1].freeform AS street,
               addresses[1].locality AS locality,
               ST_Y(ST_Centroid(geometry)) AS lat, ST_X(ST_Centroid(geometry)) AS lon,
               confidence, operating_status
        FROM '{PARQUET.as_posix()}'
        WHERE names.primary IS NOT NULL
          AND coalesce(operating_status, 'open') NOT IN ('permanently_closed', 'closed')
          AND confidence >= 0.4
    """).fetchall() if _has_spatial(con) else _fetch_no_spatial(con)

    # chain detection: same normalised name at 3+ locations
    name_counts = Counter(norm_name(r[1]) for r in rows)

    out, by_sector = [], Counter()
    for (pid, name, basic, tax_primary, tax_path, websites, emails, socials, phones, brand,
         street, locality, lat, lon, conf, status) in rows:
        sector, sub = classify_category(tax_primary, tax_path, basic, name)
        if not sector:
            continue
        links = {"website": "", "facebook": "", "instagram": "", "whatsapp": "", "linkedin": ""}
        for u in (websites or []) + (socials or []):
            kind, url = classify_link(u)
            if kind in links and not links[kind]:
                links[kind] = url
        if sector == "Big Retail" and sub in CHAIN_ONLY:
            if not (brand or links["website"] or name_counts[norm_name(name)] >= 3):
                continue
        address = ", ".join(x for x in (street, locality) if x)
        phone = next((p for p in (normalize_phone(x) for x in (phones or [])) if p), "")
        row = {
            "place_key": "ovt:" + pid,
            "name": name, "category": tax_primary or basic or "",
            "sector": sector, "subsector": sub,
            "address": address,
            "governorate": governorate_of(lat, lon, address),
            "lat": f"{lat:.7f}", "lon": f"{lon:.7f}",
            "phone": phone,
            "website": links["website"], "domain": domain_of(links["website"]),
            "facebook": links["facebook"], "instagram": links["instagram"],
            "whatsapp": links["whatsapp"], "linkedin": links["linkedin"],
            "rating": "", "reviews": "",
            "owner_hint": owner_from_name(name),
            "sponsored": "", "maps_url": "",
            "source_file": f"overture {RELEASE}",
            "emails": ";".join(e.lower() for e in (emails or [])),
            "status": status or "", "area": locality or "",
        }
        out.append(row)
        by_sector[(sector, sub)] += 1

    with open(OUT, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=ALL_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(out)

    n = len(out) or 1
    print(f"overture rows kept: {len(out)} of {len(rows)} named places")
    sectors = Counter()
    for (s, _), c in by_sector.items():
        sectors[s] += c
    for s, c in sectors.most_common():
        subs = ", ".join(f"{ss} {cc}" for (s2, ss), cc in by_sector.most_common() if s2 == s)
        print(f"  {s:12} {c:6}   {subs}")
    for col in ("phone", "website", "emails", "facebook", "instagram", "linkedin", "owner_hint"):
        filled = sum(1 for r in out if r[col])
        print(f"  {col:11} {filled:6} ({filled * 100 // n}%)")


def _has_spatial(con) -> bool:
    try:
        con.execute("INSTALL spatial; LOAD spatial;")
        return True
    except duckdb.Error:
        return False


def _fetch_no_spatial(con):
    return con.execute(f"""
        SELECT id, names.primary, basic_category, taxonomy.primary,
               array_to_string(taxonomy.hierarchy, ' '), websites, emails, socials, phones,
               brand.names.primary, addresses[1].freeform, addresses[1].locality,
               (bbox.ymin + bbox.ymax) / 2, (bbox.xmin + bbox.xmax) / 2,
               confidence, operating_status
        FROM '{PARQUET.as_posix()}'
        WHERE names.primary IS NOT NULL
          AND coalesce(operating_status, 'open') NOT IN ('permanently_closed', 'closed')
          AND confidence >= 0.4
    """).fetchall()


if __name__ == "__main__":
    if "--download" in sys.argv:
        download()
    main()

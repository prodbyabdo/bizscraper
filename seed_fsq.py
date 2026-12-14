"""
seed_fsq.py - turn the Cairo/Giza slice of Foursquare OS Places (Apache-2.0) into sector rows.

Input : data/raw/fsq_cairo_giza.parquet  (pulled with DuckDB from the Hugging Face mirror
        do-me/foursquare_places_100M - an ungated Apache-2.0 copy of the 2024-11 release - bbox only)
Output: data/fsq_places.csv  (same columns as overture_places.csv), merged by build_master.py
"""
import csv
import sys
from collections import Counter
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).parent))
from common import (classify_category, domain_of, governorate_of, normalize_phone, norm_name,
                    owner_from_name)
from import_gosom import ALL_FIELDS
from seed_overture import CHAIN_ONLY

from settings import DATA, FSQ_PARQUET as PARQUET
OUT = DATA / "fsq_places.csv"


def main():
    con = duckdb.connect()
    rows = con.execute(f"""
        SELECT fsq_place_id, name, latitude, longitude, address, locality, tel, website, email,
               facebook_id, instagram, array_to_string(fsq_category_labels, ' | ') AS cats
        FROM '{PARQUET.as_posix()}'
        WHERE name IS NOT NULL AND date_closed IS NULL
    """).fetchall()
    cols = [c[0] for c in con.execute(f"DESCRIBE SELECT * FROM '{PARQUET.as_posix()}'").fetchall()]
    newest = con.execute(f"SELECT max(date_refreshed) FROM '{PARQUET.as_posix()}'").fetchone()[0]
    label = (f"foursquare os places portal (refreshed to {newest})" if "unresolved_flags" in cols
             else "foursquare os places 2024-11 (hf mirror)")
    name_counts = Counter(norm_name(r[1]) for r in rows)
    out, by_sector = [], Counter()
    for pid, name, lat, lon, street, locality, tel, web, email, fb, ig, cats in rows:
        sector, sub = classify_category(cats or "", name)
        if not sector:
            continue
        web = (web or "").strip()
        if sector == "Big Retail" and sub in CHAIN_ONLY and not (web or name_counts[norm_name(name)] >= 3):
            continue
        address = ", ".join(x for x in (street, locality) if x)
        gov = governorate_of(lat, lon, address)
        if gov not in ("Cairo", "Giza"):
            continue
        out.append({
            "place_key": "fsq:" + pid, "name": name, "category": (cats or "").split(" | ")[0],
            "sector": sector, "subsector": sub, "address": address, "governorate": gov,
            "lat": f"{lat:.7f}", "lon": f"{lon:.7f}", "phone": normalize_phone(tel or ""),
            "website": web, "domain": domain_of(web),
            "facebook": f"https://www.facebook.com/{int(fb)}" if fb else "",
            "instagram": f"https://www.instagram.com/{ig.lstrip('@')}" if ig else "",
            "whatsapp": "", "linkedin": "", "rating": "", "reviews": "",
            "owner_hint": owner_from_name(name), "sponsored": "", "maps_url": "",
            "source_file": label,
            "emails": (email or "").lower(), "status": "", "area": locality or "",
        })
        by_sector[sector] += 1
    with open(OUT, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=ALL_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(out)
    print(f"foursquare rows kept: {len(out)} of {len(rows)} open named places; by sector {dict(by_sector)}")


if __name__ == "__main__":
    main()

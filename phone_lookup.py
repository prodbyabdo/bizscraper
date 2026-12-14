"""
phone_lookup.py - find phones for master rows that have none, by searching Google Maps for each one.

  python phone_lookup.py queries     # write <data>/queries/phone_lookup.txt (one Maps search per row)
  python run_maps.py --queries <data>/queries/phone_lookup.txt --depth 1     # the searches (run.py phones)
  python phone_lookup.py apply       # match results back -> <data>/phone_lookup.csv, read by build_master.py

Each search carries the row's Place ID, so a result is only used for the row that asked for it, and only
when it is plausibly the same business:
  - full name match (the row's whole name appears in the result's name, spaces ignored): anywhere within
    40 km - another branch or the head office of the same company has a usable company phone;
  - partial name match (half the words shared): only within 1 km.
Results that don't match are still kept by import_gosom as new Google Maps places.
"""
import csv
import glob
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import normalize_phone, norm_name  # noqa: E402
from settings import AREA, DATA, MASTER, QUERIES, RAW  # noqa: E402

QFILE = QUERIES / "phone_lookup.txt"
OUT = DATA / "phone_lookup.csv"
ORDER = {"Real Estate": 0, "Big Retail": 1, "Clinics": 2, "Restaurants": 3}


def read(p):
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def queries():
    rows = [r for r in read(MASTER) if not r["Company Phone"].strip() and r["Company Name"].strip()]
    rows.sort(key=lambda r: ORDER.get(r["Sector"], 9))
    country = AREA.get("country", "Egypt")
    lines = []
    for r in rows:
        where = ", ".join(x for x in (r.get("Area", ""), r["Governorate"], country) if x)
        name = r["Company Name"].replace("#!#", " ").replace("\n", " ").strip()
        tag = "|".join([r["Sector"], r["Sub-Sector"], r.get("Area", ""), r["Governorate"], r["Place ID"]])
        lines.append(f"{name}, {where} #!# {tag}")
    QUERIES.mkdir(parents=True, exist_ok=True)
    QFILE.write_text("\n".join(lines), encoding="utf-8")
    by = {}
    for r in rows:
        by[r["Sector"]] = by.get(r["Sector"], 0) + 1
    print(f"{len(lines)} searches -> {QFILE}  {by}")


def dist_m(a_lat, a_lon, b_lat, b_lon):
    try:
        a_lat, a_lon, b_lat, b_lon = map(float, (a_lat, a_lon, b_lat, b_lon))
    except (TypeError, ValueError):
        return None
    k = math.pi / 180
    x = (b_lon - a_lon) * k * math.cos((a_lat + b_lat) / 2 * k)
    return math.hypot(x, (b_lat - a_lat) * k) * 6_371_000


def same_name(a, b):
    ta, tb = set(norm_name(a).split()), set(norm_name(b).split())
    if not ta or not tb:
        return False
    return len(ta & tb) >= max(1, math.ceil(min(len(ta), len(tb)) / 2))


def squash(name):
    return "".join(norm_name(name).split())


def full_name(a, b):
    sa, sb = squash(a), squash(b)
    return len(sa) >= 4 and sa in sb


def apply():
    master = {r["Place ID"]: r for r in read(MASTER)}
    found, seen, tried = {}, set(), 0
    for fp in sorted(glob.glob(str(RAW / "batches" / "phone_lookup_*.csv"))):
        for g in read(fp):
            tag = (g.get("input_id") or "").split("|")
            if len(tag) < 5:
                continue
            key = tag[4]
            seen.add(key)
            m = master.get(key)
            phone = normalize_phone(g.get("phone", ""))
            if not m or not phone or key in found:
                continue
            tried += 1
            d = dist_m(m["Latitude"], m["Longitude"], g.get("latitude"), g.get("longitude"))
            title = g.get("title", "")
            near = d is None or d < 1000
            if (full_name(m["Company Name"], title) and (d is None or d < 40_000)) or (near and same_name(m["Company Name"], title)):
                found[key] = {"place_key": key, "phone": phone, "website": g.get("website", ""),
                              "fill_source": "Google Maps name lookup"}
    with open(OUT, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["place_key", "phone", "website", "fill_source"])
        w.writeheader()
        w.writerows(found.values())
    print(f"searched {len(seen)} rows, {tried} results with a phone, {len(found)} matched -> {OUT}")


if __name__ == "__main__":
    {"queries": queries, "apply": apply}[sys.argv[1] if len(sys.argv) > 1 else "queries"]()

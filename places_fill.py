"""
places_fill.py - fill phone / website gaps on Tier A/B rows from Geoapify (OpenStreetMap POIs).

Pulls whole categories over the Cairo/Giza box (1 credit per 20 places, free 3,000 credits/day),
caches them in data/geoapify_places.jsonl, then matches them to master rows:
  same place = name-token overlap >= 0.6 and <= 200 m apart (or identical name <= 1 km).
Only blanks are filled; every filled value is tagged "Geoapify/OSM". Nothing is overwritten.

Usage: python places_fill.py [--credits 2500] [--match-only]
"""
import argparse
import csv
import json
import math
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from common import BBOX, clean_url, domain_of, normalize_phone, norm_name, NOT_A_WEBSITE, SOCIAL_HOSTS
from keys import key
from lookup_search import log_credit

csv.field_size_limit(10_000_000)
from settings import DATA, MASTER  # area + data folder: config/areas/*.yaml
CACHE = DATA / "geoapify_places.jsonl"
OUT = DATA / "places_fill.csv"
CATEGORIES = ["healthcare", "office.estate_agent", "commercial.supermarket", "commercial.shopping_mall",
              "commercial.department_store", "commercial.marketplace", "commercial.furniture_and_interior",
              "commercial.elektronics", "commercial.clothing", "catering.restaurant", "catering.fast_food",
              "catering.cafe"]
GENERIC = {"the", "and", "of", "el", "al", "clinic", "center", "centre", "restaurant", "cafe", "store",
           "مطعم", "عيادة", "مركز", "صيدلية", "كافيه"}


def toks(s):
    return {t for t in norm_name(s or "").split() if len(t) > 1 and t not in GENERIC}


def dist_m(a, b, c, d):
    dx = (d - b) * 111320 * math.cos(math.radians((a + c) / 2))
    return math.hypot((c - a) * 110540, dx)


def fetch(budget: int):
    done_cats = set()
    if CACHE.exists():
        for line in open(CACHE, encoding="utf-8"):
            d = json.loads(line)
            if d.get("_done"):
                done_cats.add(d["_done"])
    spent = 0
    w, s, e, n = BBOX[0], BBOX[1], BBOX[2], BBOX[3]
    with open(CACHE, "a", encoding="utf-8") as fh:
        for cat in CATEGORIES:
            if cat in done_cats:
                continue
            offset = 0
            while spent < budget:
                for attempt in range(3):
                    try:
                        r = requests.get("https://api.geoapify.com/v2/places", timeout=60, params={
                            "categories": cat, "filter": f"rect:{w},{n},{e},{s}", "limit": 500,
                            "offset": offset, "apiKey": key("GEOAPIFY_API_KEY")})
                        break
                    except requests.RequestException:
                        time.sleep(10)
                else:
                    return spent
                if r.status_code != 200:
                    print("geoapify", cat, r.status_code, r.text[:120], flush=True)
                    return spent
                feats = r.json().get("features", [])
                cost = max(1, math.ceil(len(feats) / 20))
                spent += cost
                log_credit("geoapify", "places", f"{cat} offset {offset}", f"{len(feats)} places, {cost} credits")
                for f in feats:
                    p = f["properties"]
                    ph = (p.get("contact") or {}).get("phone") or (p.get("datasource", {}).get("raw") or {}).get("phone", "")
                    web = p.get("website") or (p.get("datasource", {}).get("raw") or {}).get("website", "")
                    if ph or web:
                        fh.write(json.dumps({"name": p.get("name", ""), "name_en": (p.get("name_international") or {}).get("en", ""),
                                             "lat": p.get("lat"), "lon": p.get("lon"), "phone": ph, "website": web},
                                            ensure_ascii=False) + "\n")
                fh.flush()
                print(f"  {cat} offset {offset}: {len(feats)} places (credits so far {spent})", flush=True)
                if len(feats) < 500:
                    fh.write(json.dumps({"_done": cat}) + "\n")
                    break
                offset += 500
                time.sleep(0.5)
            if spent >= budget:
                break
    return spent


def match():
    places = []
    for line in open(CACHE, encoding="utf-8"):
        d = json.loads(line)
        if "_done" not in d and d.get("lat"):
            d["t"] = toks(d["name"]) | toks(d["name_en"])
            places.append(d)
    grid = {}
    for p in places:
        grid.setdefault((round(p["lat"], 2), round(p["lon"], 2)), []).append(p)
    hosts = [h for hs in SOCIAL_HOSTS.values() for h in hs] + list(NOT_A_WEBSITE)
    with open(MASTER, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    out = []
    for r in rows:
        if r["Tier"] not in ("A", "B") or (r["Company Phone"] and r["Company Website"]):
            continue
        try:
            lat, lon = float(r.get("Latitude") or r.get("lat") or "nan"), float(r.get("Longitude") or r.get("lon") or "nan")
        except ValueError:
            continue
        if math.isnan(lat):
            continue
        rt = toks(r["Company Name"])
        if not rt:
            continue
        best = None
        for dlat in (-0.01, 0, 0.01):
            for dlon in (-0.01, 0, 0.01):
                for p in grid.get((round(lat + dlat, 2), round(lon + dlon, 2)), []):
                    ov = len(rt & p["t"]) / len(rt)
                    dm = dist_m(lat, lon, p["lat"], p["lon"])
                    if (ov >= 0.6 and dm <= 200) or (ov == 1 and rt == p["t"] and dm <= 1000):
                        if not best or dm < best[0]:
                            best = (dm, p)
        if not best:
            continue
        p = best[1]
        pph, pweb = str(p["phone"] or ""), str(p["website"] or "")
        phone = normalize_phone(pph.split(";")[0]) if not r["Company Phone"] and pph else ""
        web = ""
        if not r["Company Website"] and pweb:
            d = domain_of(clean_url(pweb))
            if d and not any(d == h or d.endswith("." + h) for h in hosts):
                web = clean_url(pweb)
        if phone or web:
            out.append({"place_key": r["Place ID"], "phone": phone, "website": web, "fill_source": "Geoapify/OSM"})
    with open(OUT, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["place_key", "phone", "website", "fill_source"])
        w.writeheader()
        w.writerows(out)
    print(f"places cached: {len(places)}; rows filled: {len(out)} "
          f"(phone {sum(1 for o in out if o['phone'])}, website {sum(1 for o in out if o['website'])})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--credits", type=int, default=2500, help="Geoapify credits to spend this run (free: 3,000/day)")
    ap.add_argument("--match-only", action="store_true")
    a = ap.parse_args()
    if not a.match_only:
        print("geoapify credits spent this run:", fetch(a.credits))
    match()


if __name__ == "__main__":
    main()

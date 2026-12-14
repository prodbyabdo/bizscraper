"""
yello_scrape.py - Cairo + Giza businesses from egyptyello.com category listing pages.

Polite: 1 request at a time, a delay between pages, resumable (data/raw/yello_done.txt), listing
pages only (robots.txt allows /category/). Stops at once on 403/429 or any challenge/CAPTCHA page.
Listing cards give name, address, phone and map position; emails are behind the site's paid tier
and are not collected.

Output: data/yello_places.csv (same columns as overture_places.csv), merged by build_master.py.
Usage: python yello_scrape.py [--delay 6] [--max-pages 0]
"""
import argparse
import csv
import html
import re
import sys
import time
from pathlib import Path

import requests

HERE = Path(__file__).parent
from settings import AREA, DATA
OUT = DATA / "yello_places.csv"
DONE = DATA / "raw" / "yello_done.txt"
BASE = "https://www.egyptyello.com"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
FIELDS = ["place_key", "name", "category", "sector", "subsector", "address", "governorate", "lat", "lon", "phone",
          "website", "domain", "facebook", "instagram", "whatsapp", "linkedin", "rating", "reviews", "owner_hint",
          "sponsored", "maps_url", "source_file", "emails", "status", "area"]

# category slug -> (sector, sub-sector); highest-yield first
CATS = {
    "Restaurants": ("Restaurants", "General"), "Doctors_and_Clinics": ("Clinics", "Polyclinic"),
    "Estate_agents": ("Real Estate", "Brokerage"), "Supermarkets": ("Big Retail", "Supermarket"),
    "Medical_clinic": ("Clinics", "Polyclinic"), "Property_development": ("Real Estate", "Developer"),
    "Furniture": ("Big Retail", "Furniture"), "Cafes": ("Restaurants", "Cafe"),
    "Coffee_shops": ("Restaurants", "Cafe"), "Fast_food": ("Restaurants", "Fast Food"),
    "Bakers": ("Restaurants", "Bakery & Desserts"), "Sweet_shops": ("Restaurants", "Bakery & Desserts"),
    "Cake_Pie_Shops": ("Restaurants", "Bakery & Desserts"), "Property_consultants": ("Real Estate", "Consultancy"),
    "Realtors": ("Real Estate", "Brokerage"), "Commercial_property": ("Real Estate", "Brokerage"),
    "Property_Management": ("Real Estate", "Property Management"), "Letting_agents": ("Real Estate", "Brokerage"),
    "Dermatology": ("Clinics", "Dermatology & Cosmetic"), "Doctors_general_medicine": ("Clinics", "Polyclinic"),
    "Hospitals": ("Clinics", "Hospital"), "Nutritionists": ("Clinics", "Nutrition"),
    "Sports_injury_clinics": ("Clinics", "Physiotherapy"), "Dentists": ("Clinics", "Dental"),
    "Pharmacies": ("Big Retail", "Pharmacy Chain"), "Laboratories": ("Clinics", "Diagnostics"),
    "Shopping_centres": ("Big Retail", "Mall"), "Electronic_equipment": ("Big Retail", "Electronics"),
    "Computers": ("Big Retail", "Electronics"), "Electrical_goods": ("Big Retail", "Home Appliances"),
    "Mobile_phone_shops": ("Big Retail", "Mobile Phones"), "Mobile_phones": ("Big Retail", "Mobile Phones"),
    "Clothing_and_Accessories": ("Big Retail", "Fashion"), "Clothes_shops": ("Big Retail", "Fashion"),
    "Home_and_Garden": ("Big Retail", "Home Goods"), "Hardware_Stores": ("Big Retail", "Home Improvement"),
    "Grocery_Shops": ("Big Retail", "Supermarket"), "Wholesalers": ("Big Retail", "Wholesale"),
    "Toy_shops": ("Big Retail", "Baby & Kids"), "Italian": ("Restaurants", "Italian"),
    "Chinese": ("Restaurants", "Asian"), "Japanese": ("Restaurants", "Asian"), "Indian": ("Restaurants", "Asian"),
    "Seafood": ("Restaurants", "Seafood"), "Pizza_delivery": ("Restaurants", "Pizza"),
    "Mediterranean_restaurants": ("Restaurants", "Levantine"), "World_cuisine": ("Restaurants", "General"),
    "Take_aways": ("Restaurants", "Fast Food"),
}
CITIES = AREA.get("directory_cities", AREA["governorates"])

CARD = re.compile(r'<div class="company[^"]*"[^>]*data-cmpid="(\d+)"(.*?)(?=<div class="company[ "]|<div class="datahub|</main|$)',
                  re.S)


class Blocked(Exception):
    pass


def text(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s or ""))).strip()


def get(sess, url):
    for attempt in range(4):              # slow / dropped responses: back off and retry, then give up
        try:
            r = sess.get(url, timeout=45)
            if r.status_code in (500, 502, 504, 520, 521, 522, 523, 524, 525, 526) and attempt < 3:
                time.sleep(60 * (attempt + 1))    # origin / Cloudflare-to-origin error: not a block, retry later
                continue
            break
        except (requests.Timeout, requests.ConnectionError):
            if attempt == 3:
                raise
            time.sleep(60 * (attempt + 1))
    r.encoding = "utf-8"
    # Cloudflare injects a passive script (/cdn-cgi/challenge-platform/scripts/jsd/) into normal pages;
    # that is not a challenge. Blocked = 403/429, an interstitial, or a CAPTCHA page with no listings.
    challenge = re.search(r"<title>\s*Just a moment|cf-chl-|g-recaptcha|hcaptcha|cf-turnstile", r.text, re.I)
    if r.status_code in (403, 429, 503) or (challenge and "data-cmpid=" not in r.text):
        raise Blocked(f"{r.status_code} at {url}")
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.text


def parse(page: str, cat: str, city: str):
    sector, sub = CATS[cat]
    for cid, body in CARD.findall(page):
        name = re.search(r'<h3><a href="/company/[^"]+">(.*?)</a>', body, re.S)
        if not name:
            continue
        addr = re.search(r'<div class="address">(.*?)</div>', body, re.S)
        phone = re.search(r'fa-phone".*?<b>(.*?)</b>', body, re.S)
        lat = re.search(r'data-ltd="([\d.\-]+)" data-lng="([\d.\-]+)"', body)
        a = text(addr.group(1)) if addr else ""
        la, lo = (float(lat.group(1)), float(lat.group(2))) if lat else (0.0, 0.0)
        if not (29.6 < la < 30.5 and 30.7 < lo < 32.0):
            lat = None      # unset / Egypt-centroid geocode: keep no position, governorate comes from text
        gov = "Giza" if re.search(r"\bGiza\b", a) else ("Cairo" if re.search(r"\bCairo\b", a) else city)
        yield {"place_key": f"yello:{cid}", "name": text(name.group(1)), "category": cat.replace("_", " "),
               "sector": sector, "subsector": sub, "address": a, "governorate": gov,
               "lat": lat.group(1) if lat else "", "lon": lat.group(2) if lat else "",
               "phone": re.sub(r"[^\d+]", "", text(phone.group(1))) if phone else "",
               "maps_url": "", "source_file": f"egyptyello {cat}/{city}", "area": ""}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--delay", type=float, default=6.0)
    ap.add_argument("--max-pages", type=int, default=0, help="per category+city (0 = all)")
    a = ap.parse_args()

    done = set(DONE.read_text(encoding="utf-8").split()) if DONE.exists() else set()
    seen = set()
    if OUT.exists():
        with open(OUT, encoding="utf-8", newline="") as f:
            seen = {r["place_key"] for r in csv.DictReader(f)}
    new_file = not OUT.exists()
    sess = requests.Session()
    sess.headers.update({"User-Agent": UA, "Accept-Language": "en"})
    added = pages = 0
    with open(OUT, "a", encoding="utf-8", newline="") as fo, open(DONE, "a", encoding="utf-8") as fd:
        w = csv.DictWriter(fo, fieldnames=FIELDS, extrasaction="ignore")
        if new_file:
            w.writeheader()
        try:
            for cat in CATS:
                for city in CITIES:
                    n, last = 1, 1
                    while n <= last:
                        key = f"{cat}/{city}/{n}"
                        url = f"{BASE}/category/{cat}/city:{city}" if n == 1 else f"{BASE}/category/{cat}/{n}/city:{city}"
                        if key in done and n > 1:
                            n += 1
                            continue
                        page = get(sess, url)
                        time.sleep(a.delay)
                        pages += 1
                        if page is None:
                            break
                        if n == 1:
                            nums = [int(x) for x in re.findall(rf"/category/{re.escape(cat)}/(\d+)/city:{city}", page)]
                            last = max(nums + [1])
                            if a.max_pages:
                                last = min(last, a.max_pages)
                        if key not in done:
                            for row in parse(page, cat, city):
                                if row["place_key"] not in seen:
                                    seen.add(row["place_key"])
                                    w.writerow(row)
                                    added += 1
                            fo.flush()
                            fd.write(key + "\n")
                            fd.flush()
                            done.add(key)
                        n += 1
                    print(f"{cat}/{city}: {last} pages; total new rows {added}", flush=True)
        except Blocked as e:
            print(f"BLOCKED ({e}) - stopping, nothing bypassed", flush=True)
            sys.exit(2)
    print(f"finished: {pages} pages fetched, {added} new rows, {len(seen)} total", flush=True)


if __name__ == "__main__":
    main()

"""
make_p4.py - build data/raw/run_p4.txt: wider Google Maps coverage, highest-yield queries first.

Order (by expected new places per query, measured on p1-p3):
  1. new neighbourhoods x the highest-yield keywords (fresh areas -> mostly new places)
  2. new keywords (koshary, shawarma, ...) in the 31 areas already covered
  3. Arabic queries in the biggest areas (overlap with English results, so last)
Queries already run in p1-p3 are skipped.
"""
import re
from pathlib import Path

from settings import RAW

# keyword -> Sector|Sub-Sector, taken from p1-p3
META = {}
DONE = set()
AREAS_OLD = []
for f in ("run_p1.txt", "run_p2.txt", "run_p3.txt"):
    for line in (RAW / f).read_text(encoding="utf-8-sig").splitlines():
        if "#!#" not in line:
            continue
        q, meta = (x.strip() for x in line.split("#!#"))
        DONE.add(q.lower())
        m = re.match(r"(.+?) in (.+?), (Cairo|Giza), Egypt", q)
        if m:
            META.setdefault(m.group(1), "|".join(meta.split("|")[:2]))
            if (m.group(2), m.group(3)) not in AREAS_OLD:
                AREAS_OLD.append((m.group(2), m.group(3)))

# top keywords by unique places per query in p1-p3 (pharmacy, labs/radiology, developers, brokers, dental, ...)
TOP_KW = ["pharmacy", "medical laboratory", "radiology center", "real estate developer", "real estate agency",
          "dental clinic", "bakery", "dermatology clinic", "gynecology clinic", "home goods store", "supermarket",
          "physiotherapy center", "department store", "cafe", "medical center", "mobile phone store",
          "fast food restaurant", "electronics store", "restaurant", "furniture store", "clothing store",
          "orthopedic clinic", "pediatric clinic", "wholesale store", "pizza restaurant"]

# new neighbourhoods (inside Cairo / Giza governorates), busiest first
NEW_AREAS = [
    ("First Settlement", "Cairo"), ("El Narges, New Cairo", "Cairo"), ("South 90th Street, New Cairo", "Cairo"),
    ("Katameya", "Cairo"), ("Hadayek El Kobba", "Cairo"), ("Matareya", "Cairo"), ("Zeitoun", "Cairo"),
    ("El Nozha", "Cairo"), ("Sheraton Heliopolis", "Cairo"), ("Makram Ebeid, Nasr City", "Cairo"),
    ("Abbas El Akkad, Nasr City", "Cairo"), ("Zahraa El Maadi", "Cairo"), ("Degla, Maadi", "Cairo"),
    ("Manial", "Cairo"), ("Old Cairo", "Cairo"), ("Abdeen", "Cairo"), ("Rod El Farag", "Cairo"),
    ("El Salam City", "Cairo"), ("Dar El Salam", "Cairo"), ("Basatin", "Cairo"), ("Hadayek Helwan", "Cairo"),
    ("15th of May City", "Cairo"), ("Badr City", "Cairo"), ("Ezbet El Nakhl", "Cairo"), ("El Waily", "Cairo"),
    ("Hosary, 6th of October", "Giza"), ("El Motamayez District, 6th of October", "Giza"),
    ("Hadayek October", "Giza"), ("Dream Land, 6th of October", "Giza"), ("Beverly Hills, Sheikh Zayed", "Giza"),
    ("Omraneya", "Giza"), ("Talbia", "Giza"), ("Boulaq El Dakrour", "Giza"), ("Bein El Sarayat", "Giza"),
    ("Warraq", "Giza"), ("Kit Kat", "Giza"), ("Mariouteya", "Giza"), ("Lebanon Square, Mohandessin", "Giza"),
    ("Manial Shiha", "Giza"), ("Abu Rawash", "Giza"),
]

NEW_KW = {"koshary restaurant": "Restaurants|Egyptian", "shawarma restaurant": "Restaurants|Levantine",
          "falafel restaurant": "Restaurants|Egyptian", "fried chicken restaurant": "Restaurants|Fast Food",
          "crepe restaurant": "Restaurants|Fast Food", "juice bar": "Restaurants|Cafe",
          "cosmetics store": "Big Retail|Department Store", "optical store": "Big Retail|Department Store",
          "polyclinic": "Clinics|Polyclinic", "veterinary clinic": "Clinics|Polyclinic",
          "real estate company": "Real Estate|Brokerage"}

AR_AREAS = [("مدينة نصر", "Nasr City", "Cairo"), ("مصر الجديدة", "Heliopolis", "Cairo"),
            ("المعادي", "Maadi", "Cairo"), ("التجمع الخامس", "Fifth Settlement", "Cairo"),
            ("الدقي", "Dokki", "Giza"), ("المهندسين", "Mohandessin", "Giza"), ("فيصل", "Faisal", "Giza"),
            ("الهرم", "Haram", "Giza"), ("6 أكتوبر", "6th of October City", "Giza"),
            ("الشيخ زايد", "Sheikh Zayed", "Giza"), ("وسط البلد", "Downtown Cairo", "Cairo"),
            ("حدائق الأهرام", "Hadayek El Ahram", "Giza"), ("شبرا", "Shubra", "Cairo"),
            ("عين شمس", "Ain Shams", "Cairo"), ("المقطم", "Mokattam", "Cairo"), ("حلوان", "Helwan", "Cairo")]
AR_KW = {"صيدلية": "Big Retail|Pharmacy Chain", "معمل تحاليل": "Clinics|Diagnostics",
         "مركز اشعة": "Clinics|Diagnostics", "شركة تطوير عقاري": "Real Estate|Developer",
         "شركة عقارات": "Real Estate|Brokerage", "عيادة اسنان": "Clinics|Dental", "مطعم": "Restaurants|General",
         "سوبر ماركت": "Big Retail|Supermarket", "عيادة جلدية": "Clinics|Dermatology & Cosmetic",
         "مخبز": "Restaurants|Bakery & Desserts", "كافيه": "Restaurants|Cafe", "مطعم كشري": "Restaurants|Egyptian",
         "محل موبايلات": "Big Retail|Mobile Phones", "معرض اثاث": "Big Retail|Furniture",
         "مركز علاج طبيعي": "Clinics|Physiotherapy", "عيادة نساء وتوليد": "Clinics|Gynecology & IVF",
         "محل ملابس": "Big Retail|Fashion", "مطعم مأكولات بحرية": "Restaurants|Seafood"}


def main():
    out, seen = [], set()

    def add(q, meta, area, gov):
        if q.lower() in DONE or q.lower() in seen:
            return
        seen.add(q.lower())
        out.append(f"{q} #!# {meta}|{area.split(',')[0]}|{gov}")

    # 1. new areas: interleave keywords so each batch mixes sectors; keyword order = yield order
    for kw in TOP_KW:
        for area, gov in NEW_AREAS:
            add(f"{kw} in {area}, {gov}, Egypt", META[kw], area, gov)
    # 2. new keywords in the areas already covered
    for kw, meta in NEW_KW.items():
        for area, gov in AREAS_OLD:
            add(f"{kw} in {area}, {gov}, Egypt", meta, area, gov)
    # 3. Arabic
    for kw, meta in AR_KW.items():
        for ar, en, gov in AR_AREAS:
            add(f"{kw} في {ar}، {'القاهرة' if gov == 'Cairo' else 'الجيزة'}، مصر", meta, en, gov)

    (RAW / "run_p4.txt").write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"run_p4.txt: {len(out)} queries ({len(TOP_KW) * len(NEW_AREAS)} new-area, "
          f"{len(NEW_KW) * len(AREAS_OLD)} new-keyword, {len(AR_KW) * len(AR_AREAS)} Arabic)")


if __name__ == "__main__":
    main()

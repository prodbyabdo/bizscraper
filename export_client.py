"""
export_client.py - cleaned client export from the master list.

Fixes applied (from profiling the 12-09 file):
  a. Governorate from real boundaries (geoBoundaries EGY ADM1, OSM) by coordinates; rows outside
     Cairo/Giza (Qalyubia: Shubra El Kheima, Qalyub, Obour, Khanka...; Sharqia: 10th of Ramadan;
     Menoufia...) are dropped. Badr / New Capital stay (Cairo).
  b. District: one English name. First a known district/neighbourhood named in Area or the address
     (Arabic or English spelling), else the CAPMAS qism/markaz polygon (geoBoundaries EGY ADM2).
  c. Duplicates (normalised name + phone) merged; blanks filled from the duplicates.
  d. Owner names cleaned (stray "ة" after "د.", trailing titles, non-person values); owner LinkedIn
     URLs shared by different companies removed (likely wrong matches) with their search-derived name.
  e. Junk emails (@email.com etc.) and "websites" that are really emails removed; Levantine merged.
  f. Client layout + Summary sheet (counts, before/after fill rates). Unverified emails are labelled.

Usage: python export_client.py [--out data/exports/Cairo_Giza_Business_Leads_2026-12-10.xlsx]
"""
import argparse
import csv
import json
import re
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import unquote

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from common import norm_name

csv.field_size_limit(10_000_000)
from settings import AREA, DATA, EXPORT_PREFIX, EXPORTS, GOVERNORATES, MASTER  # config/areas/*.yaml
GEO = Path(__file__).parent / "geo"   # public boundary files, shared by every area


def _next_free(path: Path) -> Path:
    """An export is never overwritten: <prefix>_<date>.xlsx, then _v2, _v3 ..."""
    n = 1
    while path.exists():
        n += 1
        path = path.with_name(re.sub(r"_v\d+$", "", path.stem) + f"_v{n}.xlsx")
    return path


def _latest_export() -> Path:
    """Newest earlier export of this area, to compare fill rates with ('' when none)."""
    files = sorted(EXPORTS.glob(f"{EXPORT_PREFIX}_*.xlsx"), key=lambda f: f.stat().st_mtime)
    return files[-1] if files else Path("")


DEFAULT_OUT = _next_free(EXPORTS / f"{EXPORT_PREFIX}_{time.strftime('%Y-%m-%d')}.xlsx")
BEFORE = _latest_export()

# Owner LinkedIn profiles on a country subdomain outside Egypt / the Gulf are wrong-company matches.
KEEP_LI_HOSTS = {"www", "eg", "ae", "sa", "kw", "qa", "bh", "om", "jo"}
LI_HOST = re.compile(r"^https?://([a-z]{2,3})\.linkedin\.com/", re.I)
NAME_STOP = {"dr", "eng", "mr", "mrs", "ms", "prof", "el", "al", "abd", "abdel"}


def li_slug(url: str) -> str:
    m = re.search(r"linkedin\.com/in/([^/?#]+)", url or "", re.I)
    return unquote(m.group(1)).lower() if m else ""


def skel(s: str) -> str:
    """consonant skeleton, doubled letters collapsed: mohammed/mohamed/mohamad -> mhmd"""
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[^a-z]|[aeiouy]", "", s.lower()))


def name_fits_profile(name: str, url: str) -> bool:
    """False only when a Latin-script name shares no token with the profile's URL slug."""
    slug = li_slug(url)
    if not slug or re.search(r"[؀-ۿ]", name + slug):
        return True                       # nothing to compare (Arabic name / no personal slug)
    sk = [skel(re.sub(r"^(el|al)(?=[a-z]{3})", "", t)) for t in re.findall(r"[a-z]+", name.lower())
          if len(t) >= 3 and t not in NAME_STOP]
    sk = [s for s in sk if len(s) >= 2]
    if not sk:
        return True
    s = skel(slug)
    return any(t in s for t in sk)


# ------------------------------------------------------------------ text helpers
def fold(s: str) -> str:
    """lowercase, strip Latin diacritics, unify Arabic letter variants, collapse spaces"""
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c) or "؀" <= c <= "ۿ")
    s = s.lower()
    s = re.sub("[أإآٱ]", "ا", s).replace("ى", "ي").replace("ة", "ه").replace("ـ", "")
    s = re.sub(r"[ً-ْ]", "", s)                       # Arabic short vowels
    s = re.sub(r"[^\w\s]", " ", s)
    return " " + re.sub(r"\s+", " ", s).strip() + " "


# canonical district -> aliases (English + Arabic spellings). Longer aliases are tried first.
DISTRICTS = {
    # Cairo
    "Nasr City": ["nasr city", "nasr cit", "madinat nasr", "medinet nasr", "مدينه نصر", "مدينة نصر"],
    "Heliopolis": ["heliopolis", "masr el gedida", "misr el gedida", "مصر الجديده", "مصر الجديدة", "روكسي", "روكسى",
                   "sheraton", "شيراتون", "almaza", "الماظه", "korba", "الكوربه"],
    "New Cairo": ["new cairo", "fifth settlement", "5th settlement", "el tagamoa", "tagamo", "التجمع", "القاهره الجديده",
                  "القاهرة الجديدة", "first settlement", "التجمع الاول", "التجمع الخامس", "katameya", "القطاميه", "مستقبل",
                  "mostakbal", "kattameya"],
    "Al Rehab": ["rehab", "الرحاب"],
    "Madinaty": ["madinaty", "مدينتي", "مدينتى"],
    "El Shorouk": ["shorouk", "el shorouk", "الشروق"],
    "Badr City": ["badr city", "madinat badr", "مدينه بدر", "مدينة بدر"],
    "New Administrative Capital": ["new administrative capital", "new capital", "العاصمه الاداريه", "العاصمة الإدارية"],
    "Maadi": ["maadi", "el maadi", "zahraa el maadi", "zahraa emaadi", "المعادي", "المعادى", "زهراء المعادي", "دجله",
              "degla"],
    "Mokattam": ["mokattam", "mokatam", "el mokattam", "المقطم"],
    "Zamalek": ["zamalek", "الزمالك"],
    "Garden City": ["garden city", "جاردن سيتي", "جاردن سيتى"],
    "Downtown Cairo": ["downtown", "wust el balad", "wasat al balad", "وسط البلد", "tahrir", "التحرير", "abdeen", "عابدين",
                       "qasr el nil", "قصر النيل", "azbakeya", "الازبكيه"],
    "Old Cairo": ["old cairo", "misr el qadima", "masr el qadima", "مصر القديمه", "مصر القديمة", "fustat", "الفسطاط"],
    "Manial": ["manial", "el manial", "المنيل"],
    "Sayeda Zeinab": ["sayeda zeinab", "sayyida zaynab", "السيده زينب", "السيدة زينب"],
    "Abbassia": ["abbassia", "abbasiya", "العباسيه", "العباسية"],
    "Ain Shams": ["ain shams", "عين شمس"],
    "Matareya": ["matareya", "matariya", "المطريه", "المطرية"],
    "El Marg": ["el marg", "المرج"],
    "El Salam City": ["el salam city", "madinat el salam", "مدينه السلام", "السلام"],
    "Nozha": ["nozha", "النزهه", "النزهة"],
    "Hadayek El Kobba": ["hadayek el kobba", "حدائق القبه", "حدائق القبة"],
    "Zeitoun": ["zeitoun", "الزيتون"],
    "Shubra": ["shubra", "shoubra", "شبرا"],
    "Rod El Farag": ["rod el farag", "روض الفرج"],
    "Helwan": ["helwan", "حلوان"],
    "15th of May City": ["15th of may", "15 may", "مدينه 15 مايو", "15 مايو"],
    "Maasara": ["maasara", "المعصره", "المعصرة"],
    "Tora": ["tora", "طره", "طرة"],
    "Dar El Salam": ["dar el salam", "دار السلام"],
    "Basatin": ["basatin", "البساتين"],
    "Hadayek El Maadi": ["hadayek el maadi", "حدائق المعادي"],
    "Abbasiya": [],
    # Giza
    "Dokki": ["dokki", "doqi", "ad doqi", "الدقي", "الدقى"],
    "Mohandessin": ["mohandessin", "mohandeseen", "mohandesin", "المهندسين", "lebanon square", "gameat el dewal",
                    "جامعه الدول", "شهاب"],
    "Agouza": ["agouza", "العجوزه", "العجوزة"],
    "Haram": ["haram", "el haram", "الهرم"],
    "Faisal": ["faisal", "فيصل"],
    "Hadayek El Ahram": ["hadayek el ahram", "hadayek al ahram", "pyramids gardens", "حدائق الاهرام", "حدائق الأهرام"],
    "6th of October City": ["6th of october", "6 october", "6th october", "sixth of october", "october city",
                            "sittah uktubar", "السادس من اكتوبر", "6 اكتوبر", "٦ اكتوبر", "اكتوبر"],
    "Sheikh Zayed City": ["sheikh zayed", "el sheikh zayed", "shaykh zayed", "الشيخ زايد", "زايد"],
    "Imbaba": ["imbaba", "امبابه", "إمبابة", "امبابة"],
    "Bulaq El Dakrour": ["bulaq el dakrour", "boulaq el dakrour", "bulaq al dakrur", "بولاق الدكرور"],
    "Omraneya": ["omraneya", "omraniya", "العمرانيه", "العمرانية"],
    "Warraq": ["warraq", "الوراق"],
    "Kit Kat": ["kit kat", "الكيت كات"],
    "Smart Village": ["smart village", "القريه الذكيه"],
    "Badrashin": ["badrashin", "badrashein", "البدرشين"],
    "Hawamdeya": ["hawamdeya", "hawamdiyah", "الحوامديه"],
    "Abu Rawash": ["abu rawash", "ابو رواش"],
    "Giza (Central)": ["giza square", "ميدان الجيزه", "مركز الجيزه", "giza district"],
}
ALIASES = sorted(((fold(a), d) for d, al in DISTRICTS.items() for a in al if a), key=lambda x: -len(x[0]))
GENERIC_AREA = {fold(x) for x in ["القاهرة", "Cairo", "الجيزة", "Giza", "Cairo Governorate", "Giza Governorate",
                                   "محافظة القاهرة", "محافظة الجيزة", "Egypt", "مصر", ""]}


def district_from_text(*texts) -> str:
    for t in texts:
        ft = fold(t)
        if ft.strip() == "" or ft in GENERIC_AREA:
            continue
        for a, d in ALIASES:
            if a in ft:
                return d
    return ""


ADM2_NAMES = {
    "Madinat Nasr": "Nasr City", "Nasr": "Nasr City", "6 October": "6th of October City",
    "Shaykh Zayed": "Sheikh Zayed City", "Badr": "Badr City", "15 Mayu": "15th of May City",
    "Abdin": "Downtown Cairo", "Qasr Al-Nile": "Downtown Cairo", "Al Azbakiyya": "Downtown Cairo",
    "Al Darb al-Ahmar": "Darb El Ahmar", "Al Khalifa": "El Khalifa", "Al Matariyya": "Matareya",
    "Al Sahil": "El Sahel", "Al Salam": "El Salam City", "Al Sharabiyya": "Sharabeya", "Al Tibbin": "Tebbin",
    "Al Wayli": "El Waily", "Al Zahir": "El Daher", "Al Zaytun": "Zeitoun", "Al-Aguza": "Agouza",
    "Al-Ahram": "Haram", "Auseem": "Ausim", "Ayat": "El Ayat", "Bab Al-Shariyya": "Bab El Sharia",
    "Badrashain": "Badrashin", "Bulaq": "Bulaq Abu El Ela", "Bulaq Al-DakrUr": "Bulaq El Dakrour",
    "DuqqI": "Dokki", "Gamaliyya": "Gamaleya", "Giza": "Giza (Central)", "Hadaiq Al-Qubba": "Hadayek El Kobba",
    "Hilwan": "Helwan", "Hwamdeia": "Hawamdeya", "Kardasa": "Kerdasa", "Marg": "El Marg",
    "Minshat Nasir": "Manshiyat Naser", "Misr Al-Qadima": "Old Cairo", "Misr al-Gadida": "Heliopolis",
    "Muski": "Mousky", "Nuzha": "Nozha", "Rud Al-Farag": "Rod El Farag", "Saf": "El Saff",
    "Sayyida Zainab": "Sayeda Zeinab", "Shroq": "El Shorouk", "Tura": "Tora", "Umraniyya": "Omraneya",
    "Waraq": "Warraq", "Zamalik": "Zamalek", "Zawiyya Al-Hamra": "Zawya El Hamra", "Zemam Out": "",
    "Cairo": "",
}


def clean_adm2(name: str) -> str:
    n = re.sub(r"[\s\-]*\d+$", "", name or "").strip()
    return ADM2_NAMES.get(n, n)


def gov_name(adm1: str) -> str:
    return "Cairo" if adm1.startswith("Cairo") else "Giza" if adm1.startswith("Giza") else adm1.replace(" Governorate", "")


# ------------------------------------------------------------------ geometry
def load_polys(path, name_key="shapeName"):
    feats = []
    for f in json.load(open(path, encoding="utf-8"))["features"]:
        g = f["geometry"]
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        for poly in polys:
            xs = [p[0] for p in poly[0]]
            ys = [p[1] for p in poly[0]]
            feats.append((f["properties"][name_key], (min(xs), min(ys), max(xs), max(ys)), poly))
    return feats


def in_ring(x, y, ring):
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
            inside = not inside
        j = i
    return inside


def locate(feats, lon, lat, whole=False):
    for f in feats:
        name, (x0, y0, x1, y1), poly = f[0], f[1], f[2]
        if x0 <= lon <= x1 and y0 <= lat <= y1 and in_ring(lon, lat, poly[0]) and \
                not any(in_ring(lon, lat, h) for h in poly[1:]):
            return f if whole else name
    return None if whole else ""


def attach_parents(adm2, adm1):
    """each CAPMAS district polygon gets the governorate its interior point falls in"""
    out = []
    for name, bb, poly in adm2:
        ring = poly[0]
        cx = sum(p[0] for p in ring) / len(ring)
        cy = sum(p[1] for p in ring) / len(ring)
        if not in_ring(cx, cy, ring):          # concave shape: use a vertex-adjacent midpoint instead
            for i in range(0, len(ring) - 2, max(1, len(ring) // 50)):
                mx, my = (ring[i][0] + ring[i + 2][0]) / 2, (ring[i][1] + ring[i + 2][1]) / 2
                if in_ring(mx, my, ring):
                    cx, cy = mx, my
                    break
        base = re.sub(r"[\s\-]*\d+$", "", name).strip()
        out.append((name, bb, poly, ADM2_GOV.get(base) or gov_name(locate(adm1, cx, cy))))
    return out


# districts whose governorate the 2017 OSM layer gets wrong (known, not Cairo/Giza)
ADM2_GOV = {"10 Ramadan": "Al Sharqia", "Shubra Al-Khayma": "Qalyubia", "Qalyub": "Qalyubia",
            "Khanka": "Qalyubia", "Al-Khanka": "Qalyubia", "Al Khanka": "Qalyubia", "Shibin al-Qanatir": "Qalyubia", "Obour": "Qalyubia", "Al-Ubur": "Qalyubia",
            "Shibin Al-Qanatir": "Qalyubia", "Qanatir Al-Khayriyya": "Qalyubia", "Khusus": "Qalyubia",
            "Al-Khusus": "Qalyubia", "Tukh": "Qalyubia", "Qaha": "Qalyubia", "Ashmun": "Monufia"}


# ------------------------------------------------------------------ field cleaners
JUNK_EMAIL = re.compile(r"@(email|example|domain|test|mail)\.com$|@(sample|yourdomain|company)\.", re.I)
FREE_TYPO = re.compile(r"(gmail|gamil|gmial|yahoo|hotmail|outlook)\.", re.I)
NOT_PERSON = re.compile(r"\b(dept|department|clinic|clinics|center|centre|hospital|unit|lab|labs|laboratory|"
                        r"pharmacy|cardiology|dental|dentistry|medical|group|company|co|services|care)\b|"
                        r"قسم|وحده|وحدة|مستشفى|مركز|عياده|عيادة|معمل|صيدليه|صيدلية", re.I)
TITLE_TAIL = re.compile(r"\s+(استشاري|استشارى|أستشاري|أستشارى|اخصائي|اخصائى|أخصائي|أخصائى|مدرس|استاذ|أستاذ|"
                        r"consultant|specialist|professor|lecturer)\b.*$", re.I)


def clean_owner(name: str) -> str:
    n = (name or "").strip()
    n = re.sub(r"^(د\.?)\s*ة\s+", r"\1 ", n)          # "د. ة نهال" -> "د. نهال"
    n = re.sub(r"^د\.(?=\S)", "د. ", n)
    n = TITLE_TAIL.sub("", n).strip(" -،,")
    if NOT_PERSON.search(n):
        return ""
    body = re.sub(r"^(dr|eng|prof|د)\.?\s*", "", n, flags=re.I)
    if len(body.split()) < 2 and not re.search(r"[؀-ۿ]{3,}\s+[؀-ۿ]{2,}", body):
        return "" if len(body) < 3 else n
    return n


def phone_type(p: str) -> str:
    d = re.sub(r"\D", "", p or "")
    if not d:
        return ""
    if re.fullmatch(r"(20)?1[5-9]\d{3}", d) or re.fullmatch(r"(20)?19\d{3}", d) or len(d) <= 5:
        return "hotline"
    if re.fullmatch(r"(20|0)?1[0125]\d{8}", d):
        return "mobile"
    return "landline"


def owner_basis(src: str) -> str:
    s = (src or "").lower()
    if not s:
        return ""
    if "linkedin" in s:
        return "LinkedIn search result"
    if "website" in s:
        return "Named on company website"
    if "clinic name" in s or "business name" in s:
        return "Inferred from clinic name"
    if "google" in s or "maps" in s:
        return "Google Maps listing"
    return src


# ------------------------------------------------------------------ main
REQUESTED = ["Company Name", "Sector", "Sub-Sector", "Company Phone", "Phone Type", "Company Email", "Email Type",
             "Company Website", "Company LinkedIn", "Company Address", "District", "Governorate", "Owner Name",
             "Owner Name Basis", "Owner Phone", "Owner Email", "Owner LinkedIn"]
TAIL = ["Owner Email Status", "Company Email Status", "Facebook", "Instagram", "WhatsApp", "Google Rating",
        "Reviews", "Maps URL", "Completeness %", "Source", "Record ID"]
WHY_EMPTY = {
    "Company Name": "Always filled.",
    "Sector": "Always filled (from the search category).",
    "Sub-Sector": "Always filled (from the listing's category).",
    "Source": "Always filled: where the record came from.",
    "Governorate": f"Always filled (official {AREA['label']} boundaries).",
    "District": "Always filled; shows only the governorate where neither the address nor the map location gives a neighbourhood.",
    "Company Address": "A few listings have no street address.",
    "Maps URL": "Records that came from open map data rather than Google Maps have no Maps link.",
    "Company Phone": "Some listings show no phone number.",
    "Phone Type": "Follows Company Phone: blank where there is no phone.",
    "Google Rating": "Businesses with no Google reviews have no rating.",
    "Reviews": "Businesses with no Google reviews have no count.",
    "Company Website": "Many businesses have no website and only use Facebook or Instagram.",
    "Company Email": "Many businesses have no website (only Facebook or Instagram), and many sites list no email. Not verified.",
    "Email Type": "Follows Company Email: blank where there is no email.",
    "Facebook": "Only where the listing or the company website links to a Facebook page.",
    "Instagram": "Only where the listing or the company website links to an Instagram account.",
    "WhatsApp": "Only where the listing or the company website shows a WhatsApp link.",
    "Owner Name": "Most small businesses don't publish their owner; filled where the website names one, a LinkedIn "
                  "search found one, or the clinic is named after its doctor.",
    "Company LinkedIn": "Most restaurants and clinics have no LinkedIn page, and the search was capped at about "
                        "2,000 free lookups.",
    "Owner LinkedIn": "The free/trial lookups were capped (about 2,000 searches; finder trials about 50-100 each), "
                      "and wrong-company matches were removed.",
    "Owner Email": "The email-finder trials were capped at about 50-100 lookups each. Not verified.",
    "Owner Phone": "No free or trial source covers Egyptian SMB owners' mobile numbers.",
}

CORE = ["Company Name", "Sector", "Sub-Sector", "Company Phone", "Company Email", "Company Website",
        "Company LinkedIn", "Company Address", "District", "Owner Name", "Owner Phone", "Owner Email", "Owner LinkedIn"]
FILL_COLS = ["Company Name", "Company Email", "Company LinkedIn", "Company Website", "Company Address",
             "Company Phone", "Sub-Sector", "Owner Name", "Owner Phone", "Owner Email", "Owner LinkedIn"]


def fill_rates(df: pd.DataFrame) -> dict:
    n = len(df) or 1
    return {c: (int((df[c].astype(str).str.strip().replace("nan", "") != "").sum()) if c in df else 0) for c in FILL_COLS} | {"_n": n}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--before", default=str(BEFORE), help="earlier export to compare fill rates with")
    a = ap.parse_args()
    out_path = Path(a.out)
    before_path = Path(a.before)
    if out_path.exists():
        sys.exit(f"refusing to overwrite {out_path.name}: exports are never overwritten (pick another --out)")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lb = re.search(r"\d{4}-(\d{2}-\d{2}(?:_v\d+)?)", before_path.stem)
    la = re.search(r"\d{4}-(\d{2}-\d{2}(?:_v\d+)?)", out_path.stem)
    lb, la = (lb.group(1) if lb else "before"), (la.group(1) if la else "now")

    with open(MASTER, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    log = Counter(start=len(rows))

    # a + b. governorate and district from coordinates / text
    adm1 = load_polys(GEO / "egy_adm1.geojson")
    adm2 = attach_parents(load_polys(GEO / "egy_adm2.geojson"), adm1)
    kept, dropped_gov = [], Counter()
    for r in rows:
        try:
            lat, lon = float(r["Latitude"]), float(r["Longitude"])
        except (ValueError, KeyError):
            lat = lon = None
        f2 = locate(adm2, lon, lat, whole=True) if lat is not None else None
        # governorate: parent of the CAPMAS district (2020) first, else the OSM governorate layer
        gov = (f2[3] if f2 and f2[3] else "") or (gov_name(locate(adm1, lon, lat)) if lat is not None else "")
        if not gov:
            gov = r["Governorate"]              # no coordinates: keep the text-based label
        if gov not in GOVERNORATES:
            dropped_gov[gov] += 1
            continue
        r["Governorate"] = gov
        d = district_from_text(r.get("Area", ""), r.get("Company Address", ""))
        if not d and f2:
            d = clean_adm2(f2[0])
        r["District"] = d or gov
        kept.append(r)
    rows = kept
    log["dropped_outside_cairo_giza"] = sum(dropped_gov.values())

    # d. owner LinkedIn URLs shared by different companies -> wrong matches
    li_companies = defaultdict(set)
    for r in rows:
        if r["Owner LinkedIn"]:
            li_companies[r["Owner LinkedIn"].lower().rstrip("/")].add(norm_name(r["Company Name"]))
    shared = {u for u, cs in li_companies.items() if len(cs) > 1}
    def drop_owner_name(r):
        """clear the owner name, and an owner email that was found from that name"""
        r["Owner Name"], r["Owner Source"] = "", ""
        if r["Owner Email"] and re.search(r"finder|matching owner name", r.get("Owner Email Source", ""), re.I):
            r["Owner Email"] = r["Owner Email Source"] = r["Owner Email Verification"] = ""
            log["owner_email_removed_with_name"] += 1

    for r in rows:
        if r["Owner LinkedIn"].lower().rstrip("/") in shared:
            log["owner_linkedin_removed_shared"] += 1
            r["Owner LinkedIn"] = ""
            if "linkedin" in r["Owner Source"].lower():
                r["Owner Name"], r["Owner Source"] = "", ""
        # owner name that doesn't fit the profile next to it (checked before the foreign-host rule
        # clears the profile, so e.g. a website name next to someone else's de. profile goes too)
        src = r["Owner Source"].lower()
        same_match = "linkedin search" in src and "serper" in r.get("Owner LinkedIn Source", "").lower()
        if r["Owner Name"] and r["Owner LinkedIn"] and not same_match \
                and not name_fits_profile(r["Owner Name"], r["Owner LinkedIn"]):
            if "business name" in src or "linkedin search" in src:
                # name is grounded in the clinic's own name / its own search match: the profile is the wrong one
                r["Owner LinkedIn"] = ""
                log["owner_linkedin_removed_name_mismatch"] += 1
            else:
                drop_owner_name(r)
                log["owner_names_removed_profile_mismatch"] += 1
        # owner profile hosted on a country subdomain outside Egypt / the Gulf -> wrong-company match
        h = LI_HOST.match(r["Owner LinkedIn"])
        if h and h.group(1).lower() not in KEEP_LI_HOSTS:
            log["owner_linkedin_removed_foreign_country"] += 1
            r["Owner LinkedIn"] = ""
            if "linkedin" in r["Owner Source"].lower():
                drop_owner_name(r)
                log["owner_names_removed_foreign_country"] += 1
        before = r["Owner Name"]
        r["Owner Name"] = clean_owner(r["Owner Name"])
        if before and not r["Owner Name"]:
            r["Owner Source"] = ""
            log["owner_names_removed"] += 1
        elif before != r["Owner Name"]:
            log["owner_names_cleaned"] += 1

    # e. junk emails / websites, sub-sector merge
    for r in rows:
        for c in ("Company Email", "Owner Email"):
            if r[c] and JUNK_EMAIL.search(r[c]):
                r[c] = ""
                log[f"junk_{c.lower().replace(' ', '_')}"] += 1
        w = r["Company Website"]
        if w and ("@" in w or FREE_TYPO.search(re.sub(r"^https?://(www\.)?", "", w).split("/")[0])):
            r["Company Website"] = ""
            log["website_was_email"] += 1
        if r["Sub-Sector"].strip().lower() == "levantine":
            r["Sub-Sector"] = "Levantine / Middle Eastern"
        if not r["Company Email"]:
            r["Email Type"] = ""

    # c. duplicates: normalised name + phone
    def score(r):
        return sum(1 for c in CORE if r.get(c))
    groups = defaultdict(list)
    solo = []
    for r in rows:
        ph = re.sub(r"\D", "", r["Company Phone"])
        if ph and norm_name(r["Company Name"]):
            groups[(norm_name(r["Company Name"]), ph)].append(r)
        else:
            solo.append(r)
    merged = []
    for g in groups.values():
        g.sort(key=score, reverse=True)
        base = dict(g[0])
        for other in g[1:]:
            for k, v in other.items():
                if v and not base.get(k):
                    base[k] = v
        log["duplicates_merged"] += len(g) - 1
        merged.append(base)
    rows = merged + solo

    # c2. harder dedupe: same normalised name + same district, sharing a phone OR a website.
    # Chain branches in different districts stay separate. Where District is only the governorate
    # (no neighbourhood found), a shared website is not enough - chains share one site - so phone only.
    def site_key(w):
        h = re.sub(r"^https?://", "", (w or "").lower()).split("/")[0].removeprefix("www.")
        return "" if not h or re.search(r"facebook|instagram|linktr|wa\.me|whatsapp|google|tiktok", h) else h
    by_nd = defaultdict(list)
    rest = []
    for r in rows:
        nn = norm_name(r["Company Name"])
        (by_nd[(nn, r["District"])] if nn else rest).append(r)
    rows = rest
    for (nn, dist), g in by_nd.items():
        if len(g) == 1:
            rows.append(g[0])
            continue
        generic = dist in (*GOVERNORATES, "")
        parent = list(range(len(g)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        seen = {}
        for i, r in enumerate(g):
            digits = [re.sub(r"\D", "", p) for p in re.split(r"[;,/|]", r["Company Phone"])]
            keys = [("p", d[-8:]) for d in digits if len(d) >= 5]   # last 8 digits: +20 2 / 02 prefixes agree
            sk = site_key(r["Company Website"])
            if sk and not generic:
                keys.append(("w", sk))
            for k in keys:
                if k in seen:
                    parent[find(i)] = find(seen[k])
                else:
                    seen[k] = i
        clusters = defaultdict(list)
        for i, r in enumerate(g):
            clusters[find(i)].append(r)
        for cl in clusters.values():
            cl.sort(key=score, reverse=True)
            base = dict(cl[0])
            for other in cl[1:]:
                for k, v in other.items():
                    if v and not base.get(k):
                        base[k] = v
            log["duplicates_merged_same_district"] += len(cl) - 1
            rows.append(base)

    # f. client layout
    out = []
    for r in rows:
        o = {
            "Company Name": r["Company Name"], "Sector": r["Sector"], "Sub-Sector": r["Sub-Sector"],
            "Company Phone": r["Company Phone"], "Phone Type": phone_type(r["Company Phone"]),
            "Company Email": r["Company Email"], "Email Type": r["Email Type"],
            "Company Website": r["Company Website"], "Company LinkedIn": r["Company LinkedIn"],
            "Company Address": r["Company Address"], "District": r["District"], "Governorate": r["Governorate"],
            "Owner Name": r["Owner Name"],
            "Owner Phone": r["Owner Phone"], "Owner Email": r["Owner Email"], "Owner LinkedIn": r["Owner LinkedIn"],
            "Facebook": r["Facebook"], "Instagram": r["Instagram"], "WhatsApp": r["WhatsApp"],
            "Google Rating": r["Google Rating"], "Reviews": r["Google Reviews"], "Maps URL": r["Google Maps URL"],
            "Source": r["Source"],
        }
        o["_complete"] = sum(1 for c in CORE if o.get(c))
        out.append(o)
    df = pd.DataFrame(out)
    df.sort_values(["Sector", "Sub-Sector", "_complete", "Company Name"],
                   ascending=[True, True, False, True], inplace=True)
    df = df.drop(columns="_complete").fillna("")
    # column order: the client's focus columns first, then the rest most -> least filled; Owner Phone last
    filled = {c: int((df[c].astype(str).str.strip() != "").sum()) for c in df.columns}
    FIRST = ["Company Name", "Sector", "Company Email", "Company Phone", "Company Address", "Facebook"]
    order = FIRST + sorted((c for c in df.columns if c not in FIRST and c != "Owner Phone"),
                           key=lambda c: -filled[c]) + ["Owner Phone"]
    df = df[order]
    pct = {c: round(filled[c] * 100 / max(len(df), 1), 1) for c in order}

    # summary
    before_df = pd.read_excel(before_path, sheet_name="Leads", dtype=str).fillna("") if before_path.is_file() else pd.DataFrame()
    fb, fa = fill_rates(before_df), fill_rates(df)
    fill = pd.DataFrame([{"Column": c,
                          f"{lb} filled": fb[c], f"{lb} %": round(fb[c] * 100 / fb["_n"], 1),
                          f"{la} filled": fa[c], f"{la} %": round(fa[c] * 100 / fa["_n"], 1)} for c in FILL_COLS])
    fill = pd.concat([pd.DataFrame([{"Column": "Rows", f"{lb} filled": fb["_n"], f"{la} filled": fa["_n"]}]), fill],
                     ignore_index=True)
    by_sector = df.groupby("Sector").size().reset_index(name="Companies")
    by_sub = df.groupby(["Sector", "Sub-Sector"]).size().reset_index(name="Companies")
    by_dist = df.groupby(["Governorate", "District"]).size().reset_index(name="Companies").sort_values("Companies", ascending=False)
    cleanup = pd.DataFrame([{"Step": k.replace("_", " "), "Rows": v} for k, v in log.items() if k != "start"]
                           + [{"Step": f"dropped: {g}", "Rows": n} for g, n in dropped_gov.most_common()])

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(out_path, engine="openpyxl") as xw:
        df.to_excel(xw, sheet_name="Leads", index=False)
        sm = "Notes"
        notes = pd.DataFrame([{"Column": c, "Filled %": pct[c], "Why it is empty where it is": WHY_EMPTY.get(c, "")}
                              for c in order])
        pd.DataFrame([{"Column": f"{len(df):,} companies in {AREA['label']} (official governorate boundaries)"}]) \
            .to_excel(xw, sheet_name=sm, index=False, header=False)
        notes.to_excel(xw, sheet_name=sm, index=False, startrow=2)
        xw.sheets[sm].column_dimensions["C"].width = 110
        by_sub.to_excel(xw, sheet_name="By sub-sector", index=False)
        by_dist.to_excel(xw, sheet_name="By district", index=False)

        ws = xw.sheets["Leads"]
        ws.freeze_panes = "B2"
        ws.auto_filter.ref = ws.dimensions
        from openpyxl.styles import Font
        from openpyxl.utils import get_column_letter
        bold = Font(bold=True)
        for c in ws[1]:
            c.font = bold
        widths = {"Company Name": 38, "Company Address": 45, "Company Website": 32, "Company LinkedIn": 32,
                  "Owner LinkedIn": 32, "Company Email": 28, "Owner Email": 28, "Sub-Sector": 24, "District": 20,
                  "Maps URL": 30, "Facebook": 30, "Instagram": 30, "Owner Name": 26, "Source": 22}
        cols = list(df.columns)
        for i, c in enumerate(cols, 1):
            ws.column_dimensions[get_column_letter(i)].width = widths.get(c, 14)
        # clickable links: websites + LinkedIn only, under Excel's 65,530-per-sheet limit
        link_font = Font(color="0563C1", underline="single")
        links = 0
        for c in ("Company LinkedIn", "Owner LinkedIn", "Company Website"):
            ci = cols.index(c) + 1
            for row in ws.iter_rows(min_row=2, min_col=ci, max_col=ci):
                cell = row[0]
                v = str(cell.value or "")
                if v.startswith("http") and links < 65000:
                    cell.hyperlink = v
                    cell.font = link_font
                    links += 1
        for name in (sm, "By sub-sector", "By district"):
            xw.sheets[name].column_dimensions["A"].width = 34
            xw.sheets[name].column_dimensions["B"].width = 22

    print(f"wrote {out_path}  rows {len(df):,}  links {links:,}")
    for k, v in log.items():
        print(f"  {k}: {v}")
    print("  dropped by governorate:", dict(dropped_gov.most_common()))
    print(fill.to_string(index=False))
    print("column order (fill %):", ", ".join(f"{c} {pct[c]}" for c in order))


if __name__ == "__main__":
    main()

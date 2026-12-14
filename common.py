"""
common.py - shared normalisation for every bizscraper source.

- normalize_phone(): Egyptian numbers -> +20 E.164
- clean_url() / domain_of() / classify_link(): websites vs social links
- classify_category(): raw category text (Google Maps, Overture, OSM) -> (sector, subsector)
- owner_from_name(): pull "Dr. Firstname Lastname" style owner hints out of business names
- governorate_of(): rough Cairo vs Giza split from coordinates
"""
import re
from urllib.parse import urlparse, urlunparse, parse_qsl, urlencode

ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")

# ---------------------------------------------------------------- phones

def normalize_phone(raw: str) -> str:
    """Return +20XXXXXXXXX or '' if it doesn't look like an Egyptian number."""
    if not raw:
        return ""
    d = re.sub(r"\D", "", raw.translate(ARABIC_DIGITS))
    if d.startswith("0020"):
        d = d[4:]
    elif d.startswith("20") and len(d) >= 11:
        d = d[2:]
    if d.startswith("0"):
        d = d[1:]
    # mobiles: 10/11/12/15 + 8 digits ; Cairo/Giza landline: 2 + 8 digits ; hotlines: 5 digits (19xxx)
    if re.fullmatch(r"1[0125]\d{8}", d) or re.fullmatch(r"2\d{8}", d) or re.fullmatch(r"[3-9]\d{7,8}", d):
        return "+20" + d
    if re.fullmatch(r"1\d{4}", d):  # short hotline e.g. 19019
        return d
    return ""


def is_mobile(phone: str) -> bool:
    return bool(re.fullmatch(r"\+201[0125]\d{8}", phone or ""))

# ---------------------------------------------------------------- urls

_TRACKING = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
             "fbclid", "gclid", "mibextid", "igsh", "igshid", "si"}

SOCIAL_HOSTS = {
    "facebook": ("facebook.com", "fb.me", "fb.com", "m.facebook.com"),
    "instagram": ("instagram.com",),
    "linkedin": ("linkedin.com",),
    "whatsapp": ("wa.me", "whatsapp.com", "api.whatsapp.com"),
    "tiktok": ("tiktok.com",),
    "twitter": ("twitter.com", "x.com"),
    "youtube": ("youtube.com", "youtu.be"),
}
# hosts that are never the company's own website
NOT_A_WEBSITE = ("google.com", "goo.gl", "linktr.ee", "bit.ly", "t.me", "telegram.me", "snapchat.com",
                 "wixsite.com", "business.site", "blogspot.com", "menu.app", "taplink.cc","talabat.com", "elmenus.com",
                 "vezeeta.com", "wuzzuf.net", "booking.com", "tripadvisor.com", "aqarmap.com",
                 "propertyfinder.eg", "nawy.com", "olx.com.eg", "jumia.com.eg", "amazon.eg")


def clean_url(u: str) -> str:
    u = (u or "").strip()
    if not u or u in ("·",):
        return ""
    if not re.match(r"^https?://", u, re.I):
        u = "http://" + u
    p = urlparse(u)
    q = [(k, v) for k, v in parse_qsl(p.query) if k.lower() not in _TRACKING]
    host = p.netloc.lower()
    if host.startswith("wwww."):
        host = host[1:]
    return urlunparse((p.scheme.lower(), host, p.path, "", urlencode(q), ""))


def domain_of(u: str) -> str:
    if not u:
        return ""
    host = urlparse(u if "://" in u else "http://" + u).netloc.lower().split(":")[0]
    return host[4:] if host.startswith("www.") else host


def classify_link(u: str) -> tuple[str, str]:
    """-> (kind, cleaned_url). kind in website|facebook|instagram|linkedin|whatsapp|...|ad|other"""
    u = clean_url(u)
    if not u:
        return "", ""
    host = domain_of(u)
    if "google.com" in host and "/aclk" in u:
        return "ad", ""  # sponsored redirect - never follow (it registers as an ad click)
    for kind, hosts in SOCIAL_HOSTS.items():
        if any(host == h or host.endswith("." + h) for h in hosts):
            return kind, u
    if any(host == h or host.endswith("." + h) for h in NOT_A_WEBSITE):
        return "other", u
    return "website", u

# ---------------------------------------------------------------- categories

# (keyword regex on lower-cased category text, sector, subsector) - first match wins
CATEGORY_RULES = [
    # Clinics
    (r"dental|dentist|orthodont|endodont|periodont", "Clinics", "Dental"),
    (r"dermatolog|skin care clinic|cosmetic|laser hair|aesthetic|beauty clinic", "Clinics", "Dermatology & Cosmetic"),
    (r"plastic surg", "Clinics", "Plastic Surgery"),
    (r"hair transplant|hair replacement", "Clinics", "Hair Transplant"),
    (r"eye care|ophthalm|optometr|lasik", "Clinics", "Ophthalmology"),
    (r"pediatric|paediatric|child health", "Clinics", "Pediatrics"),
    (r"gynecolog|gynaecolog|obstetric|fertility|ivf|maternity", "Clinics", "Gynecology & IVF"),
    (r"orthop", "Clinics", "Orthopedics"),
    (r"physiother|physical therap|rehabilitation", "Clinics", "Physiotherapy"),
    (r"cardiolog|heart", "Clinics", "Cardiology"),
    (r"\bent\b|otolaryng|ear nose", "Clinics", "ENT"),
    (r"nutrition|dietit|weight loss", "Clinics", "Nutrition"),
    (r"psychiatr|psycholog|mental health", "Clinics", "Mental Health"),
    (r"laborator|blood test|diagnostic|radiolog|imaging|x-ray|scan center", "Clinics", "Diagnostics"),
    (r"veterinar|animal hospital|pet clinic", "Clinics", "Veterinary"),
    (r"hospital", "Clinics", "Hospital"),
    (r"medical (center|centre|clinic)|polyclinic|health_and_medical|\bclinic\b|doctor|physician|surgeon|urolog|neurolog|gastro|oncolog", "Clinics", "General / Polyclinic"),
    # Real estate
    (r"real estate developer|property developer|housing develop|real_estate_developer|construction company", "Real Estate", "Developer"),
    (r"property management|property_management|apartment rental|serviced apartment", "Real Estate", "Property Management"),
    (r"real estate consult|real_estate_service|real estate service|property consult|valuation", "Real Estate", "Consultancy"),
    (r"real estate|real_estate|realtor|estate agen|property agen|broker", "Real Estate", "Brokerage"),
    # Big retail
    (r"hypermarket|superstore|warehouse club", "Big Retail", "Hypermarket"),
    (r"supermarket", "Big Retail", "Supermarket"),
    (r"shopping (mall|center|centre)|shopping_center|\bmall\b|outlet mall", "Big Retail", "Mall"),
    (r"department store|department_store", "Big Retail", "Department Store"),
    (r"electronics|computer store|camera store", "Big Retail", "Electronics"),
    (r"appliance", "Big Retail", "Home Appliances"),
    (r"cell phone|mobile phone|mobile_phone", "Big Retail", "Mobile Phones"),
    (r"furniture|mattress", "Big Retail", "Furniture"),
    (r"home goods|homeware|kitchen supply|home_goods|houseware", "Big Retail", "Home Goods"),
    (r"home improvement|hardware store|building material|home_improvement|tile store|paint store", "Big Retail", "Home Improvement"),
    (r"wholesal|cash and carry|cash & carry", "Big Retail", "Wholesale"),
    (r"pharmac|drugstore|chemist", "Big Retail", "Pharmacy"),
    (r"sporting goods|sports store|sporting_goods", "Big Retail", "Sporting Goods"),
    (r"baby store|baby_|toy store|kids store|children's clothing", "Big Retail", "Baby & Kids"),
    (r"clothing|fashion|apparel|shoe store|boutique|women's|men's", "Big Retail", "Fashion"),
    (r"grocery|convenience store|food_and_beverage_store", "Big Retail", "Grocery (small)"),
    # Restaurants
    (r"bakery|pastry|patisserie|dessert|ice cream|sweets|confectioner|donut|cake shop", "Restaurants", "Bakery & Desserts"),
    (r"cafe|café|coffee|tea house|juice", "Restaurants", "Cafe"),
    (r"fast food|fast_food|burger|hamburger|fried chicken|shawarma|sandwich|hot dog", "Restaurants", "Fast Food"),
    (r"pizza", "Restaurants", "Pizza"),
    (r"seafood|fish", "Restaurants", "Seafood"),
    (r"grill|kebab|barbecue|bbq|steak", "Restaurants", "Grill & Kebab"),
    (r"egyptian|koshari|koshary|foul|ful ", "Restaurants", "Egyptian"),
    (r"lebanese|syrian|levant|middle eastern|turkish|mediterranean", "Restaurants", "Levantine / Middle Eastern"),
    (r"italian|pasta", "Restaurants", "Italian"),
    (r"sushi|japanese|chinese|asian|thai|indian|korean", "Restaurants", "Asian"),
    (r"fine dining|steakhouse|french", "Restaurants", "Fine Dining"),
    (r"restaurant|food court|diner|bistro|eatery|brasserie|buffet|takeaway", "Restaurants", "General"),
]
_COMPILED = [(re.compile(p), s, ss) for p, s, ss in CATEGORY_RULES]


def classify_category(*texts: str) -> tuple[str, str]:
    """Return (sector, subsector) or ('', '') when none of the 4 sectors match."""
    for t in texts:
        t = (t or "").lower().replace("_", " ") + " " + (t or "").lower()
        if not t.strip():
            continue
        for rx, s, ss in _COMPILED:
            if rx.search(t):
                return s, ss
    return "", ""

# ---------------------------------------------------------------- owner hints

_DR_EN = re.compile(r"\b(?:dr|doctor|prof)\.?\s+((?:[A-Z][a-zA-Z'\-]+\.?\s*){1,3})", re.I)
_DR_AR = re.compile(r"(?:د\.|دكتور|الدكتور|دكتورة)\s*((?:[؀-ۿ]+\s*){1,3})")
_STOP = {"dental", "clinic", "clinics", "center", "centre", "care", "nasr", "city", "new", "cairo",
         "branch", "and", "for", "the", "in", "of", "dentist", "medical", "smile", "مدينة", "نصر", "فرع",
         "لطب", "عيادة", "مركز", "الأسنان", "للأسنان",
         "physiotherapy", "physio", "ent", "eye", "eyes", "skin", "derma", "dermatology", "ortho",
         "orthopedic", "orthopaedic", "pediatric", "pediatrics", "cardio", "cardiology", "urology",
         "gynecology", "ivf", "fertility", "laser", "cosmetic", "plastic", "surgery", "hair", "lab",
         "labs", "scan", "radiology", "diet", "nutrition", "spine", "pain", "rehab", "hospital",
         "polyclinic", "group", "office", "specialized", "specialty", "/", "&",
         "heart", "disease", "diseases", "consultant", "professor", "specialist", "kidney", "liver",
         "chest", "diabetes", "obesity", "allergy", "children", "women", "teeth", "implant", "implants",
         "vascular", "neuro", "brain", "bone", "bones", "joint", "joints", "sports", "tumor", "cancer"}
# Arabic words that end a doctor's name: "for ..." (ل...), titles, place words
_AR_END = re.compile(r"^(ل[أاإلعطجزتمخسقن]|أستاذ|استاذ|استشار|أخصائ|اخصائ|مركز|عياد|مستشفى|جراح|طبيب|-|/)")


def owner_from_name(name: str) -> str:
    """'ICON DENTAL / DR. AHMED HEGAZY' -> 'Dr. Ahmed Hegazy'. Empty if no doctor-style name."""
    if not name:
        return ""
    for rx, prefix in ((_DR_EN, "Dr. "), (_DR_AR, "د. ")):
        m = rx.search(name)
        if m:
            words = []
            for w in re.split(r"\s+", m.group(1).strip()):
                w = w.strip(".,-|()")
                if not w or w.lower() in _STOP or (prefix == "د. " and words and _AR_END.match(w)):
                    break
                words.append(w if prefix == "د. " else w.capitalize())
            if words:
                return prefix + " ".join(words[:4 if prefix == "د. " else 3])
    return ""

# ---------------------------------------------------------------- geography

# working bbox (lon_min, lat_min, lon_max, lat_max) and governorate rule come from config/areas/<area>.yaml
from settings import AREA, BBOX  # noqa: E402


def in_bbox(lat, lon) -> bool:
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return False
    return BBOX[1] <= lat <= BBOX[3] and BBOX[0] <= lon <= BBOX[2]


def governorate_of(lat, lon, address: str = "") -> str:
    """Rough split by a north-south line (Cairo/Giza: the Nile). Address text wins when it says so.
    Areas without governorate_split get their first governorate."""
    sp = AREA.get("governorate_split")
    a = (address or "").lower()
    if sp:
        if any(w in a for w in sp["west_words"]):
            return sp["west"]
        if any(w in a for w in sp["east_words"]):
            return sp["east"]
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return ""
    if not in_bbox(lat, lon):
        return "Outside"
    if not sp:
        return AREA["governorates"][0]
    return sp["west"] if lon < sp["lon"] else sp["east"]


def norm_name(name: str) -> str:
    n = (name or "").lower().translate(ARABIC_DIGITS)
    n = re.sub(r"[^\w؀-ۿ]+", " ", n)
    return re.sub(r"\s+", " ", n).strip()

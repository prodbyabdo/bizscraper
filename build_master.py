"""
build_master.py - merge every source into the deliverable.

Inputs (whatever exists):
  data/gmaps_places.csv     Google Maps (Easy Scraper + gosom), via import_gmaps / import_gosom
  data/overture_places.csv  Overture Maps, via seed_overture.py
  data/enrichment.csv       website crawl / search / email-finder results (optional, by place_key)

Cross-source de-duplication (list-building: reconcile 2+ sources):
  same phone  ->  same name + domain  ->  same name within ~150 m
Google Maps values win; blanks are filled from Overture (COALESCE).

Output:
  <area master>.xlsx   (sheet "Leads" + "Fill rates" + "Scorecard")
  <area master>.csv   (file name from config/areas/<area>.yaml)
"""
import csv
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from common import domain_of, is_mobile, norm_name

csv.field_size_limit(10_000_000)
from settings import DATA, GOVERNORATES, MASTER as OUT_CSV
OUT_XLSX = OUT_CSV.with_suffix(".xlsx")

GENERIC_LOCAL = re.compile(r"^(info|contact|hello|support|sales|admin|office|reservations?|booking|"
                           r"marketing|hr|careers|jobs|customer|service|cs|inquir|enquir|mail|team|noreply)", re.I)
FREE_MAIL = ("gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "live.com", "icloud.com")


def read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def dist_m(a, b) -> float:
    try:
        la1, lo1, la2, lo2 = map(float, (a["lat"], a["lon"], b["lat"], b["lon"]))
    except (TypeError, ValueError):
        return 1e9
    x = math.radians(lo2 - lo1) * math.cos(math.radians((la1 + la2) / 2))
    y = math.radians(la2 - la1)
    return 6_371_000 * math.hypot(x, y)


def merge_sources(primary: list[dict], secondary: list[dict], label: str = "Overture",
                  rows: list[dict] | None = None) -> list[dict]:
    """merge `secondary` into `rows` (or into the Google Maps `primary` rows); blanks filled, new places added"""
    if rows is None:
        rows = [dict(r, source="Google Maps") for r in primary]
    by_phone = {r["phone"]: r for r in rows if r.get("phone")}
    by_name_dom = {(norm_name(r["name"]), r["domain"]): r for r in rows if r.get("domain")}
    by_name = defaultdict(list)
    for r in rows:
        by_name[norm_name(r["name"])].append(r)

    def same_place(a, b) -> bool:
        # a shared phone alone is not enough: chain hotlines (19xxx) and mall switchboards
        # are shared by many different places
        ta, tb = set(norm_name(a["name"]).split()), set(norm_name(b["name"]).split())
        return dist_m(a, b) < 300 or len(ta & tb) >= max(1, min(len(ta), len(tb)) // 2)

    added = matched = 0
    for s in secondary:
        hit = by_phone.get(s.get("phone")) if s.get("phone") else None
        if hit and not same_place(hit, s):
            hit = None
        hit = hit or (by_name_dom.get((norm_name(s["name"]), s["domain"])) if s.get("domain") else None)
        if hit and dist_m(hit, s) > 2000 and hit.get("lat") and s.get("lat"):
            hit = None  # same brand, different branch: keep both
        if not hit:
            hit = next((r for r in by_name.get(norm_name(s["name"]), []) if dist_m(r, s) < 150), None)
        if hit:
            for k, v in s.items():
                if v and not hit.get(k):
                    hit[k] = v
            if label not in hit["source"]:
                hit["source"] += f" + {label}"
            matched += 1
        else:
            s = dict(s, source=label)
            rows.append(s)
            if s.get("phone"):
                by_phone[s["phone"]] = s
            by_name[norm_name(s["name"])].append(s)
            added += 1
    print(f"{label.lower()}: matched {matched} existing, added {added} new")
    return rows


TYPO_DOMAINS = {"gamil.com": "gmail.com", "gmial.com": "gmail.com", "gmai.com": "gmail.com",
                "gmail.co": "gmail.com", "yaho.com": "yahoo.com", "yahoo.co": "yahoo.com",
                "hotmial.com": "hotmail.com", "hotmai.com": "hotmail.com", "outlok.com": "outlook.com"}
EMAIL_OK = re.compile(r"^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$")


def fix_email(e: str) -> str:
    e = e.strip().lower().strip(".")
    if "@" not in e:
        return ""
    local, dom = e.rsplit("@", 1)
    e = f"{local}@{TYPO_DOMAINS.get(dom, dom)}"
    return e if EMAIL_OK.match(e) else ""


def email_type(e: str, domain: str) -> str:
    if not e:
        return ""
    d = e.split("@")[1]
    if d in FREE_MAIL:
        return "personal (free mail)"
    if domain and (d == domain or d.endswith("." + domain) or domain.endswith("." + d)):
        return "role inbox" if GENERIC_LOCAL.match(e) else "company domain"
    return "other domain"


def pick_emails(r: dict) -> tuple[str, str]:
    """-> (company_email, owner_email). Owner email only when its local part matches the owner name."""
    emails = []
    for e in (r.get("emails") or "").split(";"):
        e = fix_email(e)
        if e and e not in emails:
            emails.append(e)
    dom = r.get("domain", "")
    owner_tokens = [t for t in norm_name(re.sub(r"^(dr|د)\.?\s*", "", r.get("owner_name", ""), flags=re.I)).split() if len(t) > 2]
    owner_email = ""
    if owner_tokens:
        for e in emails:
            local = e.split("@")[0].lower()
            if any(t in local for t in owner_tokens):
                owner_email = e
                break
    rest = [e for e in emails if e != owner_email]
    # company email: prefer own domain, then generic role inbox, then anything
    rest.sort(key=lambda e: (not (dom and e.endswith("@" + dom)), not GENERIC_LOCAL.match(e), e.endswith(FREE_MAIL)))
    return (rest[0] if rest else ""), owner_email


NOT_PERSON = re.compile(
    r"\b(mobile|phone|cell|uniform|life|filetto|pet|vet|care|smile|clean|fix|beauty|burger|pizza|"
    r"shawarma|cafe|coffee|food|juice|oud|sport|fit|gym|shop|store|market|home|house|tech|kids|"
    r"baby|fashion|wear|shoes|clinic|center|centre|lab|pharma|med|medical|dental|skin|hair|laser|"
    r"spa|nails|cake|sweet|chicken|grill|fish|bakery|kitchen|chef|restaurant|lounge|bar|meat|"
    r"real|estate|property|homes|group|holding|company|co|egypt|cairo|giza|plus|pro|max|one|"
    r"king|queen|star|best|top|new|first|golden|royal|express|delivery|online|store|mart)\b", re.I)


def owner_from_hint(r: dict) -> tuple[str, str]:
    """'Dr. X' taken from the business name: clinics only, must look like a person's name."""
    hint = (r.get("owner_hint") or "").strip()
    if not hint or r.get("sector") != "Clinics":
        return "", ""
    bare = re.sub(r"^(dr|د)\.?\s*", "", hint, flags=re.I).strip()
    if not bare or NOT_PERSON.search(bare) or re.search(r"\d", bare):
        return "", ""
    if len(bare.split()) == 1 and len(bare) < 3:
        return "", ""
    return hint, "business name (doctor in clinic name) - low"


# "Real Estate" places that are not companies: residential compounds, buildings, gov offices
NOT_A_COMPANY = re.compile(
    r"\b(compound|residence|residences|residential|heights|towers?|tower|village|gardens|park|parks|"
    r"building|apartments?|villas?|block|registration|notary|mission)\b|"
    r"كمبوند|كومباوند|كومبوند|الشهر العقاري|شهر عقاري|مأمورية|مامورية|عمارة|عمارات|برج|أبراج|ابراج|"
    r"مساكن|إسكان|اسكان|قرية|حي ", re.I)


def tier(r: dict) -> str:
    if r.get("sector") and r.get("domain") and r.get("phone"):
        return "A"
    if r.get("sector") and (r.get("phone") or r.get("facebook") or r.get("instagram")):
        return "B"
    return "C"


def confidence(r: dict) -> str:
    both = "+" in r.get("source", "")
    score = sum(bool(r.get(k)) for k in ("phone", "website", "company_email", "address")) + (2 if both else 0)
    return "high" if score >= 4 else "medium" if score >= 2 else "low"


def main():
    gmaps = read(DATA / "gmaps_places.csv")
    ovt = read(DATA / "overture_places.csv")
    enrich = {r["place_key"]: r for r in read(DATA / "enrichment.csv")}
    for r in read(DATA / "enrichment_fc.csv"):  # Firecrawl re-fetch of sites the plain crawler couldn't load
        if r.get("site_status") == "fc_ok":
            enrich[r["place_key"]] = r
    for r in read(DATA / "enrichment_c4a.csv"):  # Crawl4AI (local browser) re-fetch, c4a_fallback.py
        if r.get("site_status") == "c4a_ok":
            enrich[r["place_key"]] = r
    search = {r["place_key"]: r for r in read(DATA / "lookups.csv")}
    search_owner = {r["place_key"]: r for r in read(DATA / "lookups_owner.csv")}
    owner_mail = {r["place_key"]: r for r in read(DATA / "owner_emails.csv")}
    places_fill = {r["place_key"]: r for r in read(DATA / "places_fill.csv")}
    for r in read(DATA / "phone_lookup.csv"):   # phone_lookup.py: Google Maps search by name for rows with no phone
        if not places_fill.get(r["place_key"], {}).get("phone"):
            places_fill[r["place_key"]] = r
    rows = merge_sources(gmaps, ovt)
    rows = merge_sources([], read(DATA / "fsq_places.csv"), "Foursquare", rows)   # seed_fsq.py
    yello = read(DATA / "yello_places.csv")   # yello_scrape.py
    for y in yello:   # same phone format as Google Maps / Overture: +20...
        p = re.sub(r"\D", "", y.get("phone", ""))
        y["phone"] = ("+" + p if p.startswith("20") else "+20" + p[1:] if p.startswith("0") else p) if p else ""
    rows = merge_sources([], yello, "EgyptYello", rows)

    for r in rows:
        # --- company LinkedIn: listing > own website > Serper search result
        if r.get("linkedin"):
            r["linkedin_source"] = "listing (Google Maps / Overture) - high"
        e = enrich.get(r["place_key"], {})
        for k, v in e.items():
            if v and not r.get(k) and k not in ("emails_site", "linkedin", "owner_linkedin", "owner_name", "owner_title"):
                r[k] = v
        if e.get("linkedin") and not r.get("linkedin"):
            r["linkedin"], r["linkedin_source"] = e["linkedin"], "company website link - high"
        if e.get("emails_site"):  # union, site emails first (they're confirmed on the company's own site)
            merged = e["emails_site"].split(";") + (r.get("emails") or "").split(";")
            r["emails"] = ";".join(dict.fromkeys(x for x in merged if x))
        s1, s2 = search.get(r["place_key"], {}), search_owner.get(r["place_key"], {})
        if s1.get("linkedin") and not r.get("linkedin"):
            r["linkedin"] = s1["linkedin"]
            r["linkedin_source"] = f"{s1['linkedin_source']} - {s1['linkedin_confidence']}"

        # --- owner: own website > LinkedIn search result > doctor's name in clinic name
        so = s1 if s1.get("owner_linkedin") else s2
        if e.get("owner_name"):
            r["owner_name"] = e["owner_name"]
            r["owner_source"] = f"company website ({e.get('owner_title') or 'named'}) - medium"
        elif so.get("owner_name_search"):
            r["owner_name"] = so["owner_name_search"]
            r["owner_source"] = (f"LinkedIn search result ({so.get('owner_title_search') or 'matched'}) - "
                                 f"{so.get('owner_linkedin_confidence') or 'medium'}")
        else:
            r["owner_name"], r["owner_source"] = owner_from_hint(r)
        if e.get("owner_linkedin"):
            r["owner_linkedin"], r["owner_linkedin_source"] = e["owner_linkedin"], "company website link - medium"
        elif so.get("owner_linkedin"):
            r["owner_linkedin"] = so["owner_linkedin"]
            r["owner_linkedin_source"] = f"{so['owner_linkedin_source']} - {so['owner_linkedin_confidence']}"

        # --- phone / website gaps from Geoapify (OSM); blanks only
        pf = places_fill.get(r["place_key"], {})
        filled = []
        if pf.get("phone") and not r.get("phone"):
            r["phone"] = pf["phone"]
            filled.append("phone")
        if pf.get("website") and not r.get("website"):
            r["website"], r["domain"] = pf["website"], domain_of(pf["website"])
            filled.append("website")
        r["gap_fill_source"] = f"{pf['fill_source']} ({', '.join(filled)})" if filled else ""

        # --- emails
        r["company_email"], found_owner_email = pick_emails(r)
        oe = owner_mail.get(r["place_key"], {})
        if oe.get("owner_email"):
            r["owner_email"] = oe["owner_email"]
            r["owner_email_source"] = oe["owner_email_source"]
            r["owner_email_verification"] = oe["owner_email_verification"]
        elif found_owner_email:
            r["owner_email"] = found_owner_email
            r["owner_email_source"] = "listing/website email matching owner name"
            r["owner_email_verification"] = "unverified"
        r["email_type"] = email_type(r["company_email"], r.get("domain", ""))
        if r["company_email"] and not r.get("email_source"):
            r["email_source"] = "Google Maps website crawl" if r["source"].startswith("Google") \
                else r["source"].split(" + ")[0] + " listing"
        r.setdefault("owner_email", "")
        if r["company_email"] and not r.get("verification_status"):
            r["verification_status"] = "unverified"
        r.setdefault("owner_phone", "")
        r.setdefault("owner_linkedin", "")
        r["domain"] = r.get("domain") or domain_of(r.get("website", ""))
        r["tier"] = tier(r)
        r["confidence"] = confidence(r)

    rows = [r for r in rows if r.get("sector") and r.get("governorate") in GOVERNORATES
            and not (r["sector"] == "Real Estate" and NOT_A_COMPANY.search(r.get("name", "")))]
    rows.sort(key=lambda r: (r["tier"], r["sector"], r.get("subsector", ""), r["name"]))

    cols = {
        "name": "Company Name", "company_email": "Company Email", "linkedin": "Company LinkedIn",
        "website": "Company Website", "address": "Company Address", "phone": "Company Phone",
        "sector": "Sector", "subsector": "Sub-Sector",
        "owner_name": "Owner Name", "owner_phone": "Owner Phone", "owner_email": "Owner Email",
        "owner_linkedin": "Owner LinkedIn", "owner_source": "Owner Source",
        "linkedin_source": "Company LinkedIn Source", "owner_linkedin_source": "Owner LinkedIn Source",
        "owner_email_source": "Owner Email Source", "owner_email_verification": "Owner Email Verification",
        "governorate": "Governorate", "area": "Area", "facebook": "Facebook", "instagram": "Instagram",
        "whatsapp": "WhatsApp", "rating": "Google Rating", "reviews": "Google Reviews",
        "maps_url": "Google Maps URL", "email_type": "Email Type", "email_source": "Email Source",
        "verification_status": "Company Email Verification", "tier": "Tier", "source": "Source",
        "confidence": "Confidence", "gap_fill_source": "Phone/Website Gap-fill Source",
        "lat": "Latitude", "lon": "Longitude", "place_key": "Place ID",
    }
    df = pd.DataFrame([{v: r.get(k, "") for k, v in cols.items()} for r in rows])
    df.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")

    # fill-rate report (waterfall monitoring)
    n = len(df) or 1
    fill = pd.DataFrame([{"Column": c, "Filled": int((df[c].astype(str).str.strip() != "").sum()),
                          "Fill %": round((df[c].astype(str).str.strip() != "").sum() * 100 / n, 1)}
                         for c in list(cols.values())[:12]])
    by_sector = df.groupby(["Sector", "Sub-Sector"]).size().reset_index(name="Companies")

    # list-quality scorecard (adapted from gtm-list-building)
    dup_phone = df[df["Company Phone"] != ""]["Company Phone"].duplicated().sum()
    score = pd.DataFrame([
        {"Check": "Inside Cairo/Giza", "Result": "100% (filtered)", "Target": ">= 95%"},
        {"Check": "Sector fit", "Result": "100% (filtered by category map)", "Target": ">= 90%"},
        {"Check": "Duplicate phones", "Result": f"{dup_phone * 100 / n:.1f}%", "Target": "< 3%"},
        {"Check": "Tier A (domain + phone)", "Result": f"{(df['Tier'] == 'A').sum()}", "Target": "reported"},
        {"Check": "Company phone coverage", "Result": f"{fill.loc[fill.Column == 'Company Phone', 'Fill %'].iloc[0]}%", "Target": "reported"},
        {"Check": "Every row has a source", "Result": f"{(df['Source'] != '').mean() * 100:.0f}%", "Target": "100%"},
    ])

    with pd.ExcelWriter(OUT_XLSX, engine="openpyxl") as xw:
        df.to_excel(xw, sheet_name="Leads", index=False)
        by_sector.to_excel(xw, sheet_name="By sector", index=False)
        fill.to_excel(xw, sheet_name="Fill rates", index=False)
        score.to_excel(xw, sheet_name="Scorecard", index=False)
        ws = xw.sheets["Leads"]
        ws.freeze_panes = "B2"
        ws.auto_filter.ref = ws.dimensions
        for col_cells in ws.columns:
            width = min(45, max(10, max(len(str(c.value or "")) for c in col_cells[:200]) + 2))
            ws.column_dimensions[col_cells[0].column_letter].width = width

    print(f"rows: {len(df)}  -> {OUT_XLSX}")
    print(df["Sector"].value_counts().to_string())
    print(df["Tier"].value_counts().sort_index().to_string())
    print(fill.to_string(index=False))


if __name__ == "__main__":
    main()

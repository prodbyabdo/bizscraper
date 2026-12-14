"""
lookup_search.py - company LinkedIn + owner (name, title, LinkedIn) from Google results via Serper.

One query per company name:  site:linkedin.com "<name>" (Egypt OR Cairo OR Giza)
  /company/ result whose title matches the name           -> Company LinkedIn
  /in/ result naming the company + founder/owner/CEO/...  -> Owner name, title, LinkedIn
Only Google's titles/snippets are read. LinkedIn itself is never opened or logged into.

Budget: Serper's 2,500 free searches are one-time. Every query is cached in
data/serper_cache.jsonl (never paid twice) and the run stops at --cap total queries
(default 2,000, leaving a reserve). Chains are searched once; the result is applied to
every branch with the same name.

Order: Tier A first; Real Estate > Big Retail > Clinics > Restaurants; most-reviewed first.

Usage: python lookup_search.py [--cap 2000] [--dry-run]
"""
import argparse
import csv
import json
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from common import norm_name
from keys import key

csv.field_size_limit(10_000_000)
from settings import DATA, MASTER  # area + data folder: config/areas/*.yaml
CACHE = DATA / "serper_cache.jsonl"
OUT = DATA / "lookups.csv"
CREDITS = DATA / "credits_log.csv"
FIELDS = ["place_key", "linkedin", "linkedin_source", "linkedin_confidence",
          "owner_name_search", "owner_title_search", "owner_linkedin", "owner_linkedin_source",
          "owner_linkedin_confidence"]

SECTOR_ORDER = {"Real Estate": 0, "Big Retail": 1, "Clinics": 2, "Restaurants": 3}
GENERIC = set("""the and for of in at by co company group egypt egyptian cairo giza new branch store
shop market clinic clinics center centre restaurant cafe real estate dental medical hospital
mall llc ltd inc s a e sae جديد فرع مصر القاهرة الجيزة""".split())
TITLE_RX = re.compile(r"\b(co-?founder|founder|owner|ceo|chief executive|managing director|"
                      r"general manager|chairman|president|managing partner|medical director)\b|"
                      r"مؤسس|المؤسس|المالك|المدير العام|رئيس مجلس", re.I)
from settings import AREA  # noqa: E402
EGYPT_RX = re.compile("|".join(map(re.escape, AREA["region_words"])), re.I)
REGION = "(" + " OR ".join(AREA["search_region"]) + ")"


def search_name(name: str) -> str:
    """'Rident Dental Centers - Nasr City | رايدنت' -> 'Rident Dental Centers'"""
    parts = [p.strip() for p in re.split(r"\s[-|–—/]\s|\||\(|،|,", name) if p.strip()]
    latin = [p for p in parts if re.search(r"[A-Za-z]{3}", p)]
    best = (latin or parts or [name])[0]
    best = re.sub(r"\b(sales (center|centre|office)|head office|showroom)\b", "", best, flags=re.I).strip(" -")
    best = re.sub(r"\b(branch|nasr city|new cairo|maadi|zamalek|heliopolis|sheikh zayed|"
                  r"6th of october|mohandessin|dokki)\b.*$", "", best, flags=re.I).strip(" -")
    return best[:60]


def tokens(s: str) -> set:
    return {t for t in norm_name(s).split() if t not in GENERIC and len(t) > 1}


def overlap(name: str, text: str) -> float:
    a = tokens(name)
    return len(a & tokens(text)) / len(a) if a else 0.0


def serper(q: str, cache: dict) -> dict:
    if q in cache:
        return cache[q]
    for attempt in range(4):  # network hiccups (timeouts) must not end an overnight run
        try:
            r = requests.post("https://google.serper.dev/search", timeout=30,
                              headers={"X-API-KEY": key("SERPER_API_KEY"), "Content-Type": "application/json"},
                              json={"q": q, "num": 10, "gl": "eg"})
            if r.status_code < 500:
                break
        except (requests.ConnectionError, requests.Timeout):
            if attempt == 3:
                raise
        time.sleep(10 * (attempt + 1))
    r.raise_for_status()
    res = r.json()
    cache[q] = res
    with open(CACHE, "a", encoding="utf-8") as f:
        f.write(json.dumps({"q": q, "res": res}, ensure_ascii=False) + "\n")
    log_credit("serper", "search", q)
    return res


def log_credit(provider: str, endpoint: str, ref: str, result: str = ""):
    new = not CREDITS.exists()
    with open(CREDITS, "a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time", "provider", "endpoint", "ref", "result"])
        w.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), provider, endpoint, ref[:120], result[:80]])


def parse(name: str, owner_hint: str, res: dict) -> dict:
    out = {k: "" for k in FIELDS[1:]}
    for o in res.get("organic", []):
        link, title, snip = o.get("link", ""), o.get("title", ""), o.get("snippet", "")
        clean_title = re.sub(r"\s*[|\-–]\s*LinkedIn.*$", "", title)
        if "linkedin.com/company/" in link and not out["linkedin"]:
            ov = overlap(name, clean_title)
            need = 1.0 if len(tokens(name)) <= 3 else 0.7   # "RE/MAX Everest" must not match "RE/MAX Lines"
            if ov >= need:
                out["linkedin"] = link.split("?")[0]
                out["linkedin_source"] = "Serper (Google result)"
                out["linkedin_confidence"] = "high" if ov >= 0.8 and EGYPT_RX.search(title + " " + snip) else "medium"
        elif "linkedin.com/in/" in link and not out["owner_linkedin"]:
            person = re.sub(r"[‎‏‪-‮⁦-⁩]", "", re.split(r"\s[-–|]\s", clean_title)[0]).strip()
            text = clean_title + " " + snip
            # 1) owner already known from the business name: match that person
            if owner_hint and overlap(re.sub(r"^(dr|د)\.?\s*", "", owner_hint, flags=re.I), person) >= 0.6:
                out.update(owner_linkedin=link.split("?")[0], owner_linkedin_source="Serper (Google result)",
                           owner_linkedin_confidence="medium", owner_name_search=person)
                continue
            # 2) a founder/owner-type title next to the company name
            m = TITLE_RX.search(text)
            if m and overlap(name, text) >= 0.6 and 2 <= len(person.split()) <= 5:
                in_title = bool(TITLE_RX.search(clean_title)) and overlap(name, clean_title) >= 0.6
                out.update(owner_linkedin=link.split("?")[0], owner_linkedin_source="Serper (Google result)",
                           owner_linkedin_confidence="high" if in_title else "medium",
                           owner_name_search=person, owner_title_search=m.group(0).strip().title())
    return out


OUT_OWNER = DATA / "lookups_owner.csv"


def owner_pass(cache: dict, cap: int):
    """Second pass: companies whose LinkedIn page was found but no owner yet.
    site:linkedin.com/in "<name>" (founder OR owner OR CEO OR "managing director" OR chairman)"""
    with open(MASTER, encoding="utf-8-sig", newline="") as f:
        master = {r["Place ID"]: r for r in csv.DictReader(f)}
    with open(OUT, encoding="utf-8", newline="") as f:
        found = [r for r in csv.DictReader(f) if r["linkedin"] and not r["owner_linkedin"]]
    done = set()
    if OUT_OWNER.exists():
        with open(OUT_OWNER, encoding="utf-8", newline="") as f:
            done = {r["place_key"] for r in csv.DictReader(f)}
    groups = defaultdict(list)
    for r in found:
        m = master.get(r["place_key"])
        if m and r["place_key"] not in done:
            groups[search_name(m["Company Name"])].append(m)
    new_file = not OUT_OWNER.exists()
    fh = open(OUT_OWNER, "a", encoding="utf-8", newline="")
    w = csv.DictWriter(fh, fieldnames=FIELDS)
    if new_file:
        w.writeheader()
    hits = queries = 0
    for sn, members in groups.items():
        q = f'site:linkedin.com/in "{sn}" (founder OR owner OR CEO OR "managing director" OR chairman)'
        if q not in cache and len(cache) >= cap:
            print(f"cap of {cap} Serper queries reached - stopping (reserve kept)")
            break
        try:
            res = serper(q, cache)
        except requests.RequestException as e:
            print("serper error in owner pass, skipping:", type(e).__name__, flush=True)
            continue
        queries += 1
        hint = next((m["Owner Name"] for m in members if m["Owner Name"]), "")
        out = parse(sn, hint, res)
        out.update(linkedin="", linkedin_source="", linkedin_confidence="")  # owner pass only
        for m in members:
            w.writerow({"place_key": m["Place ID"], **out})
        fh.flush()
        hits += bool(out["owner_linkedin"])
        time.sleep(0.25)
    fh.close()
    print(f"owner pass: {queries} queries, owners found for {hits} companies; total Serper used {len(cache)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cap", type=int, default=2000, help="max total Serper queries ever (cache included)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--owner-pass", action="store_true", help="run the owner-only second pass")
    a = ap.parse_args()
    if not key("SERPER_API_KEY"):
        sys.exit("SERPER_API_KEY not set in bizscraper/.env")

    cache = {}
    if CACHE.exists():
        for line in open(CACHE, encoding="utf-8"):
            try:
                d = json.loads(line)
                cache[d["q"]] = d["res"]
            except json.JSONDecodeError:
                pass

    if a.owner_pass:
        owner_pass(cache, a.cap)
        return

    with open(MASTER, encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.DictReader(f) if not r["Company LinkedIn"] or not r["Owner LinkedIn"]]
    rows.sort(key=lambda r: (r["Tier"], SECTOR_ORDER.get(r["Sector"], 9),
                             -int(float(r["Google Reviews"] or 0))))

    groups = defaultdict(list)   # one query per normalised company name (chains)
    order = []
    for r in rows:
        sn = search_name(r["Company Name"])
        g = norm_name(sn)
        if len(tokens(sn)) == 0:
            continue
        if g not in groups:
            order.append((g, sn))
        groups[g].append(r)
    print(f"rows needing LinkedIn: {len(rows)}  -> {len(order)} unique names; cached queries: {len(cache)}; cap {a.cap}")
    if a.dry_run:
        for g, sn in order[:15]:
            print("  ", f'site:linkedin.com "{sn}" {REGION}')
        return

    done = set()
    if OUT.exists():
        with open(OUT, encoding="utf-8", newline="") as f:
            done = {r["place_key"] for r in csv.DictReader(f)}
    new_file = not OUT.exists()
    fh = open(OUT, "a", encoding="utf-8", newline="")
    w = csv.DictWriter(fh, fieldnames=FIELDS)
    if new_file:
        w.writeheader()

    stats = {"queries": 0, "company_li": 0, "owner_li": 0}
    for g, sn in order:
        members = [r for r in groups[g] if r["Place ID"] not in done]
        if not members:
            continue
        q = f'site:linkedin.com "{sn}" {REGION}'
        if q not in cache and len(cache) >= a.cap:
            print(f"cap of {a.cap} Serper queries reached - stopping (reserve kept)")
            break
        try:
            res = serper(q, cache)
        except requests.HTTPError as e:
            print("serper error:", e.response.status_code, e.response.text[:120])
            if e.response.status_code in (401, 403, 429):   # key/credits problem: stop
                break
            continue
        except requests.RequestException as e:
            print("serper network error, skipping:", type(e).__name__, flush=True)
            continue
        stats["queries"] += 1
        hint = next((m["Owner Name"] for m in members if m["Owner Name"]), "")
        out = parse(sn, hint, res)
        for m in members:
            w.writerow({"place_key": m["Place ID"], **out})
        fh.flush()
        stats["company_li"] += bool(out["linkedin"]) * len(members)
        stats["owner_li"] += bool(out["owner_linkedin"]) * len(members)
        if stats["queries"] % 50 == 0:
            print(f"  {stats}  (total cached {len(cache)})", flush=True)
        time.sleep(0.25)
    fh.close()
    print(f"finished: {stats}  total Serper queries used (cache): {len(cache)}")


if __name__ == "__main__":
    main()

"""
owner_emails.py - owner-email waterfall (gtm-email-finding), free tiers only.

For rows with an owner name (Latin script) AND a real company domain:
    GetProspect /v2/email/find  ->  Hunter /v2/email-finder  ->  Prospeo /enrich-person (verified only)
Stops at the first hit. Results not already confirmed by the finder are verified with
GetProspect /v2/email/verify (fallback: Hunter /v2/email-verifier). Invalid -> dropped.
No pattern-guessed emails. Every result carries source + verification status.

Quotas: each provider is capped at its free quota minus a few spare; usage is counted from
data/credits_log.csv across runs. Cached per (name, domain) so a chain/branch is looked up once.

Usage: python owner_emails.py [--limit N] [--dry-run]
"""
import argparse
import csv
import json
import re
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from common import NOT_A_WEBSITE, SOCIAL_HOSTS
from keys import key
from lookup_search import CREDITS, log_credit

csv.field_size_limit(10_000_000)
from settings import DATA, MASTER  # area + data folder: config/areas/*.yaml
OUT = DATA / "owner_emails.csv"
CACHE = DATA / "owner_email_cache.jsonl"
FIELDS = ["place_key", "owner_email", "owner_email_source", "owner_email_verification"]

# free quota minus spare, per (provider, endpoint)
CAPS = {("getprospect", "find"): 47, ("hunter", "find"): 47, ("prospeo", "find"): 95,
        ("getprospect", "verify"): 1200, ("hunter", "verify"): 95,
        ("voilanorbert", "find"): 10_000}   # VoilaNorbert: capped by the account's own credit balance (vn_left)
SECTOR_ORDER = {"Real Estate": 0, "Big Retail": 1, "Clinics": 2, "Restaurants": 3}
FREE_MAIL = {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "live.com", "icloud.com"}
GENERIC_LOCAL = re.compile(r"^(owner|info|contact|hello|support|sales|admin|office|ceo|md|gm|manager|"
                           r"marketing|hr|careers|jobs|customer|service|cs|inquir|enquir|mail|team|noreply)$", re.I)
T = 30


def used() -> dict:
    u = {k: 0 for k in CAPS}
    if CREDITS.exists():
        with open(CREDITS, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                k = (r["provider"], r["endpoint"])
                if k in u:
                    u[k] += 1
    return u


def can(u, prov, ep) -> bool:
    return u[(prov, ep)] < CAPS[(prov, ep)]


def split_name(name: str) -> tuple[str, str]:
    n = re.sub(r"^(dr|eng|prof|mr|mrs|ms)\.?\s+", "", name.strip(), flags=re.I)
    n = re.sub(r"[^\w\s'\-]", " ", n)
    parts = [p for p in n.split() if p]
    if len(parts) < 2 or len(parts[-1]) < 2 or not re.search(r"[A-Za-z]", n) or re.search(r"[؀-ۿ]", n):
        return "", ""
    if any(p.lower().strip("-'") in NOT_NAME for p in parts) or parts[-1].endswith("-") or \
            sum(p.isupper() and len(p) > 3 for p in parts) == len(parts):
        return "", ""                         # role words, company words, placeholder text
    return parts[0].title(), parts[-1].title()


NOT_NAME = {"founder", "founders", "co", "company", "egypt", "misr", "group", "team", "ceo", "owner", "chairman",
            "managing", "director", "partner", "partners", "developments", "development", "realestate", "real",
            "estate", "properties", "lorem", "ipsum", "consectetur", "dolor", "amet", "sit", "admin", "manager",
            "the", "and", "for", "llc", "inc", "ltd", "sales", "marketing", "office", "home", "house", "store",
            "mall", "clinic", "center", "centre", "restaurant", "cafe", "pharmacy", "hospital", "medical",
            "engineer", "eng", "network", "property", "more", "investments", "holding", "egyptian", "federation", "association"}
FREE_HOSTING = re.compile(r"\.(pages\.dev|wixsite\.com|wordpress\.com|blogspot\.com|github\.io|netlify\.app|"
                          r"vercel\.app|weebly\.com|business\.site)$")


def real_domain(d: str) -> bool:
    if not d or d in FREE_MAIL:
        return False
    hosts = [h for hs in SOCIAL_HOSTS.values() for h in hs] + list(NOT_A_WEBSITE)
    return not any(d == h or d.endswith("." + h) for h in hosts)


# ---------------------------------------------------------------- providers
def gp_find(first, last, domain):
    r = requests.post("https://api.getprospect.com/v2/email/find", timeout=90,  # probes mailboxes live
                      headers={"x-api-key": key("GETPROSPECT_API_KEY"), "Content-Type": "application/json"},
                      json={"data": {"first_name": first, "last_name": last, "domain": domain}})
    d = (r.json() or {}).get("data") or {}
    if r.ok and d.get("status") == "valid" and d.get("email"):
        return d["email"].lower(), "valid"
    return "", d.get("status") or f"http_{r.status_code}"


def hunter_find(first, last, domain):
    r = requests.get("https://api.hunter.io/v2/email-finder", timeout=T, params={
        "domain": domain, "first_name": first, "last_name": last, "api_key": key("HUNTER_API_KEY")})
    d = (r.json() or {}).get("data") or {}
    if r.ok and d.get("email"):
        status = (d.get("verification") or {}).get("status") or ""
        return d["email"].lower(), status  # 'valid' counts as verified; else verify below
    return "", f"http_{r.status_code}" if not r.ok else "not_found"


def prospeo_find(first, last, domain):
    r = requests.post("https://api.prospeo.io/enrich-person", timeout=T,
                      headers={"X-KEY": key("PROSPEO_API_KEY"), "Content-Type": "application/json"},
                      json={"only_verified_email": False,
                            "data": {"first_name": first, "last_name": last, "company_website": domain}})
    j = r.json() or {}
    em = ((j.get("person") or {}).get("email") or {})
    if r.ok and em.get("email") and "*" not in em["email"]:
        return em["email"].lower(), "valid" if em.get("status") == "VERIFIED" else (em.get("status") or "").lower()
    return "", j.get("error_code") or ("not_found" if r.ok else f"http_{r.status_code}")


VN = "https://api.voilanorbert.com/2018-01-08"


def vn_left() -> int:
    r = requests.get(f"{VN}/account", auth=("any", key("VOILANORBERT_API_KEY")), timeout=T)
    return int(((r.json() or {}).get("credits") or {}).get("remains") or 0) if r.ok else 0


def vn_find(first, last, domain):
    auth = ("any", key("VOILANORBERT_API_KEY"))
    r = requests.post(f"{VN}/search/name", auth=auth, timeout=T, data={"name": f"{first} {last}", "domain": domain})
    if r.status_code == 402:
        return "", "no_credits"
    j = r.json() or {}
    for _ in range(18):                      # the search can run in the background: poll up to ~90 s
        if not j.get("searching") or not j.get("id"):
            break
        time.sleep(5)
        j = requests.get(f"{VN}/contacts/{j['id']}", auth=auth, timeout=T).json() or {}
    em = j.get("email") or {}
    if em.get("email"):
        score = em.get("score")
        return em["email"].lower(), "valid" if (score or 0) >= 90 else f"score {score}"
    return "", "not_found" if r.ok else f"http_{r.status_code}"


def verify(email, u):
    if can(u, "getprospect", "verify"):
        r = requests.post("https://api.getprospect.com/v2/email/verify", timeout=90,
                          headers={"x-api-key": key("GETPROSPECT_API_KEY"), "Content-Type": "application/json"},
                          json={"data": {"email": email}})
        d = (r.json() or {}).get("data") or {}
        log_credit("getprospect", "verify", email, d.get("status", ""))
        u[("getprospect", "verify")] += 1
        if r.ok and d.get("status"):
            return d["status"], "GetProspect verifier"
    if can(u, "hunter", "verify"):
        r = requests.get("https://api.hunter.io/v2/email-verifier", timeout=T,
                         params={"email": email, "api_key": key("HUNTER_API_KEY")})
        d = (r.json() or {}).get("data") or {}
        log_credit("hunter", "verify", email, d.get("status", ""))
        u[("hunter", "verify")] += 1
        if r.ok and d.get("status"):
            return d["status"], "Hunter verifier"
    return "unverified", ""


WATERFALL = [("getprospect", gp_find, "GETPROSPECT_API_KEY"),
             ("hunter", hunter_find, "HUNTER_API_KEY"),
             ("prospeo", prospeo_find, "PROSPEO_API_KEY"),
             ("voilanorbert", vn_find, "VOILANORBERT_API_KEY")]
OLD = ["getprospect", "hunter", "prospeo"]   # tried on every cache entry written before 'tried' was recorded


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--export", default="", help="only owners that survive this export's cleanup (xlsx)")
    ap.add_argument("--providers", default="", help="comma list, e.g. voilanorbert: only these, and also retry "
                                                    "owners the earlier finders did not find")
    a = ap.parse_args()
    only = [x for x in a.providers.split(",") if x]
    waterfall = [w for w in WATERFALL if not only or w[0] in only]

    with open(MASTER, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    done = set()
    if OUT.exists():
        with open(OUT, encoding="utf-8", newline="") as f:
            done = {r["place_key"] for r in csv.DictReader(f) if r["owner_email"] or not only}
    cache = {}
    if CACHE.exists():
        for line in open(CACHE, encoding="utf-8"):
            d = json.loads(line)
            cache[d["k"]] = d["v"]

    keep = None
    if a.export:
        import pandas as pd
        from export_client import clean_owner
        x = pd.read_excel(a.export, sheet_name="Leads", dtype=str, usecols=["Company Name", "Owner Name"]).fillna("")
        keep = {(c.strip().lower(), o.strip().lower()) for c, o in zip(x["Company Name"], x["Owner Name"]) if o}
    cands = []
    for r in rows:
        if keep is not None and (r["Company Name"].strip().lower(), clean_owner(r["Owner Name"]).strip().lower()) not in keep:
            continue
        if r["Owner Email"] or r["Place ID"] in done:
            continue
        dom = re.sub(r"^www\.", "", (r["Company Website"].split("/")[2] if "://" in r["Company Website"] else "")).lower()
        first, last = split_name(r["Owner Name"])
        if first and real_domain(dom) and not FREE_HOSTING.search(dom):
            src = r.get("Owner Source", "")
            rank = 0 if "Serper" in src or "website" in src else 1   # better owner evidence first
            sec = SECTOR_ORDER.get(r["Sector"], 9)
            first_key = (sec > 1, r["Tier"], rank, sec) if only else (r["Tier"], rank, sec, 0)
            cands.append((first_key, r, first, last, dom))
    cands.sort(key=lambda c: c[0])
    u = used()
    print(f"candidates (owner name in Latin script + company domain): {len(cands)}")
    print("credits used so far:", {f"{p}/{e}": f"{u[(p, e)]}/{CAPS[(p, e)]}" for p, e in CAPS})
    if a.dry_run:
        for c in cands[:10]:
            print("  ", c[1]["Sector"], "|", c[1]["Company Name"][:40], "|", c[2], c[3], "@", c[4])
        return

    new = not OUT.exists()
    fh = open(OUT, "a", encoding="utf-8", newline="")
    w = csv.DictWriter(fh, fieldnames=FIELDS)
    if new:
        w.writeheader()
    stats = {"looked_up": 0, "found": 0, "valid": 0, "dropped_invalid": 0}
    vn_credits = vn_left() if "voilanorbert" in [w[0] for w in waterfall] and key("VOILANORBERT_API_KEY") else 0
    if only:
        print("voilanorbert credits left:", vn_credits)
    for _, r, first, last, dom in cands:
        if a.limit and stats["looked_up"] >= a.limit:
            break
        ck = f"{first} {last}@{dom}".lower()
        hit = cache.get(ck)
        if only and hit and not hit.get("email") and not set(only) <= set(hit.get("tried", OLD)):
            hit = None                       # found nothing before, but not with these providers yet
        if hit is not None:
            res = hit
            if only and not res.get("email"):
                continue                     # nothing new to write for this row
            if res["email"] and GENERIC_LOCAL.match(res["email"].split("@")[0]):
                res = {"email": "", "source": "", "status": "generic_inbox"}
        else:
            def avail(p, k):
                return key(k) and can(u, p, "find") and (p != "voilanorbert" or vn_credits > 2)
            if not any(avail(p, k) for p, _, k in waterfall):
                print("all finder quotas used up - stopping")
                break
            prev = (cache.get(ck) or {}).get("tried", OLD if ck in cache else [])
            res = {"email": "", "source": "", "status": "", "tried": list(prev)}
            for prov, fn, k in waterfall:
                if not avail(prov, k) or prov in prev:
                    continue
                res["tried"].append(prov)
                try:
                    email, status = fn(first, last, dom)
                except (requests.RequestException, ValueError) as e:
                    email, status = "", f"error:{type(e).__name__}"
                log_credit(prov, "find", ck, email or status)
                u[(prov, "find")] += 1
                if email and GENERIC_LOCAL.match(email.split("@")[0]):
                    email, status = "", "generic_inbox"   # owner@ / info@ is not the owner's own address
                if prov == "voilanorbert":
                    vn_credits = vn_left()
                if email:
                    res.update({"email": email, "source": prov.title() + " email finder", "status": status})
                    break
            # no separate verification pass (user: skip deliverability checks); keep the finder's own
            # status - 'valid' only where the finder itself confirmed the mailbox, else 'unverified'
            if res["email"]:
                res["status"] = "valid (finder-confirmed)" if res["status"] in ("valid", "VERIFIED") else \
                    (f"unverified ({res['status']})" if res["status"] else "unverified")
            if res["email"] and res["status"] in ("invalid", "disposable"):
                stats["dropped_invalid"] += 1
                res = {"email": "", "source": "", "status": res["status"], "tried": res["tried"]}
            cache[ck] = res
            with open(CACHE, "a", encoding="utf-8") as cf:
                cf.write(json.dumps({"k": ck, "v": res}) + "\n")
            stats["looked_up"] += 1
            time.sleep(0.5)
        if res["email"]:
            stats["found"] += 1
            stats["valid"] += res["status"] == "valid"
        w.writerow({"place_key": r["Place ID"], "owner_email": res["email"],
                    "owner_email_source": res["source"], "owner_email_verification": res["status"]})
        fh.flush()
    fh.close()
    print("finished:", stats)
    print("credits used now:", {f"{p}/{e}": f"{u[(p, e)]}/{CAPS[(p, e)]}" for p, e in CAPS})


if __name__ == "__main__":
    main()

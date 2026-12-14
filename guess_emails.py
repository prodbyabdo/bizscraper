"""
guess_emails.py - owner emails by pattern guess, kept ONLY when a mail server (or GetProspect) accepts them.

Candidates (best data first): owner name in Latin script that survives the latest export's cleanup,
company on a real domain (no free mail / free hosting), no owner email yet. Owners whose domain has
known staff emails get that domain's format (1 guess); others get the 3 most common formats.
Order: pattern-known first, then Real Estate, Big Retail, Clinics, Restaurants.

SMTP check (nothing is ever sent): MX lookup -> EHLO -> MAIL FROM:<> -> RCPT TO -> QUIT.
  - each domain is first tested with a random address: accepted = catch-all -> unverifiable, stop
  - at most 1 RCPT per domain every 20 s, at most 3 guesses per owner
  - 4xx / greylisting / block replies stop that domain (-> unknown)
  - block replies that point at our IP (blocklist/RBL/reputation) from 3 domains stop the whole job
GetProspect verifier (remaining free credits) backs up domains that gave no SMTP answer, never catch-alls.

Output: only accepted addresses, appended to data/owner_emails.csv with verification
"verified (mail server)" or "verified (GetProspect)". Per-owner outcomes: data/guess_emails.csv
(resumable). Usage: python guess_emails.py [--export X.xlsx] [--domains-parallel 4] [--limit N]
"""
import argparse
import csv
import random
import re
import smtplib
import socket
import string
import sys
import threading
import time
import unicodedata
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import dns.resolver
import requests

sys.path.insert(0, str(Path(__file__).parent))
from keys import key
from lookup_search import log_credit
from owner_emails import (CAPS, FREE_HOSTING, GENERIC_LOCAL, SECTOR_ORDER, can, real_domain, split_name, used)

csv.field_size_limit(10_000_000)
from settings import DATA, MASTER  # area + data folder: config/areas/*.yaml
OWNER_OUT = DATA / "owner_emails.csv"
LOG = DATA / "guess_emails.csv"
LOG_FIELDS = ["time", "place_key", "owner", "domain", "pattern_known", "tried", "outcome", "email"]
HELO = "verifier.local"            # generic: no machine or user name goes to other servers
GAP = 20                           # seconds between RCPTs on one domain
BLOCK_RX = re.compile(r"spamhaus|block ?list|black ?list|\brbl\b|dnsbl|reputation|listed|banned|"
                      r"blocked using|client host .* blocked|ip .* (blocked|rejected)|poor reputation", re.I)
EMAIL_RX = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")

lock = threading.Lock()
blocked_domains = []               # domains whose replies pointed at our IP
stop_all = threading.Event()


def ascii_name(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]", "", s)


def domain_of(url: str) -> str:
    return re.sub(r"^www\.", "", url.split("/")[2].lower()) if "://" in url else ""


def infer_pattern(locals_: list[str]) -> str:
    votes = defaultdict(int)
    for lp in locals_:
        if GENERIC_LOCAL.match(lp):
            continue
        if re.fullmatch(r"[a-z]\.[a-z]{2,}", lp):
            votes["f.last"] += 1
        elif re.fullmatch(r"[a-z]{2,}\.[a-z]{2,}", lp):
            votes["first.last"] += 1
        elif re.fullmatch(r"[a-z]{2,}_[a-z]{2,}", lp):
            votes["first_last"] += 1
        elif re.fullmatch(r"[a-z]{3,12}", lp):
            votes["first"] += 1
    return max(votes, key=votes.get) if votes else ""


def make(pattern: str, first: str, last: str) -> str:
    return {"first.last": f"{first}.{last}", "first": first, "flast": f"{first[0]}{last}",
            "f.last": f"{first[0]}.{last}", "first_last": f"{first}_{last}"}[pattern]


def mx_hosts(domain: str) -> list[str]:
    try:
        ans = dns.resolver.resolve(domain, "MX", lifetime=10)
        return [str(r.exchange).rstrip(".") for r in sorted(ans, key=lambda r: r.preference)]
    except Exception:
        return []


def is_block(code: int, msg: bytes) -> bool:
    return code >= 500 and bool(BLOCK_RX.search(msg.decode("latin-1", "ignore")))


def smtp_domain(domain: str, owners: list[dict]) -> dict:
    """returns {'status': catch_all|unknown|checked|blocked|no_mx, 'accepted': {email}, 'rejected': {email}}"""
    res = {"status": "unknown", "accepted": set(), "rejected": set()}
    hosts = mx_hosts(domain)
    if not hosts:
        res["status"] = "no_mx"
        return res
    s = None
    for h in hosts[:2]:
        try:
            s = smtplib.SMTP(h, 25, local_hostname=HELO, timeout=25)
            break
        except (OSError, smtplib.SMTPException):
            s = None
    if s is None:
        return res                                         # unknown -> GetProspect backup
    try:
        code, msg = s.ehlo()
        if code >= 400:
            code, msg = s.helo()
        code, msg = s.mail("")
        if code >= 400:
            res["status"] = "blocked" if is_block(code, msg) else "unknown"
            return res
        rnd = "zq" + "".join(random.choices(string.ascii_lowercase + string.digits, k=12)) + "@" + domain
        code, msg = s.rcpt(rnd)
        if code in (250, 251):
            res["status"] = "catch_all"
            return res
        if code >= 400 and code < 500 or (code >= 500 and is_block(code, msg)):
            res["status"] = "blocked" if is_block(code, msg) else "unknown"
            return res
        res["status"] = "checked"
        for o in owners:
            for e in o["guesses"]:
                if stop_all.is_set():
                    return res
                time.sleep(GAP)
                code, msg = s.rcpt(e)
                if code in (250, 251):
                    res["accepted"].add(e)
                    break                                  # one accepted address per owner is enough
                if 400 <= code < 500:
                    res["status"] = "unknown"              # greylisting / temp failure: stop this domain
                    return res
                if is_block(code, msg):
                    res["status"] = "blocked"
                    return res
                res["rejected"].add(e)
        return res
    except (OSError, smtplib.SMTPException):
        if res["status"] != "checked":
            res["status"] = "unknown"
        return res
    finally:
        try:
            s.quit()
        except Exception:
            pass


def gp_verify(email: str) -> str:
    r = requests.post("https://api.getprospect.com/v2/email/verify", timeout=90,
                      headers={"x-api-key": key("GETPROSPECT_API_KEY"), "Content-Type": "application/json"},
                      json={"data": {"email": email}})
    st = ((r.json() or {}).get("data") or {}).get("status", "") if r.ok else f"http_{r.status_code}"
    log_credit("getprospect", "verify", email, st)
    return st


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--export", required=True, help="latest export: only owners that survive its cleanup")
    ap.add_argument("--domains-parallel", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0, help="max domains this run")
    ap.add_argument("--stop-at", default="")
    ap.add_argument("--gp-only", action="store_true",
                    help="no SMTP from this PC (e.g. its IP is on the Spamhaus PBL): GetProspect verifier only")
    a = ap.parse_args()
    deadline = time.mktime(time.strptime(a.stop_at, "%Y-%m-%d %H:%M")) if a.stop_at else 0

    import pandas as pd
    from export_client import clean_owner
    x = pd.read_excel(a.export, sheet_name="Leads", dtype=str, usecols=["Company Name", "Owner Name"]).fillna("")
    keep = {(c.strip().lower(), o.strip().lower()) for c, o in zip(x["Company Name"], x["Owner Name"]) if o}

    with open(MASTER, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    has_email = set()
    if OWNER_OUT.exists():
        with open(OWNER_OUT, encoding="utf-8", newline="") as f:
            has_email = {r["place_key"] for r in csv.DictReader(f) if r["owner_email"]}
    done = set()
    if LOG.exists():
        with open(LOG, encoding="utf-8", newline="") as f:
            done = {r["place_key"] for r in csv.DictReader(f)}

    # known staff emails per domain -> format
    staff = defaultdict(list)
    for fn in ("enrichment.csv", "enrichment_fc.csv", "enrichment_c4a.csv"):
        p = DATA / fn
        if p.exists():
            with open(p, encoding="utf-8", newline="") as f:
                for r in csv.DictReader(f):
                    for e in EMAIL_RX.findall(r.get("emails_site", "")):
                        lp, d = e.lower().rsplit("@", 1)
                        staff[re.sub(r"^www\.", "", d)].append(lp)
    for r in rows:
        for e in EMAIL_RX.findall(r.get("Company Email", "")):
            lp, d = e.lower().rsplit("@", 1)
            staff[d].append(lp)

    by_domain = defaultdict(list)
    for r in rows:
        if r["Place ID"] in done or r["Place ID"] in has_email or r["Owner Email"]:
            continue
        if (r["Company Name"].strip().lower(), clean_owner(r["Owner Name"]).strip().lower()) not in keep:
            continue
        dom = domain_of(r["Company Website"])
        first, last = split_name(r["Owner Name"])
        first, last = ascii_name(first), ascii_name(last)
        if not (first and last and len(first) >= 2 and real_domain(dom) and not FREE_HOSTING.search(dom)):
            continue
        pat = infer_pattern(staff.get(dom, []))
        guesses = [make(pat, first, last)] if pat else [make(p, first, last) for p in ("first.last", "first", "flast")]
        guesses = list(dict.fromkeys(g + "@" + dom for g in guesses))[:3]
        owner_key = f"{first} {last}"
        grp = by_domain[dom]
        o = next((o for o in grp if o["owner"] == owner_key), None)
        if o:
            o["rows"].append(r)
        else:
            grp.append({"owner": owner_key, "guesses": guesses, "rows": [r], "pattern": pat})
    doms = sorted(by_domain, key=lambda d: (not any(o["pattern"] for o in by_domain[d]),
                                            min(SECTOR_ORDER.get(r["Sector"], 9) for o in by_domain[d] for r in o["rows"])))
    if a.limit:
        doms = doms[:a.limit]
    n_owners = sum(len(by_domain[d]) for d in doms)
    print(f"domains: {len(doms)}  owners: {n_owners}  (pattern known for "
          f"{sum(1 for d in doms if any(o['pattern'] for o in by_domain[d]))} domains)", flush=True)

    new_owner = not OWNER_OUT.exists()
    fo = open(OWNER_OUT, "a", encoding="utf-8", newline="")
    wo = csv.DictWriter(fo, fieldnames=["place_key", "owner_email", "owner_email_source", "owner_email_verification"])
    if new_owner:
        wo.writeheader()
    new_log = not LOG.exists()
    fl = open(LOG, "a", encoding="utf-8", newline="")
    wl = csv.DictWriter(fl, fieldnames=LOG_FIELDS)
    if new_log:
        wl.writeheader()
    stats = defaultdict(int)
    unknown_domains = []

    def record(dom, o, outcome, email, how):
        o["done"] = True
        with lock:
            for r in o["rows"]:
                wl.writerow({"time": time.strftime("%H:%M:%S"), "place_key": r["Place ID"], "owner": o["owner"],
                             "domain": dom, "pattern_known": o["pattern"] or "", "tried": len(o["guesses"]),
                             "outcome": outcome, "email": email})
                if email:
                    wo.writerow({"place_key": r["Place ID"], "owner_email": email,
                                 "owner_email_source": f"pattern guess ({o['pattern'] or 'common formats'})",
                                 "owner_email_verification": how})
            fl.flush()
            fo.flush()

    def work(dom):
        if stop_all.is_set() or (deadline and time.time() >= deadline):
            return
        owners = by_domain[dom]
        res = smtp_domain(dom, owners)
        log_credit("smtp", "rcpt", dom, res["status"])
        with lock:
            stats["domains_" + res["status"]] += 1
            if res["status"] == "blocked":
                blocked_domains.append(dom)
                if len(blocked_domains) >= 3:
                    print(f"block replies from {len(blocked_domains)} domains ({', '.join(blocked_domains)}) - "
                          "stopping the whole job", flush=True)
                    stop_all.set()
        for o in owners:
            hit = next((e for e in o["guesses"] if e in res["accepted"]), "")
            if hit:
                stats["verified_smtp"] += 1
                record(dom, o, "verified (mail server)", hit, "verified (mail server)")
            elif res["status"] in ("catch_all", "checked", "no_mx"):
                record(dom, o, res["status"] if res["status"] != "checked" else "rejected", "", "")
        if res["status"] in ("unknown", "blocked"):
            with lock:
                unknown_domains.append(dom)
        with lock:
            stats["done"] += 1
            if stats["done"] % 25 == 0:
                print(time.strftime("%H:%M"), dict(stats), flush=True)

    if a.gp_only:
        unknown_domains.extend(doms)
    else:
        with ThreadPoolExecutor(max_workers=a.domains_parallel) as ex:
            list(ex.map(work, doms))

    # GetProspect backup: domains with no SMTP answer (never catch-alls), RE / retail first
    u = used()
    unknown_domains.sort(key=lambda d: min(SECTOR_ORDER.get(r["Sector"], 9) for o in by_domain[d] for r in o["rows"]))
    for dom in unknown_domains:
        if deadline and time.time() >= deadline:
            break
        catch_all = False
        for o in by_domain[dom]:
            if o.get("done"):
                continue                           # already verified over SMTP before the domain stopped
            if catch_all:
                record(dom, o, "catch_all (GetProspect)", "", "")
                continue
            hit = ""
            for e in o["guesses"]:
                if not can(u, "getprospect", "verify"):
                    break
                try:
                    st = gp_verify(e)
                except (requests.RequestException, ValueError):
                    st = "error"
                u[("getprospect", "verify")] += 1
                if st == "valid":
                    hit = e
                    break
                if st == "accept_all":
                    catch_all = True
                    break
            if hit:
                stats["verified_getprospect"] += 1
                record(dom, o, "verified (GetProspect)", hit, "verified (GetProspect)")
            else:
                record(dom, o, "catch_all (GetProspect)" if catch_all else "unknown", "", "")
                stats["owners_catch_all_gp" if catch_all else "owners_unknown"] += 1
        if not can(u, "getprospect", "verify"):
            print("GetProspect verify credits used up", flush=True)
            break
    fo.close()
    fl.close()
    print("finished:", dict(stats), f"owners considered: {n_owners}", flush=True)


if __name__ == "__main__":
    main()

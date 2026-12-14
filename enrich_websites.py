"""
enrich_websites.py - company waterfall step 2: crawl each company's own website.

Visits homepage + up to 2 contact/about/team pages per site and extracts:
  company LinkedIn, owner LinkedIn (linkedin.com/in on the site), emails, Facebook/Instagram,
  owner/founder name + title (schema.org JSON-LD first, then "Founder: X" style text).

Polite: robots.txt respected, 1 site at a time per domain, 20 sites in parallel, 12 s timeouts.
Resumable: rows already in data/enrichment.csv are skipped.

Usage:
  python enrich_websites.py            # all rows with a website
  python enrich_websites.py --limit 200 --tier A
"""
import argparse
import asyncio
import csv
import json
import re
import sys
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parent))
from common import classify_link, domain_of
from settings import free_ram_gb

csv.field_size_limit(10_000_000)
from settings import DATA, MASTER  # area + data folder: config/areas/*.yaml
OUT = DATA / "enrichment.csv"
FIELDS = ["place_key", "linkedin", "owner_linkedin", "owner_name", "owner_title", "emails_site",
          "facebook", "instagram", "site_status", "pages_crawled"]

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
EMAIL_RX = re.compile(r"[A-Za-z0-9._%+\-]+(?:@|\s?\[at\]\s?|\s?\(at\)\s?)[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
BAD_EMAIL = re.compile(r"\.(png|jpe?g|gif|webp|svg|css|js)$|@(sentry|example|domain|email|yourdomain|wixpress)\.|"
                       r"^(name|user|your|email)@", re.I)
CONTACT_HINT = re.compile(r"contact|about|team|our-?doctors|founder|management|leadership|who-we-are|"
                          r"اتصل|من-نحن|تواصل|فريق", re.I)
# title words: whole words only, case-insensitive ("Partnership" must not match "Partner")
TITLE_WORDS = (r"(?i:\b(?:co-?founder|founder|owner|ceo|chief executive officer|chief executive|"
               r"managing director|general manager|medical director|chairman|managing partner)\b|"
               r"المؤسس|مؤسس|المالك|المدير العام|رئيس مجلس الإدارة)")
# names: case-SENSITIVE capitalised words (or Arabic), 2-4 words, optional Dr./Eng. prefix
NAME = (r"((?:(?:Dr|Eng|Prof)\.?\s+|د\.\s*)?(?:[A-Z][a-z'\-]+|[\u0600-\u06FF]{2,})"
        r"(?:\s+(?:[A-Z][a-z'\-]+|El|Al|Abdel|[\u0600-\u06FF]{2,})){1,3})")
OWNER_BEFORE = re.compile(NAME + r"\s*[,\-–|:]\s*(?:(?i:the|our)\s+)?(" + TITLE_WORDS + r")")
OWNER_AFTER = re.compile(r"(" + TITLE_WORDS + r")\s*(?:&\s*\w+\s*)?[:\-–,]\s*" + NAME)
NOT_NAMES = re.compile(r"^(our|the|and|with|for|about|contact|team|clinic|center|company|group|home|"
                       r"read more|learn more|meet|welcome)\b", re.I)


def norm_email(e: str) -> str:
    e = re.sub(r"\s?[\[(]at[\])]\s?", "@", e, flags=re.I).lower().strip(".")
    return "" if BAD_EMAIL.search(e) else e


def owner_from_jsonld(soup) -> tuple[str, str]:
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        for node in data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []:
            if not isinstance(node, dict):
                continue
            for k in ("founder", "founders", "employee", "member"):
                v = node.get(k)
                for p in (v if isinstance(v, list) else [v]):
                    if isinstance(p, dict) and isinstance(p.get("name"), str) and p["name"].strip():
                        t = p.get("jobTitle") or k
                        if isinstance(t, list):
                            t = next((x for x in t if isinstance(x, str)), k)
                        return p["name"].strip(), (t if isinstance(t, str) else k).strip()
    return "", ""


def owner_from_text(text: str) -> tuple[str, str]:
    for rx, name_grp, title_grp in ((OWNER_AFTER, 2, 1), (OWNER_BEFORE, 1, 2)):
        for m in rx.finditer(text):
            name = m.group(name_grp).strip()
            if NOT_NAMES.match(name) or len(name) < 5 or len(name.split()) > 5:
                continue
            t = m.group(title_grp).strip()
            return name, ("CEO" if t.lower() == "ceo" else t.title())
    return "", ""


def extract(html: str, base: str, out: dict) -> list[str]:
    soup = BeautifulSoup(html, "lxml")
    next_pages = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith("mailto:"):
            e = norm_email(href[7:].split("?")[0])
            if e:
                out["emails"].add(e)
            continue
        url = urljoin(base, href)
        if "linkedin.com/company/" in url or "linkedin.com/school/" in url:
            out["linkedin"] = out["linkedin"] or url.split("?")[0]
        elif "linkedin.com/in/" in url:
            out["owner_linkedin"] = out["owner_linkedin"] or url.split("?")[0]
        else:
            kind, clean = classify_link(url)
            if kind in ("facebook", "instagram") and not out[kind]:
                out[kind] = clean
            elif domain_of(url) == domain_of(base) and CONTACT_HINT.search(href + " " + a.get_text(" ")):
                next_pages.append(url.split("#")[0])
    text = soup.get_text(" ", strip=True)
    for e in EMAIL_RX.findall(text):
        e = norm_email(e)
        if e:
            out["emails"].add(e)
    if not out["owner_name"]:
        out["owner_name"], out["owner_title"] = owner_from_jsonld(soup)
    if not out["owner_name"]:
        out["owner_name"], out["owner_title"] = owner_from_text(text[:20000])
    return next_pages


async def robots_ok(client, url) -> bool:
    p = urlparse(url)
    rp = RobotFileParser()
    try:
        r = await client.get(f"{p.scheme}://{p.netloc}/robots.txt", timeout=8)
        if r.status_code >= 400:
            return True
        rp.parse(r.text.splitlines())
        return rp.can_fetch(UA, url)
    except httpx.HTTPError:
        return True


async def crawl(client, row) -> dict:
    out = {"linkedin": "", "owner_linkedin": "", "owner_name": "", "owner_title": "", "emails": set(),
           "facebook": "", "instagram": "", "site_status": "", "pages": 0}
    url = row["Company Website"]
    if not await robots_ok(client, url):
        out["site_status"] = "robots_disallow"
        return out
    queue, seen = [url], set()
    while queue and out["pages"] < 3:
        u = queue.pop(0)
        if u in seen:
            continue
        seen.add(u)
        try:
            r = await client.get(u, timeout=10)
        except httpx.HTTPError as e:
            out["site_status"] = out["site_status"] or f"error:{type(e).__name__}"
            continue
        if r.status_code >= 400 or "html" not in r.headers.get("content-type", ""):
            out["site_status"] = out["site_status"] or f"http_{r.status_code}"
            continue
        out["pages"] += 1
        out["site_status"] = "ok"
        nxt = extract(r.text, str(r.url), out)
        queue += [n for n in dict.fromkeys(nxt) if n not in seen][:2 if out["pages"] == 1 else 0]
    return out


SECTOR_ORDER = {"Real Estate": 0, "Big Retail": 1, "Clinics": 2, "Restaurants": 3}


async def main(limit: int | None, tier: str | None, concurrency: int, min_free_gb: float = 2.0,
               max_concurrency: int = 8, fast_above_gb: float = 6.0):
    with open(MASTER, encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["Company Website"]]
    if tier:
        rows = [r for r in rows if r["Tier"] in tier]
    done = set()
    if OUT.exists():
        with open(OUT, encoding="utf-8", newline="") as f:
            done = {r["place_key"] for r in csv.DictReader(f)}
    todo = [r for r in rows if r["Place ID"] not in done]
    todo.sort(key=lambda r: (r["Tier"], SECTOR_ORDER.get(r["Sector"], 9)))  # Tier A RE/retail/clinics first
    todo = todo[:limit]
    print(f"sites to crawl: {len(todo)} (already done: {len(done)})", flush=True)

    new_file = not OUT.exists()
    fh = open(OUT, "a", encoding="utf-8", newline="")
    w = csv.DictWriter(fh, fieldnames=FIELDS)
    if new_file:
        w.writeheader()
    max_concurrency = max(max_concurrency, concurrency)
    sem = asyncio.Semaphore(max_concurrency)
    active = [0]
    stats = {"done": 0, "linkedin": 0, "owner": 0, "emails": 0}

    async with httpx.AsyncClient(headers={"User-Agent": UA}, follow_redirects=True, verify=False,
                                 limits=httpx.Limits(max_connections=max_concurrency * 2)) as client:
        async def one(row):
            async with sem:
                while True:  # adaptive: pause on low RAM; max workers only with spare RAM
                    free = free_ram_gb()
                    allowed = max_concurrency if free >= fast_above_gb else concurrency
                    if free >= min_free_gb and active[0] < allowed:
                        break
                    await asyncio.sleep(30 if free < min_free_gb else 3)
                active[0] += 1
                try:
                    o = await crawl(client, row)
                except Exception as e:  # never let one site kill the run
                    o = {"linkedin": "", "owner_linkedin": "", "owner_name": "", "owner_title": "",
                         "emails": set(), "facebook": "", "instagram": "", "site_status": f"crash:{type(e).__name__}", "pages": 0}
                finally:
                    active[0] -= 1
            w.writerow({"place_key": row["Place ID"], "linkedin": o["linkedin"],
                        "owner_linkedin": o["owner_linkedin"], "owner_name": o["owner_name"],
                        "owner_title": o["owner_title"], "emails_site": ";".join(sorted(o["emails"])),
                        "facebook": o["facebook"], "instagram": o["instagram"],
                        "site_status": o["site_status"], "pages_crawled": o["pages"]})
            stats["done"] += 1
            stats["linkedin"] += bool(o["linkedin"])
            stats["owner"] += bool(o["owner_name"])
            stats["emails"] += bool(o["emails"])
            fh.flush()  # every row: a crash loses at most the sites in flight
            if stats["done"] % 100 == 0:
                print(f"  {stats}", flush=True)

        await asyncio.gather(*(one(r) for r in todo))
    fh.close()
    print(f"finished: {stats}")


if __name__ == "__main__":
    import warnings
    warnings.filterwarnings("ignore")
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int)
    ap.add_argument("--tier", help="e.g. A or AB")
    ap.add_argument("--concurrency", type=int, default=4, help="sites in parallel (keep low on this PC)")
    ap.add_argument("--min-free-gb", type=float, default=2.0, help="pause while free RAM is below this")
    ap.add_argument("--max-concurrency", type=int, default=8, help="workers when free RAM >= --fast-above-gb")
    ap.add_argument("--fast-above-gb", type=float, default=6.0)
    a = ap.parse_args()
    asyncio.run(main(a.limit, a.tier, a.concurrency, a.min_free_gb, a.max_concurrency, a.fast_above_gb))

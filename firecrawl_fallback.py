"""
firecrawl_fallback.py - re-fetch sites that failed the plain crawler, through Firecrawl.

Targets: Tier A, Real Estate / Big Retail / Clinics, whose enrichment.csv status is a fetch
failure (timeouts, 403 bot walls, 5xx). Never robots_disallow (we respect robots.txt) and
never 404s. Homepage + at most 1 contact/about page = max 2 credits per site.

Budget: --cap total Firecrawl scrapes ever (counted in data/credits_log.csv), default 950.
Loops: every --every minutes it picks up newly failed sites until --hours or the cap.
Output: data/enrichment_fc.csv (same columns as enrichment.csv); build_master overlays it.

Usage: python firecrawl_fallback.py [--cap 950] [--hours 10] [--every 20]
"""
import argparse
import csv
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from enrich_websites import FIELDS, extract
from lookup_search import CREDITS, log_credit
from run_maps import free_ram_gb

csv.field_size_limit(10_000_000)
from settings import DATA, MASTER  # area + data folder: config/areas/*.yaml
ENRICH = DATA / "enrichment.csv"
OUT = DATA / "enrichment_fc.csv"
SECTORS = {"Real Estate", "Big Retail", "Clinics"}
FC = shutil.which("firecrawl") or "firecrawl"


def used() -> int:
    if not CREDITS.exists():
        return 0
    with open(CREDITS, encoding="utf-8", newline="") as f:
        # Firecrawl bills successful scrapes only; rate-limited / DNS-failed attempts cost nothing
        return sum(1 for r in csv.DictReader(f) if r["provider"] == "firecrawl" and r["result"] == "ok")


def failed_fetch(status: str) -> bool:
    return status.startswith("error") or status in ("http_403", "http_429", "http_200") or \
        status.startswith("http_5") or status.startswith("crash")


def scrape(url: str) -> str:
    for attempt in range(6):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "page.html"
            r = subprocess.run([FC, "scrape", url, "--format", "rawHtml", "-o", str(out)],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                               shell=FC.lower().endswith((".cmd", ".bat")))
            err = (r.stderr or r.stdout or "")
            if not out.exists() and "rate limit" in err.lower():
                time.sleep(60 * (attempt + 1))      # free plan: wait for the window to reset, retry
                continue
            log_credit("firecrawl", "scrape", url, "ok" if out.exists() else err.strip()[:60])
            time.sleep(7)                            # stay under the free plan's per-minute limit
            return out.read_text(encoding="utf-8", errors="replace") if out.exists() else ""
    log_credit("firecrawl", "scrape", url, "rate_limited_gave_up")
    return ""


def site(row: dict, budget: list) -> dict:
    out = {"linkedin": "", "owner_linkedin": "", "owner_name": "", "owner_title": "", "emails": set(),
           "facebook": "", "instagram": "", "site_status": "fc_failed", "pages": 0}
    queue = [row["Company Website"]]
    while queue and out["pages"] < 2 and budget[0] > 0:
        u = queue.pop(0)
        budget[0] -= 1
        try:
            html = scrape(u)
        except (subprocess.TimeoutExpired, OSError):
            continue
        if not html:
            continue
        out["pages"] += 1
        out["site_status"] = "fc_ok"
        nxt = extract(html, u, out)
        if out["pages"] == 1:
            queue += list(dict.fromkeys(nxt))[:1]
    return out


def one_round(cap: int) -> int:
    with open(MASTER, encoding="utf-8-sig", newline="") as f:
        master = {r["Place ID"]: r for r in csv.DictReader(f)
                  if r["Tier"] == "A" and r["Sector"] in SECTORS and r["Company Website"]}
    with open(ENRICH, encoding="utf-8", newline="") as f:
        failed = [r["place_key"] for r in csv.DictReader(f) if failed_fetch(r["site_status"])]
    done = set()
    if OUT.exists():
        with open(OUT, encoding="utf-8", newline="") as f:
            done = {r["place_key"] for r in csv.DictReader(f)}
    todo = [master[k] for k in dict.fromkeys(failed) if k in master and k not in done]
    budget = [cap - used()]
    print(time.strftime("%H:%M"), f"failed Tier A sites to retry: {len(todo)}; Firecrawl budget left: {budget[0]}", flush=True)
    if not todo or budget[0] <= 0:
        return budget[0]
    new = not OUT.exists()
    fh = open(OUT, "a", encoding="utf-8", newline="")
    w = csv.DictWriter(fh, fieldnames=FIELDS)
    if new:
        w.writeheader()
    hits = 0

    def work(row):
        while free_ram_gb() < 2.0:
            time.sleep(30)
        return row, site(row, budget)

    with ThreadPoolExecutor(max_workers=1) as ex:  # one at a time: the free plan rate-limits per minute
        for row, o in ex.map(work, todo):
            if budget[0] < 0:
                break
            w.writerow({"place_key": row["Place ID"], "linkedin": o["linkedin"], "owner_linkedin": o["owner_linkedin"],
                        "owner_name": o["owner_name"], "owner_title": o["owner_title"],
                        "emails_site": ";".join(sorted(o["emails"])), "facebook": o["facebook"],
                        "instagram": o["instagram"], "site_status": o["site_status"], "pages_crawled": o["pages"]})
            fh.flush()
            hits += o["site_status"] == "fc_ok"
            if budget[0] <= 0:
                break
    fh.close()
    print(time.strftime("%H:%M"), f"round done: {hits}/{len(todo)} loaded; Firecrawl used total {used()}", flush=True)
    return cap - used()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cap", type=int, default=950)
    ap.add_argument("--hours", type=float, default=10)
    ap.add_argument("--every", type=float, default=20)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--limit", type=int, help="test: only this many credits this run")
    a = ap.parse_args()
    cap = min(a.cap, used() + a.limit) if a.limit else a.cap
    end = time.time() + a.hours * 3600
    while time.time() < end:
        left = one_round(cap)
        if left <= 0 or a.once:
            break
        time.sleep(a.every * 60)
    print("firecrawl fallback stopped; total Firecrawl scrapes logged:", used())


if __name__ == "__main__":
    main()

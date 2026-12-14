"""
c4a_fallback.py - re-fetch sites the plain crawler (and Firecrawl) couldn't read, with Crawl4AI.

Crawl4AI runs a local headless Chromium (free). Targets: master rows with a website whose
enrichment.csv status is a fetch failure (timeouts, 403, 5xx, JS-only/empty 200) or whose
Firecrawl re-fetch failed. Never robots_disallow / 404. Plain browser only: no stealth or
anti-bot modes, and robots.txt is checked. Homepage + at most 1 contact/about page.

RAM: at most --pages concurrent pages (default 2); new pages wait while free RAM < 2 GB; if free
RAM falls under 1.2 GB the run stops at once (resumable). --stop-at ends it on time.
Output: data/enrichment_c4a.csv (same columns as enrichment.csv); build_master overlays c4a_ok rows.

Usage: python c4a_fallback.py [--pages 2] [--stop-at "2026-12-11 06:30"] [--limit N]
"""
import argparse
import asyncio
import csv
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from enrich_websites import FIELDS, extract
from firecrawl_fallback import failed_fetch
from run_maps import free_ram_gb

csv.field_size_limit(10_000_000)
from settings import DATA, MASTER  # area + data folder: config/areas/*.yaml
OUT = DATA / "enrichment_c4a.csv"
SECTOR_ORDER = {"Real Estate": 0, "Big Retail": 1, "Clinics": 2, "Restaurants": 3}


def targets() -> list[dict]:
    with open(MASTER, encoding="utf-8-sig", newline="") as f:
        master = {r["Place ID"]: r for r in csv.DictReader(f) if r["Company Website"]}
    bad = {}
    with open(DATA / "enrichment.csv", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if failed_fetch(r["site_status"]):
                bad[r["place_key"]] = 1
    fc = DATA / "enrichment_fc.csv"
    if fc.exists():
        with open(fc, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                if r["site_status"] == "fc_ok":
                    bad.pop(r["place_key"], None)      # Firecrawl already read it
                elif r["site_status"] == "fc_failed":
                    bad[r["place_key"]] = 1
    done = set()
    if OUT.exists():
        with open(OUT, encoding="utf-8", newline="") as f:
            done = {r["place_key"] for r in csv.DictReader(f)}
    todo = [master[k] for k in bad if k in master and k not in done]
    todo.sort(key=lambda r: (r["Tier"], SECTOR_ORDER.get(r["Sector"], 9)))
    return todo


async def run(a):
    from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig

    todo = targets()
    if a.limit:
        todo = todo[:a.limit]
    print(time.strftime("%H:%M"), f"sites to try: {len(todo)}", flush=True)
    deadline = time.mktime(time.strptime(a.stop_at, "%Y-%m-%d %H:%M")) if a.stop_at else 0
    bcfg = BrowserConfig(headless=True, verbose=False, text_mode=True)
    rcfg = CrawlerRunConfig(cache_mode=CacheMode.BYPASS, page_timeout=20000, check_robots_txt=True,
                            verbose=False)
    new = not OUT.exists()
    fh = open(OUT, "a", encoding="utf-8", newline="")
    w = csv.DictWriter(fh, fieldnames=FIELDS)
    if new:
        w.writeheader()
    stats = {"tried": 0, "ok": 0, "emails": 0, "linkedin": 0, "owner": 0}
    sem = asyncio.Semaphore(a.pages)
    stop = asyncio.Event()

    async def fetch(crawler, url):
        r = await crawler.arun(url=url, config=rcfg)
        return (r.html or "") if r and r.success else ""

    async def one(crawler, row):
        async with sem:
            while free_ram_gb() < 2.0 and not stop.is_set():
                await asyncio.sleep(30)
            if stop.is_set() or (deadline and time.time() >= deadline):
                stop.set()
                return
            out = {"linkedin": "", "owner_linkedin": "", "owner_name": "", "owner_title": "", "emails": set(),
                   "facebook": "", "instagram": "", "site_status": "c4a_failed", "pages": 0}
            queue = [row["Company Website"]]
            while queue and out["pages"] < 2:
                u = queue.pop(0)
                try:
                    html = await asyncio.wait_for(fetch(crawler, u), timeout=40)
                except Exception:
                    html = ""
                if not html:
                    continue
                out["pages"] += 1
                out["site_status"] = "c4a_ok"
                try:
                    nxt = extract(html, u, out)
                except Exception:
                    nxt = []
                if out["pages"] == 1:
                    queue += list(dict.fromkeys(nxt))[:1]
            w.writerow({"place_key": row["Place ID"], "linkedin": out["linkedin"],
                        "owner_linkedin": out["owner_linkedin"], "owner_name": out["owner_name"],
                        "owner_title": out["owner_title"], "emails_site": ";".join(sorted(out["emails"])),
                        "facebook": out["facebook"], "instagram": out["instagram"],
                        "site_status": out["site_status"], "pages_crawled": out["pages"]})
            fh.flush()
            stats["tried"] += 1
            stats["ok"] += out["site_status"] == "c4a_ok"
            stats["emails"] += bool(out["emails"])
            stats["linkedin"] += bool(out["linkedin"])
            stats["owner"] += bool(out["owner_name"])
            if stats["tried"] % 50 == 0:
                print(time.strftime("%H:%M"), stats, flush=True)

    async def guard():
        while not stop.is_set():
            if free_ram_gb() < 1.2:
                print(time.strftime("%H:%M"), f"free RAM {free_ram_gb():.1f} GB < 1.2 GB - stopping (resumable)",
                      flush=True)
                stop.set()
                os_exit()
            if deadline and time.time() >= deadline:
                stop.set()
            await asyncio.sleep(5)

    async with AsyncWebCrawler(config=bcfg) as crawler:
        g = asyncio.create_task(guard())
        for i in range(0, len(todo), 20):          # small waves keep the task list short
            if stop.is_set():
                break
            await asyncio.gather(*(one(crawler, r) for r in todo[i:i + 20]))
        stop.set()
        g.cancel()
    fh.close()
    print(time.strftime("%H:%M"), "finished:", stats, flush=True)


def os_exit():
    # hard stop on low RAM: the browser processes are children of this one and go with it
    import os
    from settings import kill_tree
    kill_tree(os.getpid())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=2)
    ap.add_argument("--stop-at", default="")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    asyncio.run(run(a))


if __name__ == "__main__":
    main()

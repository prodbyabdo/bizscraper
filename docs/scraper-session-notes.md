# bizscraper: session hand-over notes

These notes are about the Cairo + Giza business-leads pipeline. It covers four sectors: real estate, clinics, restaurants and big retail.

- The notes come from the overnight run of 10–11 Dec 2026. See `morning_report_2026-12-11.md` for that night's numbers.
- They contain no API keys and no personal contact data. Keys live in `.env`, which is gitignored; read them through `keys.key()` and check only that they are present and how long they are.

## Pipeline at a glance

1. Sources each produce a raw place list in `data/`: Google Maps, Overture, Foursquare and EgyptYello.
2. Enrichment overlays (website crawl, Firecrawl, Crawl4AI, lookups, owner emails) add contacts.
3. `build_master.py` merges and dedupes everything into `data/cairo_giza_businesses.xlsx`, the master.
4. `export_client.py` writes the client file into `data/exports/`. It cleans up, adds district and governorate, dedupes again and adds a Notes sheet.
5. `report_fill.py` prints fill rates and credit use.

Python: `C:\Users\ben.arthur\AppData\Local\Programs\Python\Python313\python.exe`. Use PowerShell only.

## Sources and scripts

### Google Maps

- **`run_maps.py`** wraps the gosom `google-maps-scraper` binary in `bin/`.
  - It works in batches of 10 queries and writes a `.done` marker for each finished batch.
  - With `--passes 2`, a killed batch is retried on the next pass.
  - The run is resumable: re-run the same command and it skips done batches.
  - Results are imported straight into `data/gmaps_places.csv` through `import_gosom`.
- **Query files:** `gosom_queries_p1..p3.txt`, and `data/raw/run_p4.txt` (made by `make_p4.py`).
- **Status of p4:**
  - Batches 1–128 of 163 were attempted.
  - Batches 129–163, plus about half the batches from 49 onward (killed by the RAM guard), are not done.
  - `gmaps_places.csv` holds about 30,300 places.
- **Flags used:** `--c 1 --c-max 2 --fast-above-gb 8 --min-free-gb 3 --kill-below-gb 1.2 --passes 2 --stop-at "<datetime>"`. The run uses 2 tabs only when at least 8 GB is free.

### Overture

- **`seed_overture.py`** provides the baseline places. In the final build, about 35k Overture places were new to the master.

### Foursquare OS Places

- **`fsq_iceberg_pull.py`** pulls from the Foursquare portal's Iceberg catalog with DuckDB 2.0.1 (httpfs and iceberg extensions).
  - The token is `FSQ_PORTAL_TOKEN`, and the script masks it in error messages.
  - It filters to `country='EG'`, the Cairo/Giza bounding box, `date_closed IS NULL`, and no `closed`, `doesnt_exist`, `delete` or `duplicate` flags.
  - It writes `data/raw/fsq_cairo_giza.parquet`. The 2024 mirror is kept as a backup in `fsq_cairo_giza_2024.parquet`.
  - The last pull got 69,236 places, refreshed to 2026-11-17, in about 15 s.
- **DuckDB quirk:** DuckDB 2.0 rejects the `->` lambda syntax. Use `list_has_any` or `list_intersect` instead.
- **`seed_fsq.py`** turns the parquet into `fsq_places.csv` for our sectors, about 27k places. It labels the source by the parquet's newest `date_refreshed`.

### EgyptYello

- **`yello_scrape.py`** crawls the EgyptYello directory. The crawl is finished: 12,784 listings in `data/yello_places.csv`, which gave 12,137 new places.
- **Quirk:** pages carry a passive Cloudflare script. That is not a challenge, so the block check only fires on 403/429/503 or on a real challenge marker.
- **Retries:** 4 attempts with a 45 s timeout, and backoff on timeouts, 5xx and HTTP 520–526 (525 was seen).
- **Delay:** 10 s between pages.

### Website crawl

- **`enrich_websites.py`** fetches a company's homepage and one more page, and writes `enrichment.csv`. It extracts emails, the company LinkedIn, owner names (from JSON-LD and text patterns), Facebook and Instagram. It respects robots.txt.
  - It is incremental: all 25,649 known websites have been crawled.
- **Fix, 11 Dec:** a JSON-LD `jobTitle` or name can be a list, and that crashed `owner_from_jsonld`. It is fixed.
- **`firecrawl_fallback.py`** used Firecrawl on sites the crawler couldn't reach. It used 856 credits and wrote `enrichment_fc.csv`.
- **`c4a_fallback.py`** uses Crawl4AI, a local headless browser, on blocked sites. It writes `enrichment_c4a.csv`, and only rows with `site_status=c4a_ok` are used.
  - About 2,100 of 6,746 sites have been tried. The rest resume on the next run.
  - Rules: never run it at the same time as Maps, crawl at most 2 pages per site, and pause below 2 GB free RAM.
  - Each page's extraction is wrapped in try/except, so one bad site no longer kills the run.

### Lookups and owner emails

- **`lookup_search.py`** runs Serper searches for owner names and LinkedIn URLs, with LinkedIn URLs taken from search results only. **`phone_lookup.py`** and **`places_fill.py`** are lookup helpers; Geoapify fills gaps.
- **`owner_emails.py`** is the finder waterfall: GetProspect, Hunter, Prospeo, then VoilaNorbert.
  - VoilaNorbert uses API version 2018-01-08 with Basic auth and charges only for found results.
- **`guess_emails.py`** guesses owner emails from patterns, and **only verified results are written**, to `data/owner_emails.csv`.
  - Candidates come from a pattern learned from the domain's known staff emails, otherwise first.last, first or flast. At most 3 guesses per owner.
  - Domains are worked in order: pattern-known domains first, then real estate, big retail, clinics, restaurants.
  - SMTP checks: a random-address catch-all test first, at most one RCPT per domain every 20 s, and a domain stops on any 4xx or block reply. The HELO is `verifier.local` and MAIL FROM is null.
  - Backup verifier: GetProspect, on no-answer domains only and never on catch-alls. Use `--gp-only` to skip SMTP.
  - Labels: `verified (mail server)` and `verified (GetProspect)`.
- **`watch_rebuild.py`** rebuilds the master every N minutes, running `build_master.py` as a subprocess so memory is given back.
  - It defers while `google-maps-scraper` is running and RAM is low (`--defer-below-gb`, `--max-defer`).
  - Use `--defer-below-gb 99` to never rebuild during a Maps batch.

### Export rules (`export_client.py`)

- **Column order:** Company Name, Sector, Company Email, Company Phone, Company Address, Facebook; then the rest by fill rate, descending; Owner Phone last.
- **Removed columns:** Owner Email Status, Company Email Status, Completeness %, Record ID, Owner Name Basis.
- **Owner LinkedIn hosts:** only `www`, `eg`, `ae`, `sa`, `kw`, `qa`, `bh`, `om` and `jo` are kept. Other country hosts are cleared, together with the name and email that came from that match.
- **Mismatches:** an owner LinkedIn whose name doesn't match the owner name is removed.
- **Dedupe:** same name + same district + a shared phone or website.
- **Notes sheet:** gives each column's fill % and why it is empty.
- **Overwrite guard:** `SENT` lists every export that has been delivered (up to 12-10_v4), and the script refuses to overwrite them. Also never overwrite `12-10_v3_final`, which is the parent session's copy. Always write a new file name.
- **Latest export:** `Cairo_Giza_Business_Leads_2026-12-11.xlsx`, 88,467 rows. Add it to `SENT` if it was delivered.

## Do-not-scrape list

| Site | Why skipped | Status now |
|---|---|---|
| Talabat, Elmenus, Vezeeta | Aggregator and platform terms (they forbid scraping), plus the personal data they hold (doctors, under PDPL) | The parent session reports that the user has since lifted this for these three. I didn't hear that from the user myself, so confirm it with the user and keep to robots.txt and rate limits. |
| yellowpages.com.eg | Cloudflare 403 bot challenge | Still skipped. Never bypass bot detection or CAPTCHAs. |
| LinkedIn | No login and no page fetching. Use only URLs found in search results. Never follow Google `/aclk` ad links. | Still in force |
| Any site with a CAPTCHA, login wall or bot challenge | Policy | Skip it |

Also: create no accounts, accept no terms, and send no credentials to guessed endpoints. Egypt's PDPL 151/2020 applies. `data/`, `*.xlsx`, `.env` and `bin/` must stay gitignored.

## Credits used, and what's left (as of 11 Dec 06:47)

| Service | Used | Left / note |
|---|---|---|
| Serper | 1,954 searches | Check the dashboard |
| Firecrawl | 856 scrapes | Check the dashboard |
| GetProspect | 47 finds, 1,198 verifies | Verify quota used up (1,200) |
| Hunter | 47 finds, 3 verifies | Used up |
| Prospeo | 95 finds | Used up |
| VoilaNorbert | 140 lookups, 48 credits charged | 2 credits left |
| Geoapify | 17 requests | Free tier, plenty left |
| Foursquare | API: 1 test call. Portal: 1 Iceberg pull | Portal shows no meter |
| SMTP RCPT | 27 | Not usable from this PC (see below) |

`data/credits_log.csv` is the source of truth, and `report_fill.py` prints it.

## SMTP verification: the Spamhaus finding

- This PC's public IP is on the **Spamhaus PBL**: zen.spamhaus.org returned 127.0.0.11. It is not on Barracuda or SpamCop.
- Port 25 is open, but mail servers answered RCPT checks with block replies. Seen on 4 domains, and that tripped the job's 3-blocked-domains stop.
- **Direct SMTP verification from this machine isn't viable.** To check the 369 owners still unknown, the options are:
  - a VPS with a clean IP and PTR record, running `guess_emails.py`, or
  - a paid verifier.
- Never present an unverified guess as verified.

**Owner-email guessing status:**
- 469 of 753 candidate owners tried; 50 owners verified, on 102 rows.
- 40 owners are on catch-all domains; 369 are unknown; 284 were never tried because the verify quota ran out.

## RAM-guard lessons

- **The machine:** 15.7 GB of RAM, and the user's Chrome often holds about 7 GB. Never kill the user's Chrome; stop only the processes you started.
- **Maps batches:** each gosom batch takes about 4 GB of free RAM.
  - Keep `--min-free-gb 3` before a batch, and kill below 1.2 GB mid-batch.
  - About half of the late p4 batches were killed. They are retried on the next pass or the next run.
- **Rebuilds:** don't rebuild the master in-process during a Maps run. The old watcher held about 1.1 GB.
  - Run `build_master.py` as a subprocess, and defer it while a Maps batch is running.
- **One heavy job at a time:** Crawl4AI and Maps must never run together.
- **Leftover processes:** check for orphaned `google-maps-scraper.exe` and Chromium processes after a kill.

## What a fresh session needs to know

1. **Resume Maps p4:** re-run `run_maps.py` with the same `--queries data/raw/run_p4.txt` and flags. Done batches are skipped. It goes best with Chrome closed.
2. **Resume Crawl4AI:** run `c4a_fallback.py --pages 2 --stop-at "<datetime>"` after Maps is finished. About 4,660 blocked sites are left.
3. **Before an export:** rebuild the master (`build_master.py`), then run `export_client.py --out data/exports/<new name>.xlsx --before <previous export>`.
4. **Open question:** the user hasn't decided about 9 VoilaNorbert emails labelled `unverified (score 80)`. They are currently kept, with that label.
5. **Unverified owner emails:** the master has about 800 owner emails labelled `unverified`. They were found on company websites and are not guesses.
6. **Pip conflicts:** pyee 14 vs pyppeteer, and websockets 10.4. Nothing broke because of them, but be careful with upgrades.
7. **Long waits:** foreground `Start-Sleep` is blocked in this environment, so run long waits as background tasks.

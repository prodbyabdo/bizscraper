# History and decisions

## Timeline
- **9 Dec:** Built from scratch: Overture, Google Maps (gosom), website crawler and Serper search.
  Produced 41,571 businesses.
- **10 Dec, 00:04:** First email to Grant, Joseph and Ian with `..._2026-12-09.xlsx` (41,571 rows).
- **10 Dec, day:**
  - Cleanup: dedupe, removed owner LinkedIns that matched same-named companies abroad, dropped
    verification columns, reordered columns.
  - Added Foursquare OS Places (portal token, Iceberg via DuckDB) and the EgyptYello directory.
- **10 Dec, 19:28:** Second email to Chris, Grant, Ian and Joseph with v4 (76,286 rows).
- **10–11 Dec, overnight:**
  - EgyptYello finished, about 12,100 new places.
  - Google Maps p4 reached batch 128 of 163. It was memory-limited because Chrome held about 7 GB.
  - The website crawler covered all 25,649 sites.
  - Crawl4AI re-fetched 2,083 sites that had blocked the crawler.
  - VoilaNorbert found 59 owner emails.
  - Email guessing verified 50 owners.
  - Exports v5 to v10 were interim files.
- **11 Dec, 06:47:** Final `..._2026-12-11.xlsx` (88,467 rows). Verified: no duplicates, column
  order correct.
- **11 Dec:**
  - Moved bizscraper out of EventScraper to `Desktop\bizscraper`.
  - Studied 25 GitHub repos (in `D:\scraper-study`).
  - Built Phase 1: `run.py`, area settings and Docker.
  - Sent the third email (88,467 file).
- **11–14 Dec:**
  - Google Maps phone search in Docker: 230 of 1,314 batches done.
  - Installed WSL and Docker. C: was full, so Docker and WSL were moved to D:.

## Files sent to the client (never overwrite)
| File | Rows | Sent |
|---|---|---|
| `Cairo_Giza_Business_Leads_2026-12-09.xlsx` | 41,571 | 10 Dec, 00:04 |
| `Cairo_Giza_Business_Leads_2026-12-10_v4.xlsx` | 76,286 | 10 Dec, 19:28 |
| `Cairo_Giza_Business_Leads_2026-12-11.xlsx` | 88,467 | 11 Dec |

All files in `data/exports/` are kept, including the interim v2–v10 files.

## Decisions
- **LinkedIn:** no dummy or fake accounts. Use public search (no login), or the team's real
  accounts at about 100 lookups per account per day, optionally with a Sales Navigator trial.
- **Emails:** only verified ones go in the file. Guessing an email and then verifying it is fine.
  SMTP checks from the laptop fail because the home IP is on the Spamhaus PBL blocklist, so they
  need a server with port 25 open.
- **Owner phone:** no free source exists. The "likely owner phone" column (the company mobile
  repeated) was rejected by the user and removed.
- **Columns:** Company Name, Sector, Company Email, Company Phone, Company Address and Facebook come
  first. The rest follow by how full they are, with Owner Phone last. No verification or status
  columns.
- **Do not use:** Apollo (Grant said no), and paid tools without asking.
- **Allowed sources:** Talabat, Elmenus and Vezeeta. The user lifted the earlier do-not-scrape list.
- **Skipped:** yellowpages.com.eg, because Cloudflare blocked it (403). It's worth retrying through
  its phone endpoint.

## Services (free or trial) and their state
- **Free:**
  - Overture Maps, Foursquare OS Places, EgyptYello, Google Maps (gosom), our own crawler and
    Crawl4AI.
  - Geoapify free tier: 3,000 credits a day.
- **Trial or free tier, now used up:**
  - Firecrawl: 856 credits billed.
  - Serper: about 2,000 searches.
  - Hunter, Prospeo, GetProspect (including its verifier) and VoilaNorbert.
- **Keys in `.env` that still have free quota:** Google CSE, Brave, Exa, Tavily, TomTom, HERE,
  Tomba, Skrapp, Anymailfinder, ZeroBounce, Emailable and Clearout. Check with `check_keys.py`.
- **Credit log:** every paid or trial call is recorded in `data/credits_log.csv`.

## Email format (client updates to Grant)
Start with "Hi Grant," and then "Regarding the data scraping, here is …". Keep it short, with
these sections: **What's done** (rows, sector counts, governorates, fill counts in a nested
list), **Why some columns grew little**, **Plan from here**. Mention the trials signed up for.
Don't mention the EventScraper project. Attach the latest export.

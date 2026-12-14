# Morning report: overnight run, 10–11 Dec 2026

**Final file:** `bizscraper/data/exports/Cairo_Giza_Business_Leads_2026-12-11.xlsx`, written at 06:47.
- 88,467 rows: **+12,181 vs v4** (76,286).
- No existing export was overwritten. v3_final is untouched.

## Exports overnight (rows, change vs v4)

| Export | Written | Rows | Change vs v4 |
|---|---|---|---|
| v5 | 20:57 | 81,877 | +5,591 |
| v6 | 22:27 | 85,752 | +9,466 |
| v7 | 23:57 | 85,752 | +9,466 |
| v8 | 01:27 | 86,291 | +10,005 |
| v9 | 02:56 | 86,934 | +10,648 |
| v10 | 04:25 | 87,922 | +11,636 |
| **12-11 (final)** | 06:47 | **88,467** | **+12,181** |

## Fill rates, v4 → final

| Column | v4 | Final |
|---|---|---|
| Company Phone | 52,137 (68.3%) | 63,696 (72.0%) |
| Company Address | 70,899 (92.9%) | 83,078 (93.9%) |
| Company Email | 16,399 (21.5%) | 17,184 (19.4%) |
| Company Website | 19,551 (25.6%) | 20,109 (22.7%) |
| Company LinkedIn | 2,611 (3.4%) | 3,093 (3.5%) |
| Owner Name | 7,215 (9.5%) | 7,468 (8.4%) |
| Owner Email | 767 | 916 |
| Owner LinkedIn | 459 | 471 |
| Owner Phone | 0 | 0 |

Facebook is 47.0% and Instagram 13.0%. The email and website percentages fell, but their counts rose. They fell because most new places (EgyptYello, Maps) come without a website.

## What ran and what it added

- **EgyptYello crawl:** finished at 21:55. It found 12,784 listings, and the master took in 12,137 new places.
  - Fixes on the way: a false Cloudflare block alarm (a passive script, not a challenge), plus retries for timeouts and HTTP 525.
- **Google Maps p4:**
  - Batches 1–128 of 163 were attempted. Batch 129 was cut off by the 05:00 deadline, and batches 130–163 never ran.
  - About half the batches from batch 49 on were killed by the 1.2 GB RAM guard. Chrome was holding about 7 GB of 15.7 GB.
  - `gmaps_places.csv` grew from about 27,600 to 30,297.
  - The killed batches and batches 129–163 are still to do. Re-running the same command resumes them.
- **Website crawler:** ran every 30 minutes, 22 rounds.
  - 3,959 new sites, giving 769 company emails, 418 LinkedIn links and 109 owner names.
  - From 05:40 there were no new sites left: all 25,649 known sites were done.
- **Crawl4AI on blocked sites:** ran 05:00–06:30.
  - 2,083 of 6,746 sites attempted; 459 loaded.
  - Found 272 with a company email, 236 with a LinkedIn link (company or owner) and 12 with an owner name.
  - It crashed once at 05:55: a site's JSON-LD had a list as the job title. I fixed `enrich_websites.py` and `c4a_fallback.py` and it resumed at 05:57.
  - About 4,660 blocked sites were never reached.
- **VoilaNorbert:** used until its credits ran out at 20:50.
  - 140 lookups, 71 found, 59 new owner emails.
  - 48 are "valid (finder-confirmed)" and 11 are "unverified (score 80)". 9 of those 11 are still in the master after cleanup.
- **Owner-email guessing (verified only):**
  - 469 of 753 candidate owners tried, on 435 domains.
  - **50 owners verified, on 102 rows:** 48 by GetProspect, 2 by mail server.
  - 40 owners are on catch-all domains, 369 are unknown (337 domains), 6 were rejected and 4 domains have no MX.
  - 284 owners were never reached, because the GetProspect verify quota ran out.
  - No unverified guess went into the file.
- **Foursquare portal (before v4):** 69,236 places pulled and 2,467 new versus the 2024 data. 588 of the 2024 open places were dropped as closed, flagged or removed.

## Credits used (from `credits_log.csv`)

| Service | Used |
|---|---|
| Serper | 1,954 searches |
| Firecrawl | 856 scrapes |
| GetProspect | 47 finds, 1,198 verifies (the verify quota is used up) |
| VoilaNorbert | 140 lookups; 48 charged credits, 2 left |
| Prospeo | 95 finds |
| Hunter | 47 finds, 3 verifies |
| Geoapify | 17 requests |
| Foursquare API | 1 test |
| SMTP RCPT checks | 27 |
| Foursquare portal | 1 Iceberg pull; no credit meter shown |

## Notes and open items

1. **Mail-server checks can't run from this PC.** Its public IP is on the Spamhaus PBL, so mail servers refused the RCPT checks from it. To verify the 369 unknown owners, the choices are:
   - run the checks from a VPS with a clean IP, or
   - buy credits from a paid verifier.
2. **Maps is limited by Chrome's RAM.** Closing Chrome, or running p4 on another machine, would let it finish the remaining batches with 2 tabs.
3. **Your decision is still needed on the 9 VoilaNorbert "unverified (score 80)" emails.** They are in the file and labelled that way, which is the default I chose. Say if they should be dropped.
4. **Owner-email labels.** The master has 801 other owner emails labelled "unverified". They were found on company websites during the earlier crawls; none are guesses. They were in v4 the same way.
5. **Python packages.** There are pip conflicts (pyee 14 vs pyppeteer; websockets 10.4). Nothing broke because of them.
6. **Sites skipped by rule:** Vezeeta, Elmenus and Talabat; yellowpages.com.eg (Cloudflare 403); LinkedIn pages.
7. **Everything I started has stopped.** The keep-awake ends when this session goes idle.

# Status (last updated 2026-12-14)

## Where things stand
- **Latest client file:** `data/exports/Cairo_Giza_Business_Leads_2026-12-11.xlsx`, written at 06:47.
  - 88,467 businesses: Cairo 59,505, Giza 28,962.
  - By sector: Restaurants 32,629, Clinics 25,322, Big Retail 23,727, Real Estate 6,789.
  - Phone 72%, Address 94%, Email 17,184, Website 20,109, Owner name 7,468, Company LinkedIn 3,093,
    Owner email 916, Owner LinkedIn 471, Owner phone 0.
  - **Sent** to Grant's team on 11 Dec (see `docs/HISTORY.md`).
- **Throwaway:** `data/exports/Cairo_Giza_Business_Leads_2026-12-11_v2.xlsx` is a test export. It
  has a since-removed "Owner Phone (likely)" column, so don't send it.

## New job (14 Dec): companies with bad reviews
- **Scope:** our existing Cairo/Giza data, enriched with Google review data and sorted worst first.
  "Bad" means 3.5★ or lower with 10+ reviews.
- **Done:** `data/exports/Cairo_Giza_Bad_Reviews_2026-12-14_v2.xlsx`, 1,225 companies from ratings we
  already had. Not sent yet.
- **Code:** `review_lookup.py` (rating lookup, star split, % bad, worst 1–2★ review text), the
  `run.py reviews` stage and `export_bad_reviews.py`. `report.py` shows progress and ETA.
  `scripts/pull_results.ps1` pulls status and exports from the server.
- **To run:** on the server, `docker compose run -d --name bizscraper-job worker phones reviews -- ...`
  (see `docs/SERVER_SETUP_PROMPT.md`). Size: ~22k phone + ~46k rating + ~1.3k review-text searches.
  The laptop averaged 17.5 min per 20 searches, which is too slow, so it needs the server.

## Running or paused job: Google Maps phone search
- **What it does:** looks up each master row that has no phone on Google Maps by name and area,
  26,272 searches in all, in this order: Real Estate, Big Retail, Clinics, Restaurants. Code is in
  `phone_lookup.py` and run with `run.py phones`.
- **Progress:**
  - 230 of 1,314 batches done (batches of 20).
  - Stopped on 2026-12-14 so the user can use the laptop.
  - The Docker container `bizscraper-phones` is **stopped**. It resumes from the `.done` markers in
    `data/raw/batches/`.
- **Results so far:**
  - 560 new phones matched from the first ~2,000 searches, about 28%, which is low for corporate
    real-estate names. Restaurants and clinics should match better.
  - Matches are written to `data/phone_lookup.csv`, and `build_master.py` reads them in.
- **Plan:** move this job to the company server (the user has server specs). The prompt for the
  server chat is in `docs/SERVER_SETUP_PROMPT.md`. Don't run it on the laptop and the server at the
  same time.
- **To turn the results into a file:**
  ```
  python phone_lookup.py apply
  python run.py build export
  ```
  On Docker or the server, use: `docker compose run --rm --entrypoint python worker phone_lookup.py apply`,
  then `docker compose run --rm worker build export`.

## Phase 1 (deployable workflow): done
- One command for every stage: `python run.py all | list | <stage> --area <name>`.
- Area settings in `config/areas/*.yaml` (`cairo_giza`, and `alexandria`, tested with 7,382 rows).
- `settings.py`: area, data folder, cross-platform RAM and process helpers.
- `Dockerfile` and `docker-compose.yml`: built and tested. Google Maps runs inside the container.
- Tests: the Cairo master rebuilt byte-for-byte identical, the export matched the 06:47 file, and
  the Maps query files were identical.

## Next steps (agreed or offered, in rough order)
1. **Server:**
   - Push to a **private** GitHub repo. The user was asked and hasn't confirmed yet: ask before
     pushing.
   - Set up the server and move the phone search there.
   - The user wants to see results and update code from the laptop. Plan: VS Code Remote-SSH, plus
     `git pull && docker compose build` on the server.
2. **More phones:**
   - Facebook pages: 6,245 of the missing-phone rows have one. Use a no-login page scraper (see
     `D:\scraper-study\general\SSujitX__facebook-pages-scraper`, MIT licence).
   - Re-crawl websites for 3,077 rows.
   - Geoapify free tier: 3,000 lookups a day.
   - Retry yellowpages.com.eg through its `getPhones/{wishId}` endpoint.
3. **Owner names for clinics:** scrape Vezeeta doctors (about 17,000) and match them to clinic rows.
   Allowed by the user. The scraper repos are in `D:\scraper-study\egypt`.
4. **Owner LinkedIn:** public search with no login. Use the free keys for Google CSE (100/day),
   Brave, Exa and Tavily. Start with the 3,093 companies that have a LinkedIn page. No dummy
   accounts.
5. **Owner emails:** self-hosted Reacher on the server (needs port 25), for 1,913 rows with an
   owner name and a website.
6. **Phases 2–4** in `DEPLOY_PLAN.md`: Postgres, gosom queue mode, doubt-score waterfall, nightly
   schedule.

## Open questions for the user
- Should we push to a private GitHub repo, and under which account?
- Server details: OS, RAM and SSH access.
- There's a 1.5 GB old copy of Docker's disk at `%LOCALAPPDATA%\Docker\wsl\disk\docker_data.vhdx`,
  no longer used. Ask before deleting it.

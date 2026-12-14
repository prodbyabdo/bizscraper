# bizscraper: business leads for any Egyptian city

Builds a lead list of businesses for an area (Cairo + Giza by default) in four sectors: **real estate, clinics,
restaurants and big retail**. It uses free data sources and the free tiers or trials of paid
services.

Output: one Excel file. The first columns are Company Name, Sector, Company Email, Company Phone,
Company Address and Facebook. The rest follow in order of how full they are.
The last run (2026-12-11) produced 88,467 businesses with no duplicates.

See `PLAN.md` for the method and `DEPLOY_PLAN.md` for the roadmap.

## Quick start

```powershell
python run.py list                          # the stages, and which will be skipped
python run.py all                           # everything, for Cairo + Giza
python run.py all --area alexandria         # another city
python run.py build export                  # only some stages
python run.py all --from crawl              # resume from a stage
python run.py maps -- --max-batches 2       # pass options to one stage's script
```

Stages that are missing an API key or an optional tool are skipped with a note. Each run is logged
to `<data>/logs/`. Exports are never overwritten: a second export on the same day gets `_v2`.

## Areas

Each area is one settings file in `config/areas/`: its map box, governorates, districts, Google Maps
search terms and file names. To add a city, copy `alexandria.yaml`, then change the box and districts.
Each area keeps its own data folder: Cairo uses `data/`, the others use `data/<area>/`.
`geo/` holds the public Egypt boundary files that every area uses.

## Docker

```powershell
docker compose build
docker compose run --rm worker list
docker compose run --rm worker all --area cairo_giza
```

The image includes the Google Maps scraper and Crawl4AI's browser, so there's nothing to download
by hand. `.env` and `data/` stay on the host and are never copied into the image.

---

## Setup

```powershell
python -m pip install -r requirements.txt
Copy-Item .env.example .env      # then paste your API keys into .env
python check_keys.py             # shows which keys work
```

- `.env` holds every API key and is gitignored. **Never commit it.**
- Google Maps uses the open-source
  [gosom/google-maps-scraper](https://github.com/gosom/google-maps-scraper). Without Docker,
  download the release for your system into `bin/` (or set `GMAPS_BIN`). `bin/` is gitignored.
- Crawl4AI is optional. After installing it, run `crawl4ai-setup` once to download its browser.
- Firecrawl is optional and needs the `firecrawl` CLI on your PATH.

Every script reads its area and data folder from `settings.py` (`BIZ_AREA`, set by
`run.py --area`). `data/` is gitignored because it holds personal contact data.

## Pipeline (what `run.py all` runs, in order)

| Step | Script | Source | Cost |
|---|---|---|---|
| 1 | `seed_overture.py --download` | Overture Maps places | free |
| 2 | `fsq_iceberg_pull.py`, then `seed_fsq.py` | Foursquare OS Places (needs `FSQ_PORTAL_TOKEN`) | free |
| 3 | `yello_scrape.py` | egyptyello.com directory (slow, polite crawl) | free |
| 4 | `make_gmaps_queries.py`, then `run_maps.py` (the area's query files) | Google Maps via gosom | free |
| 5 | `import_gosom.py data/raw/<file>.csv` | Adds Maps results | free |
| 6 | `build_master.py` | Merges and dedupes everything into the area's master file | free |
| 7 | `enrich_websites.py` | Crawls company websites for emails, LinkedIn and owner names | free |
| 8 | `c4a_fallback.py` / `firecrawl_fallback.py` | Re-fetches sites that blocked step 7 | free / trial |
| 9 | `lookup_search.py` | Finds company and owner LinkedIn through search | Serper trial |
| 10 | `places_fill.py` | Fills phones and websites from places APIs | Geoapify free tier |
| 11 | `owner_emails.py` | Finds owner emails (Hunter, Snov, Prospeo, GetProspect, VoilaNorbert) | free quotas |
| 12 | `guess_emails.py` | Guesses owner emails from name patterns; keeps only verified ones | GetProspect / SMTP |
| 13 | `export_client.py` | Writes the Excel file; never overwrites an existing one | free |

Helpers: `watch_rebuild.py` re-runs steps 6 and 13 on a timer during long runs.
`report_fill.py` prints how full each column is.
`data/credits_log.csv` records every paid or trial call.

## Known limits

- **Owner phone:** always empty. No free source publishes it.
- **Owner email:** about 1% of rows. All free finder and verifier quotas were used up in the
  last run.
- **SMTP email checks:** fail from a home IP on the Spamhaus PBL blocklist. They need a VPS or a
  paid verifier.
- **Google Maps:** each batch needs about 4 GB of free RAM. Close Chrome during long runs.
- **Other cities:** district names in the export are tuned for Cairo/Giza. Other areas use the
  official district names from the boundary files.
- **Not in `run.py all`:** `guess_emails.py` (needs a non-blocklisted IP), `firecrawl_fallback.py`
  (paid credits) and `make_p4.py` (Cairo-only extra queries). Run them by hand.
- **Blocked or skipped sites:**
  - yellowpages.com.eg blocks bots through Cloudflare, so it is skipped.
  - Vezeeta, Elmenus and Talabat are deliberately not scraped.

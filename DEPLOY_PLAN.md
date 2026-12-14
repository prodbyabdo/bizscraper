# Plan: bizscraper as a deployable workflow

Goal: run the scraper anywhere (laptop, VPS, GitHub Actions), at any time, for any city, with
one command. It should resume after crashes and be smarter about what it spends credits on.

The ideas come from the repos copied to `D:\scraper-study`. The section at the end lists
which ones.

## 1. Target shape

```
docker compose --profile vps up -d      # or: --profile local on the laptop
python run.py all --area cairo_giza     # or one stage: run.py maps | crawl | enrich | export
```

| Service (docker-compose) | What it does | Source of the idea |
|---|---|---|
| `db` (Postgres) | One store for places, enrichment, credits and job checkpoints. Replaces the 20+ CSV files | gosom queue mode |
| `maps` (gosom Linux image) | Google Maps in **queue mode**. `-produce` seeds the jobs once, and any number of workers take jobs from `db`. No laptop RAM limit, and runs resume on their own | gosom README, compose |
| `crawler` (crawl4ai server) | Fetches pages that block plain requests, as a separate service the worker calls over HTTP | crawl4ai `deploy/docker` |
| `verify` (Reacher) | Free self-hosted SMTP email checks. Needs a VPS with port 25 open or a SOCKS5 SMTP proxy, which fixes the home-IP blocklist problem | reacherhq backend |
| `worker` (our Python) | All our stages, as one CLI driven by `config/area.yaml` | ours |
| `scheduler` | Runs `run.py all` nightly and only processes new or changed rows | jumia GH-Actions cron idea |

Everything is set by **`config/area.yaml`**: bounding box, districts, sectors, queries,
credit caps. A new city means a new YAML file, with no code changes.

## 2. Smarter scraping

1. **Adaptive map tiles.** Split each district into tiles. A tile that returns the maximum
   number of results is split into 4. Each tile records its outcome (ok / empty / 429 /
   CAPTCHA) and backs off automatically. This finds more businesses with fewer wasted queries.
   *(userisaziz grid-scan.)*
2. **Doubt-score waterfall.** Each lead gets a score for what's missing: email, owner,
   LinkedIn. Free steps run first: website crawl, then Facebook page, then theHarvester.
   Credits are spent only while the score stays high. Each lead remembers which sources
   already ran, so nothing is paid for twice. *(waterfall-enrichment design, rewritten by us
   because of its GPL licence.)*
3. **Facebook page enrichment.** About 41,500 rows have a Facebook page. A no-login page
   reader gets phone, email, website and owner from them. This is the biggest free gain
   available. *(SSujitX facebook-pages-scraper, MIT.)*
4. **Egypt-specific improvements.**
   - Better phone parsing: Arabic digits and `+20` candidates, using the `phonenumbers` library.
   - A governorate and district seed list.
   - yellowpages.com.eg through its phone endpoint, if Cloudflare allows it from a VPS.
5. **Incremental runs.** Rows are upserted by place ID or by phone plus name. Each night
   re-checks only new places and stale enrichment. The Excel export stays as it is and still
   never overwrites an existing file.

## 3. Where it runs

| Where | Good for | Not for |
|---|---|---|
| Laptop (`--profile local`) | Testing, small areas | Maps at scale (RAM), SMTP checks (blocklisted IP) |
| VPS, about €5–10/mo (Hetzner or Contabo; ask them to open port 25) | Maps workers, Reacher, nightly runs | — |
| GitHub Actions (cron, then a matrix of shards, then merge) | Light HTTP stages such as directory crawls and website crawls | Maps and SMTP (datacentre IPs get blocked, and port 25 is closed) |

## 4. Build order

| Phase | Work | Time |
|---|---|---|
| 1 | Dockerfile, `run.py` CLI, `config/area.yaml`, compose with `worker` + `crawler`. Same results as today, in a container | ~1 day |
| 2 | Postgres store plus gosom queue-mode workers. Migrate the current `data/` into it | 1–2 days |
| 3 | Doubt-score waterfall, Facebook page enrichment, Egypt phone parsing | 2–3 days |
| 4 | VPS deploy, Reacher, scheduler, adaptive tiles, GitHub Actions for light stages | 2–3 days |

## 5. Licences (borrow ideas, copy code only where it's allowed)

- **OK to copy code:** gosom, Reacher, Burton-David lead-gen-pipeline, SSujitX and 2scraper
  are MIT. Crawl4AI and Crawlee are Apache-2.0.
- **Rewrite, don't copy:** theHarvester (GPL-2.0), waterfall-enrichment (GPL-3.0),
  Mahanaicoach (AGPL-3.0), and the Egypt repos, which have no licence.
- **Avoid:** omkarcloud (closed binary only) and the CAPTCHA-solver path in 2scraper.

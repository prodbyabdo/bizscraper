# bizscraper — Cairo + Giza business data (free sources)

**Target:** thousands of companies in Cairo + Giza across 4 sectors:
real estate · clinics · restaurants · big retail.

**Output columns:** company name, company email, company LinkedIn, company website,
company address, company phone, sub-sector, owner name, owner phone, owner email,
owner LinkedIn. Plus `source` and `confidence` columns so you can see where each value came from.

Output goes to `bizscraper/data/` (gitignored). It contains personal contact data,
so it is never committed.

---

## Method

The pipeline follows three GTM skills:

- **`/gtm-list-building`:** filter first, enrich later. Keep a company table and a
  person (owner) table, joined on company ID / domain. Cross-check at least two sources.
  Score the list against a quality scorecard before handing it over.
- **`/gtm-waterfall-enrichment`:** run three separate waterfalls (company, email, phone).
  Each step only fires when the step before it came back empty. Providers are ordered by
  cost per *hit*, every row has a credit cap, and each provider's hit rate is tracked.
- **`/gtm-email-finding`:** owner email lookups need name + domain, with a LinkedIn URL
  when possible. **No guessed emails go out unverified.** Every email gets a source and a
  verification status, and catch-all domains are flagged separately.

## Pipeline

### Phase 1: Source the list (list-building)
| Step | What it does | Source |
|---|---|---|
| 1a | Pull every business inside a Greater Cairo + Giza bounding box | Overture Maps Places (main) |
| 1b | Cross-check and add missing businesses | OpenStreetMap Overpass |
| 1c | Map raw categories to sector + sub-sector (e.g. Clinics → dental / dermatology / lab / physiotherapy) | Category mapping table in code |
| 1d | Remove duplicates on normalised name + phone, then name + domain, keeping the record with the most fields | — |

### Phase 2: Gate on ICP fit before spending anything (list-building)
Free steps run on every row. Steps with limited credits only run on rows that pass the gate.

| Tier | Rule | Gets |
|---|---|---|
| **A** | In a target sub-sector, has its own website domain, inside Cairo/Giza, open | Full waterfall, including paid-quota owner-email lookups |
| **B** | In a target sub-sector, has a phone or a social page but no domain | Free steps only: search lookups and the crawler on its social or link pages |
| **C** | Weak category match, closed, or outside the area | Kept in the file, not enriched |

### Phase 3: Company waterfall (company email, website, LinkedIn, address)
Order: free and broad first, credits last. It stops as soon as a field is filled.
1. Overture / OSM record (website, socials, email if listed)
2. Own crawler: homepage → /contact → /about → /team. Pulls `mailto:`, emails in the page text, `linkedin.com/company` and Facebook links, and owner names ("founder", "owner", "CEO", "managing director", Arabic مؤسس / المالك / المدير)
3. Search lookup: `site:linkedin.com/company "<name>" Cairo` (DuckDuckGo, then Serper if a key is added)
4. Firecrawl scrape: last resort for JavaScript-only sites. **Cap: 2 credits per company**

### Phase 4: Phone waterfall (company phone, owner phone)
1. Overture phone → 2. OSM phone → 3. phones found on the website / WhatsApp links →
4. Google Places, only if a key is added.
All numbers are normalised to `+20…` format. Owner phone is only filled when a website names a
person next to a mobile number. Otherwise it stays empty.

### Phase 5: Owner + owner email waterfall (email-finding)
1. **Owner name:** from the website crawl first, then search
   `site:linkedin.com/in ("owner" OR "founder" OR "CEO") "<company>"`. That search also gives the **owner LinkedIn**.
2. **Owner email**, Tier A only, ordered by cost per hit:
   1. Email found on the company's own site next to the owner's name (free, already confirmed by the source)
   2. Hunter Email Finder (name + domain)
   3. Snov Email Finder
   4. Prospeo Email Finder

   **Credit cap: 3 lookups per owner.** Each provider's monthly quota is tracked, and a provider is
   skipped once its quota is used up.
3. **Verification:** check the domain accepts email (MX record, free), then use Hunter's
   Email Verifier while quota lasts. Statuses: `valid` / `catch_all` / `invalid` / `unverified`.
   Invalid emails are dropped. Catch-all emails are kept but flagged.
4. **COALESCE:** take the earliest verified result. Every email carries `email_source` +
   `verification_status`.

### Phase 6: Score and export
- Separate tables: `companies.csv` and `owners.csv`, joined on `company_id`, plus a flat
  `cairo_giza_businesses.xlsx` with the 11 requested columns + `sector`, `tier`, `source`,
  `email_source`, `verification_status`, `confidence`.
- **Provider report:** hit rate and incremental coverage per source / provider (waterfall monitoring).
- **List quality scorecard (adapted from `/gtm-list-building`):**

| Check | Pass target |
|---|---|
| Inside Cairo/Giza | ≥ 95% |
| Sector fit (real estate / clinics / restaurants / big retail) | ≥ 90% |
| Duplicate rate | < 3% |
| Websites that load | ≥ 90% of listed websites |
| Company phone coverage | reported |
| Owner emails verified as valid | ≥ 98% of those delivered |
| Every value has a source | 100% |

Run order: a sample of about 200 rows across all 4 sectors, then check the scorecard and
provider hit rates, adjust the waterfall order, then the full run.

---

## Services

### Free, no API key needed
| Service | Used for | Limit |
|---|---|---|
| Overture Maps Places | Main company list: name, address, phone, website, socials, category | None. Open data, about 11 GB worldwide, but only the Cairo slice is downloaded |
| OpenStreetMap Overpass | Extra businesses, opening hours, some emails | Fair use, roughly 1 query every few seconds |
| Own crawler (requests + BeautifulSoup) | Emails, phones, LinkedIn links, owner names from company websites | None. Polite rate of about 1 request/second per site |
| DuckDuckGo search | Finding LinkedIn URLs | Unofficial. Gets rate-limited after a few hundred queries, so it runs slowly |

### Already have (keys in `config.py` / logged in)
| Service | Used for | Free quota |
|---|---|---|
| Firecrawl CLI | JavaScript-heavy websites + search fallback | About 1,400 credits left this cycle (1 credit ≈ 1 page) |
| Hunter.io | Owner email finder / company domain search | 25 searches + 50 verifications per month |
| Snov.io | Owner email finder | About 50 credits per month |
| Prospeo.io | Owner email finder | Small monthly free quota |

### Don't have: would need a free sign-up / API key
| Service | What it adds | Catch |
|---|---|---|
| **Google Places API** | Best phone + website coverage in Egypt | Needs a Google Cloud billing account (card on file). Has a free monthly usage cap |
| **Serper.dev** | Google search results for LinkedIn lookups (much better than DuckDuckGo) | 2,500 free searches one-time, needs key |
| **Brave Search API** | Search fallback for LinkedIn lookups | Free monthly tier, needs key |
| **Foursquare Places API / FSQ Open Places** | Second business dataset to merge | Free key / free Hugging Face account |

None of these are required. The pipeline runs without them and fills more columns if they're added.

### More free sources and tiers (one account each; quotas are approximate, so check the current plan when signing up)

**Main list-building tool (open source, no key)**
| Tool | Why |
|---|---|
| **gosom/google-maps-scraper** (8.7k★, Go, v1.30.1) | Replaces the Easy Scraper extension. Takes the query file and writes a 37-column CSV (phone, website, full address, category, lat/lon, rating, owner details). `-email` visits each website and its contact pages for emails. `-grid-bbox` sweeps an area tile by tile so the ~120-result cap stops mattering. Runs a headless browser, about 1–3 s per place |

**Business listings (company rows)**
| Source | Free tier | Adds |
|---|---|---|
| Overture Maps Places | Unlimited (open data) | Second source to cross-check against Google |
| OpenStreetMap / Overpass | Fair use | Third source, some emails |
| Geoapify Places | ~3,000 credits/day | OSM-based places with categories |
| TomTom Search API | ~2,500 requests/day | Places with phone + website |
| Foursquare Places API | Free monthly calls | Phone, website, socials |
| Yellow Pages Egypt (yellowpages.com.eg) | Website | Egyptian directory with phones + some emails. Check their terms first |

**Search, for LinkedIn URLs and owner names**
| Source | Free tier |
|---|---|
| Serper.dev | 2,500 searches (one-time) |
| Google Programmable Search JSON API | 100 searches/day |
| Brave Search API | Free monthly tier |
| Exa | Free starter credits |
| SearXNG (self-hosted, needs Docker) | Unlimited, combines many engines |
| DuckDuckGo (`ddgs` Python package) | Unofficial, slow |

**Email finders (owner emails)**
| Source | Free tier (approx.) |
|---|---|
| Hunter.io | 25 searches/month (have it) |
| Snov.io | 50 credits/month (have it) |
| Prospeo | small monthly quota (have it) |
| Tomba.io | ~25 searches/month |
| Voila Norbert | ~50 lookups (trial) |
| GetProspect | ~50 emails/month |
| Skrapp.io | ~50 emails/month |
| RocketReach | ~5 lookups/month |
| ContactOut (Chrome extension) | a few emails/day by hand from LinkedIn profiles |

**Email verifiers**
| Source | Free tier (approx.) |
|---|---|
| Own MX/DNS check | Unlimited (built in) |
| Hunter Verifier | 50/month |
| ZeroBounce | ~100/month |
| Emailable | ~250 one-time |
| Clearout | ~100 one-time |
| EmailListVerify | ~100 one-time |

Using one free account on each of these adds up: roughly 300+ owner-email lookups and 600+
verifications a month, all within each provider's terms.

### Not doing
- **Logging in to LinkedIn or scraping it directly.** It breaks LinkedIn's terms and gets the account banned. LinkedIn URLs come from search results only.
- **Rotating many free-trial accounts on the same provider.** It breaks each provider's terms and the accounts get flagged. One free account per provider.
- **Apollo:** excluded, as asked.
- **Scraping Talabat / Elmenus / Vezeeta listings:** their terms forbid it. Can revisit if you decide otherwise.

---

## Expected fill rates (estimates, confirmed after the sample run)
| Column | Expected |
|---|---|
| Company name, address, sub-sector | ~100% |
| Company phone | High (most listings have one) |
| Company website | Low-medium |
| Company email, company LinkedIn | Low (only businesses with websites) |
| Owner name | Low |
| Owner email | Very low (limited by free quotas, ~100/month) |
| Owner phone | Near zero. Not published anywhere free |

## Legal note
Owner names, phones and emails are personal data under Egypt's Personal Data
Protection Law (No. 151 of 2020). Keep the file private, use it only for direct B2B
outreach, and honour opt-out requests.

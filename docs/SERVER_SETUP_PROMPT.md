# Prompt for the server chat

Paste this into the chat that has access to the server, and fill in the bits in [brackets].

---

I need you to set up and run my scraper project, **bizscraper**, on our server so it stops using my laptop.
I want to be able to see results and update the code from my laptop.

**Server:** [OS, e.g. Ubuntu 22.04] · [CPU cores] · [RAM] · [disk] · how I connect: [SSH user@host]

**What bizscraper is**
A Python pipeline that builds a business lead list for Cairo + Giza, running in Docker. The repo
is [private GitHub URL]. Read `CLAUDE.md`, `STATUS.md` and `README.md` in it first.
- `.env` holds the API keys. **Secret: never commit it, print it or paste it into chat.** I'll copy it over with `scp`.
- `data/` holds about 0.9 GB of scraped contact data. **Personal data: never commit it, and keep it on the server only.** I'll copy it over with `rsync`.

**What to do**
1. Install Docker and Docker Compose if they're missing. Set up SSH key login for me, so I can
   connect from VS Code Remote-SSH.
2. Clone the repo. Put `.env` and `data/` next to it once I've copied them, then run `chmod 600 .env`.
3. Run `docker compose build`, then check it with `docker compose run --rm worker list`.
4. Start the job: the paused Google Maps phone search, then the bad-reviews job (ratings for
   unrated companies, worst review text, then the bad-reviews Excel). Both resume from the `.done`
   markers in `data/raw/batches/`, so a restart loses at most one batch:
   ```
   docker compose run -d --name bizscraper-job worker phones reviews -- --batch 20 --c 4 --c-max 8 --fast-above-gb 6
   docker update --restart unless-stopped bizscraper-job
   ```
   Pick `--c` and `--c-max` (browser tabs) to suit the RAM: about 1 GB per tab, leaving 2 GB free.
   Rough size: ~22k phone searches + ~46k rating searches + ~1.3k review-text searches.
5. **Reporting to my laptop:**
   - `docker compose run --rm --entrypoint python worker report.py` prints batches done, % and ETA per
     job and writes `data/reports/status.md` (counts only, no contact data).
   - Add a cron entry that runs it every hour, so the status file is always fresh.
   - From my laptop I run `.\scripts\pull_results.ps1 -Server user@host -RemoteDir <path>`. It needs
     my SSH key login (step 1). It shows the status and copies new Excel files to `data\from_server\`.
   - Tell me the exact `-Server` and `-RemoteDir` values to use.
6. **To update the code later:** run `git pull && docker compose build && docker restart bizscraper-job`.
   When the job ends, the new file is `data/exports/Cairo_Giza_Bad_Reviews_<date>.xlsx`. For the phone
   results in the main lead file, also run `docker compose run --rm worker build export`.
7. **Ask me first:** any cron other than the hourly status report, and whether outbound port 25 is open. Port 25 would let us
   self-host the Reacher email checker.

**Rules:**
- Don't change the scraping logic or add sources without asking me.
- Report progress with `report.py` (step 5) or `docker logs --tail 5 bizscraper-job`.
- Tell me the server's free RAM and disk before you start the job.

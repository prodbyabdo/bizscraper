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
4. Restart the Google Maps phone search. It resumes from the `.done` markers in `data/raw/batches/`:
   ```
   docker compose run -d --name bizscraper-phones worker maps -- --queries /app/data/queries/phone_lookup.txt --depth 1 --batch 20 --c 4 --c-max 8 --fast-above-gb 6
   docker update --restart unless-stopped bizscraper-phones
   ```
   Pick `--c` and `--c-max` (browser tabs) to suit the RAM: about 1 GB per tab, leaving 2 GB free.
5. When it finishes, run these to produce a new Excel file in `data/exports/`. Exports are never overwritten.
   ```
   docker compose run --rm --entrypoint python worker phone_lookup.py apply
   docker compose run --rm worker build export
   ```
6. **To update the code later:** run `git pull && docker compose build && docker restart bizscraper-phones`.
7. **Ask me first:** a nightly cron, and whether outbound port 25 is open. Port 25 would let us
   self-host the Reacher email checker.

**Rules:**
- Don't change the scraping logic or add sources without asking me.
- Report progress with `docker logs --tail 5 bizscraper-phones`.
- Tell me the server's free RAM and disk before you start the job.

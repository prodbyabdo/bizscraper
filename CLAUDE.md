# bizscraper: instructions for Claude sessions

Read `STATUS.md` first. It says where the work stands and what's next. `docs/HISTORY.md` covers
how we got here, what was sent to the client, and the decisions already made. `README.md` covers
how to run things.

## The project
A lead list of Cairo + Giza businesses in four sectors (real estate, clinics, restaurants, big
retail) for Grant's team. The client file is an Excel export. It uses free sources plus free tiers
and trials only.

## Hard rules
- **Secrets:** never print, commit or paste API keys. They live in `.env`, which is gitignored.
  `check_keys.py` reports only whether a key works.
- **Contact data stays local:** `data/` (scraped contact data) is never committed and never sent
  to third-party services. Exports go to the user, who emails them on.
- **Sent files are never overwritten:** `export_client.py` refuses to overwrite and adds `_v2`,
  `_v3` and so on. Don't touch the files listed as sent in `docs/HISTORY.md`.
- **No fake or dummy LinkedIn accounts, and no proxy rotation to get around bans.** This was
  declined twice. LinkedIn work uses public search (no login) or the team's real accounts.
- **No guessed emails in the client file.** Only verified owner emails go in. Guess-then-verify is
  fine.
- **Owner phone:** no free source has it. Don't fill it with the company phone. The user rejected
  an "Owner Phone (likely)" column that just repeated the company number.
- **Apollo:** not to be used (Grant said no).
- **Talabat, Elmenus and Vezeeta:** the user has allowed scraping them as sources.
- **Before any long scrape**, check free RAM. Chrome on this laptop uses about 7 GB, and Google Maps
  batches need about 4 GB free. Long runs belong on the server (see STATUS.md).

## How the user works
- Wants short, direct updates. Lead with the answer and the numbers, with no long explanations.
  They are short on usage tokens, so don't do work they didn't ask for.
- Client emails follow a fixed format. See "Email format" in `docs/HISTORY.md`.
- Label every tool **free** or **trial** when reporting.
- Use PowerShell for commands shown to the user.

## Environment (the user's laptop)
- Python: `C:\Users\ben.arthur\AppData\Local\Programs\Python\Python313\python.exe`
- Git: `C:\Users\ben.arthur\PortableGit\bin\git.exe`. The `gh` CLI is installed.
- Docker Desktop is installed. Its data and the WSL Ubuntu disk are on D: (`D:\Docker`,
  `D:\WSL\Ubuntu`) because C: is nearly full (about 2–3 GB free). Keep big files off C:.
  WSLg is off (`~/.wslconfig`), which stops the "rdclientax.dll" popups.
- Research repos, read-only and never run: `D:\scraper-study\general` and `D:\scraper-study\egypt`.
  The summary is in `DEPLOY_PLAN.md`.

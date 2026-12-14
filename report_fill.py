"""report_fill.py - before/after fill rates (baseline: data/fill_rates_before.txt) + credits spent.
Writes data/fill_rates_report.txt and prints it."""
import csv
import re
from collections import Counter
from pathlib import Path

from settings import DATA, MASTER  # noqa: F401
COLS = ["Company Name", "Company Email", "Company LinkedIn", "Company Website", "Company Address",
        "Company Phone", "Sub-Sector", "Owner Name", "Owner Phone", "Owner Email", "Owner LinkedIn"]

before = {}
for line in open(DATA / "fill_rates_before.txt", encoding="utf-8"):
    m = re.match(r"\s*(.+?)\s+(\d+)\s+([\d.]+)\s*$", line)
    if m and m.group(1) in COLS:
        before[m.group(1)] = (int(m.group(2)), float(m.group(3)))
base_rows = int(re.search(r"rows: (\d+)", open(DATA / "fill_rates_before.txt", encoding="utf-8").read()).group(1))

csv.field_size_limit(10_000_000)
with open(MASTER, encoding="utf-8-sig", newline="") as f:
    rows = list(csv.DictReader(f))
n = len(rows)
out = [f"rows: before {base_rows:,}  now {n:,}", "",
       f"{'Column':18} {'Before':>16} {'Now':>16}"]
for c in COLS:
    filled = sum(1 for r in rows if (r.get(c) or "").strip())
    b = before.get(c, (0, 0.0))
    out.append(f"{c:18} {b[0]:>8,} {b[1]:>5.1f}%  {filled:>8,} {filled * 100 / n:>5.1f}%")

out += ["", "Owner email verification (now):"]
out += [f"  {k or '(blank)'}: {v}" for k, v in
        Counter(r.get("Owner Email Verification", "") for r in rows if r.get("Owner Email")).most_common()]
out += ["", "Tier:"] + [f"  {k}: {v:,}" for k, v in sorted(Counter(r["Tier"] for r in rows).items())]

out += ["", "Credits spent (data/credits_log.csv):"]
if (DATA / "credits_log.csv").exists():
    with open(DATA / "credits_log.csv", encoding="utf-8", newline="") as f:
        # Firecrawl bills successful scrapes only: count those; other providers: every logged call
        cr = Counter((r["provider"], r["endpoint"]) for r in csv.DictReader(f)
                     if r["provider"] != "firecrawl" or r["result"] == "ok")
    out += [f"  {p}/{e}: {v}" for (p, e), v in sorted(cr.items())]
text = "\n".join(out)
(DATA / "fill_rates_report.txt").write_text(text, encoding="utf-8")
print(text)

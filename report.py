"""report.py - progress of the Google Maps jobs and the bad-reviews list. Counts only, no contact data.

    python report.py            # prints it and writes <data>/reports/status.md

On the server: docker compose run --rm --entrypoint python worker report.py
From the laptop: scripts/pull_results.ps1 copies status.md and new exports down.
"""
import csv
import glob
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from settings import DATA, EXPORTS, QUERIES, RAW, free_ram_gb  # noqa: E402

JOBS = ["phone_lookup", "rating_lookup", "review_text"]
BATCH = 20


def count_rows(p):
    if not p.exists():
        return None
    with open(p, encoding="utf-8-sig", newline="") as f:
        return sum(1 for _ in csv.reader(f)) - 1


def main():
    out = [f"# bizscraper status - {time.strftime('%Y-%m-%d %H:%M')}", ""]
    out.append("| Job | Batches done | Total | % | Avg min/batch | ETA (hours) |")
    out.append("|---|---|---|---|---|---|")
    for job in JOBS:
        q = QUERIES / f"{job}.txt"
        if not q.exists():
            out.append(f"| {job} | - | not queued yet | | | |")
            continue
        total = -(-sum(1 for l in q.read_text(encoding="utf-8-sig").splitlines() if l.strip()) // BATCH)
        marks = glob.glob(str(RAW / "batches" / f"{job}_[0-9][0-9][0-9].done"))
        secs = []
        for m in marks:
            s = re.match(r"(\d+)s", Path(m).read_text(encoding="utf-8").strip())
            if s:
                secs.append(int(s.group(1)))
        avg = sum(secs) / len(secs) / 60 if secs else 0
        left = max(total - len(marks), 0)
        eta = f"{left * avg / 60:.1f}" if avg else "?"
        out.append(f"| {job} | {len(marks)} | {total} | {100 * len(marks) / max(total, 1):.0f}% "
                   f"| {avg:.1f} | {eta} |")
    out.append("")
    out.append(f"- Phones matched: {count_rows(DATA / 'phone_lookup.csv') or 0}")
    out.append(f"- Rows with a rating: {count_rows(DATA / 'review_lookup.csv') or 0}")
    out.append(f"- Rows with review text: {count_rows(DATA / 'review_text.csv') or 0}")
    ex = sorted(EXPORTS.glob("*.xlsx"), key=lambda p: p.stat().st_mtime)
    if ex:
        out.append(f"- Latest export: {ex[-1].name} ({time.strftime('%Y-%m-%d %H:%M', time.localtime(ex[-1].stat().st_mtime))})")
    out.append(f"- Free RAM: {free_ram_gb():.1f} GB")
    text = "\n".join(out)
    (DATA / "reports").mkdir(parents=True, exist_ok=True)
    (DATA / "reports" / "status.md").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()

"""
make_gmaps_queries.py
Builds the Google Maps search list: one query per (sub-category x district).
Google Maps returns at most ~120 places per search, so narrow queries are what
get the list into the thousands.

Output: data/.../queries/gmaps_queries.csv  (query, sector, subsector, area, governorate, priority)
        data/.../queries/gmaps_queries.txt  (one query per line, priority order)
"""
import csv
from pathlib import Path

HERE = Path(__file__).parent

from settings import AREA, QUERIES  # noqa: E402

# Districts and search terms come from config/areas/<area>.yaml.
# Priority 1 = dense, higher-income business districts (best yield first).
AREAS = [(d["name"], d["governorate"], d["priority"]) for d in AREA["districts"]]
SECTORS = {sec: [(t["subsector"], t["query"]) for t in terms] for sec, terms in AREA["sectors"].items()}
COUNTRY = AREA.get("country", "Egypt")


def main():
    QUERIES.mkdir(parents=True, exist_ok=True)
    rows = []
    for area, gov, prio in AREAS:
        for sector, subs in SECTORS.items():
            for subsector, term in subs:
                rows.append({
                    "query": f"{term} in {area}, {gov}, {COUNTRY}",
                    "sector": sector,
                    "subsector": subsector,
                    "area": area,
                    "governorate": gov,
                    "priority": prio,
                })
    rows.sort(key=lambda r: (r["priority"], r["sector"], r["area"]))

    with open(QUERIES / "gmaps_queries.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (QUERIES / "gmaps_queries.txt").write_text("\n".join(r["query"] for r in rows), encoding="utf-8")

    # gosom/google-maps-scraper input: "query #!# id" -> id comes back as input_id.
    # One file per priority so a day's run can be sized.
    for p in sorted({r["priority"] for r in rows}):
        lines = [f'{r["query"]} #!# {r["sector"]}|{r["subsector"]}|{r["area"]}|{r["governorate"]}'
                 for r in rows if r["priority"] == p]
        (QUERIES / f"gosom_queries_p{p}.txt").write_text("\n".join(lines), encoding="utf-8")

    by_p = {}
    for r in rows:
        by_p[r["priority"]] = by_p.get(r["priority"], 0) + 1
    print(f"{len(rows)} queries  (priority counts: {by_p})")


if __name__ == "__main__":
    main()

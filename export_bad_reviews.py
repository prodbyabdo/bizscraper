"""Companies with bad Google reviews, sorted worst first.

    python export_bad_reviews.py [--max-rating 3.5] [--min-reviews 10]      (area: BIZ_AREA / run.py --area)

Uses <data>/review_lookup.csv and <data>/review_text.csv from review_lookup.py when they exist,
else the master's own ratings. Writes <exports>/<Prefix>_Bad_Reviews_<date>.xlsx (never overwrites).
"""
import argparse
import re
import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from settings import AREA, DATA, EXPORTS, MASTER  # noqa: E402

COLS = ["Company Name", "Sector", "Sub-Sector", "Google Rating", "Google Reviews", "% Bad Reviews (1-2★)",
        "Severity", "Top Complaints", "Company Phone", "Company Email", "Company Website", "Company Address",
        "Governorate", "Area", "Facebook", "Instagram", "Google Maps URL"]


def next_free(path: Path) -> Path:
    n = 1
    while path.exists():
        n += 1
        path = path.with_name(re.sub(r"_v\d+$", "", path.stem) + f"_v{n}.xlsx")
    return path


def severity(r: float) -> str:
    return "Very bad (<=2.5)" if r <= 2.5 else "Bad (<=3.0)" if r <= 3.0 else "Poor (<=3.5)"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-rating", type=float, default=3.5)
    ap.add_argument("--min-reviews", type=int, default=10)
    a, _ = ap.parse_known_args()   # ignores run_maps options passed to the whole stage

    df = pd.read_csv(MASTER, dtype=str, keep_default_na=False)
    lk, tx = DATA / "review_lookup.csv", DATA / "review_text.csv"
    if lk.exists():
        r = pd.read_csv(lk, dtype=str, keep_default_na=False).set_index("place_key")
        k = df["Place ID"]
        df["Google Rating"] = k.map(r["rating"]).fillna(df["Google Rating"])
        df["Google Reviews"] = k.map(r["reviews"]).fillna(df["Google Reviews"])
        df["Google Maps URL"] = k.map(r["maps_url"]).replace("", pd.NA).fillna(df["Google Maps URL"])
        df["% Bad Reviews (1-2★)"] = k.map(r["bad_pct"]).fillna("")
    else:
        df["% Bad Reviews (1-2★)"] = ""
    df["Top Complaints"] = (df["Place ID"].map(pd.read_csv(tx, dtype=str, keep_default_na=False)
                                               .set_index("place_key")["top_complaints"]).fillna("")
                            if tx.exists() else "")
    for c in ("Google Rating", "Google Reviews", "% Bad Reviews (1-2★)"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df[(df["Google Rating"] > 0) & (df["Google Rating"] <= a.max_rating)
            & (df["Google Reviews"] >= a.min_reviews)].copy()
    df["Severity"] = df["Google Rating"].map(severity)
    df = df.sort_values(["Google Rating", "% Bad Reviews (1-2★)", "Google Reviews"],
                        ascending=[True, False, False])
    # same business listed twice (e.g. Maps + directory): keep the first, worst-rated row
    df = df.drop_duplicates(["Company Name", "Company Phone"], keep="first")

    prefix = re.sub(r"_Business_Leads$", "", AREA.get("export_prefix", AREA["name"].title()))
    EXPORTS.mkdir(parents=True, exist_ok=True)
    out = next_free(EXPORTS / f"{prefix}_Bad_Reviews_{date.today()}.xlsx")
    with pd.ExcelWriter(out) as xw:
        df[COLS].to_excel(xw, sheet_name="Companies", index=False)
        summ = df.groupby(["Sector", "Severity"]).size().unstack(fill_value=0)
        summ["Total"] = summ.sum(axis=1)
        summ.to_excel(xw, sheet_name="Summary")
    print(f"{len(df)} companies -> {out}")
    print(df["Sector"].value_counts().to_string())
    print(f"with complaints: {(df['Top Complaints'] != '').sum()}")


if __name__ == "__main__":
    main()

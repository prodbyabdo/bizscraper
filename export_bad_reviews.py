"""Companies with bad Google reviews, from an area's master CSV.

    python export_bad_reviews.py [--area cairo_giza] [--max-rating 3.5] [--min-reviews 10]

Writes data/exports/<Prefix>_Bad_Reviews_<date>.xlsx (never overwrites: _v2, _v3 ...).
"""
import argparse
import re
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent
COLS = ["Company Name", "Sector", "Sub-Sector", "Google Rating", "Google Reviews", "Severity",
        "Company Phone", "Company Email", "Company Website", "Company Address", "Governorate",
        "Area", "Facebook", "Instagram", "Google Maps URL", "Place ID"]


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
    ap.add_argument("--area", default="cairo_giza")
    ap.add_argument("--max-rating", type=float, default=3.5)
    ap.add_argument("--min-reviews", type=int, default=10)
    a = ap.parse_args()

    src = ROOT / "data" / f"{a.area}_businesses.csv"
    if not src.exists():
        src = ROOT / "data" / a.area / f"{a.area}_businesses.csv"
    df = pd.read_csv(src, dtype=str, keep_default_na=False)
    df["Google Rating"] = pd.to_numeric(df["Google Rating"], errors="coerce")
    df["Google Reviews"] = pd.to_numeric(df["Google Reviews"], errors="coerce")
    df = df[(df["Google Rating"] <= a.max_rating) & (df["Google Reviews"] >= a.min_reviews)].copy()
    df["Severity"] = df["Google Rating"].map(severity)
    df = df.sort_values(["Google Rating", "Google Reviews"], ascending=[True, False])
    df = df.drop_duplicates("Place ID", keep="first") if df["Place ID"].ne("").all() else df

    prefix = "".join(w.capitalize() for w in a.area.split("_"))
    prefix = {"CairoGiza": "Cairo_Giza"}.get(prefix, prefix)
    out = next_free(ROOT / "data" / "exports" / f"{prefix}_Bad_Reviews_{date.today()}.xlsx")
    with pd.ExcelWriter(out) as xw:
        df[COLS].to_excel(xw, sheet_name="Companies", index=False)
        summ = df.groupby(["Sector", "Severity"]).size().unstack(fill_value=0)
        summ["Total"] = summ.sum(axis=1)
        summ.to_excel(xw, sheet_name="Summary")
    print(f"{len(df)} companies -> {out.name}")
    print(df["Sector"].value_counts().to_string())


if __name__ == "__main__":
    main()

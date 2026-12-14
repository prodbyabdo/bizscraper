"""
review_lookup.py - Google review data for master rows: rating, star split, % bad, worst complaints.

  python review_lookup.py queries   # <data>/queries/rating_lookup.txt: unrated rows that have a phone
                                    #   (rows with no phone are already searched by the phones stage)
  python run_maps.py --queries <data>/queries/rating_lookup.txt --depth 1
  python review_lookup.py apply     # -> <data>/review_lookup.csv (rating, count, 1-5 star split, % bad)
  python review_lookup.py textq     # <data>/queries/review_text.txt: the bad-review rows
  python run_maps.py --queries <data>/queries/review_text.txt --depth 1 --reviews
  python review_lookup.py text      # -> <data>/review_text.csv (worst 1-2 star reviews per row)

All of it is `python run.py reviews`. Matching uses the same rules as phone_lookup.py.
"""
import csv
import glob
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from phone_lookup import ORDER, dist_m, full_name, read, same_name  # noqa: E402
from settings import AREA, DATA, MASTER, QUERIES, RAW  # noqa: E402

csv.field_size_limit(2**31 - 1)
LOOKUP = DATA / "review_lookup.csv"
TEXT = DATA / "review_text.csv"
MAX_RATING, MIN_REVIEWS = 3.5, 10
LOOKUP_COLS = ["place_key", "rating", "reviews", "stars_1", "stars_2", "stars_3", "stars_4", "stars_5",
               "bad_pct", "maps_url", "source"]


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _write(path, cols, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def _query_lines(rows):
    country = AREA.get("country", "Egypt")
    out = []
    for r in sorted(rows, key=lambda r: ORDER.get(r["Sector"], 9)):
        where = ", ".join(x for x in (r.get("Area", ""), r["Governorate"], country) if x)
        name = r["Company Name"].replace("#!#", " ").replace("\n", " ").strip()
        tag = "|".join([r["Sector"], r["Sub-Sector"], r.get("Area", ""), r["Governorate"], r["Place ID"]])
        out.append(f"{name}, {where} #!# {tag}")
    return out


def queries():
    rows = [r for r in read(MASTER) if r["Company Name"].strip() and not r["Google Rating"].strip()
            and r["Company Phone"].strip()]
    lines = _query_lines(rows)
    QUERIES.mkdir(parents=True, exist_ok=True)
    (QUERIES / "rating_lookup.txt").write_text("\n".join(lines), encoding="utf-8")
    print(f"{len(lines)} rating searches -> {QUERIES / 'rating_lookup.txt'}")


def _gosom_rows(pattern):
    for fp in sorted(glob.glob(str(RAW / "batches" / pattern))):
        yield from read(fp)


def _matches(m, g):
    d = dist_m(m["Latitude"], m["Longitude"], g.get("latitude"), g.get("longitude"))
    t = g.get("title", "")
    return (full_name(m["Company Name"], t) and (d is None or d < 40_000)) or \
           ((d is None or d < 1000) and same_name(m["Company Name"], t))


def _entry(key, g, source):
    split = {}
    try:
        split = json.loads(g.get("reviews_per_rating") or "{}") or {}
    except ValueError:
        pass
    s = [int(split.get(str(i), 0) or 0) for i in range(1, 6)]
    tot = sum(s)
    return {"place_key": key, "rating": g.get("review_rating", ""), "reviews": g.get("review_count", ""),
            **{f"stars_{i}": s[i - 1] for i in range(1, 6)},
            "bad_pct": round(100 * (s[0] + s[1]) / tot, 1) if tot else "",
            "maps_url": g.get("link", ""), "source": source}


def apply():
    master = {r["Place ID"]: r for r in read(MASTER)}
    found = {}
    # 1) rows that came from Google Maps already: same place id in any gosom batch
    for g in _gosom_rows("*.csv"):
        key = (g.get("data_id") or "").strip() or (g.get("cid") or "").strip()
        if key in master and key not in found and _num(g.get("review_rating")):
            found[key] = _entry(key, g, "Google Maps")
    # 2) name searches (phones + rating lookup): tagged with the row's Place ID
    for pat in ("phone_lookup_*.csv", "rating_lookup_*.csv", "review_text_*.csv"):
        for g in _gosom_rows(pat):
            tag = (g.get("input_id") or "").split("|")
            key = tag[4] if len(tag) >= 5 else ""
            m = master.get(key)
            if not m or key in found or not _num(g.get("review_rating")) or not _matches(m, g):
                continue
            found[key] = _entry(key, g, "Google Maps name lookup")
    # 3) master ratings with no gosom row behind them (other import): rating + count only
    for key, m in master.items():
        if key not in found and _num(m["Google Rating"]):
            found[key] = {"place_key": key, "rating": m["Google Rating"], "reviews": m["Google Reviews"],
                          "maps_url": m["Google Maps URL"], "source": "master"}
    _write(LOOKUP, LOOKUP_COLS, found.values())
    print(f"{len(found)} of {len(master)} rows rated -> {LOOKUP}")


def bad_keys(max_rating=MAX_RATING, min_reviews=MIN_REVIEWS):
    if not LOOKUP.exists():
        return {}
    return {r["place_key"]: r for r in read(LOOKUP)
            if (_num(r["rating"]) or 9) <= max_rating and (_num(r["reviews"]) or 0) >= min_reviews}


def textq():
    bad = bad_keys()
    rows = [r for r in read(MASTER) if r["Place ID"] in bad and r["Company Name"].strip()]
    lines = _query_lines(rows)
    QUERIES.mkdir(parents=True, exist_ok=True)
    (QUERIES / "review_text.txt").write_text("\n".join(lines), encoding="utf-8")
    print(f"{len(lines)} review-text searches -> {QUERIES / 'review_text.txt'}")


def _reviews(g):
    out = []
    for col in ("user_reviews", "user_reviews_extended"):
        try:
            out += json.loads(g.get(col) or "null") or []
        except ValueError:
            pass
    return out


def text():
    master = {r["Place ID"]: r for r in read(MASTER)}
    got = {}
    for g in _gosom_rows("review_text_*.csv"):
        tag = (g.get("input_id") or "").split("|")
        key = tag[4] if len(tag) >= 5 else ""
        m = master.get(key)
        if not m or key in got or not _matches(m, g):
            continue
        seen, low = set(), []
        for rv in _reviews(g):
            d = " ".join(str(rv.get("Description") or "").split())
            if (rv.get("Rating") or 5) <= 2 and len(d) >= 15 and d not in seen:
                seen.add(d)
                low.append((rv.get("Rating"), d))
        low.sort(key=lambda x: (x[0], -len(x[1])))
        got[key] = {"place_key": key, "bad_reviews_read": len(low),
                    "top_complaints": "\n".join(f"{r}★: {d[:300]}" for r, d in low[:3])}
    _write(TEXT, ["place_key", "bad_reviews_read", "top_complaints"], got.values())
    print(f"{len(got)} rows with review text, {sum(1 for v in got.values() if v['bad_reviews_read'])} "
          f"with 1-2 star complaints -> {TEXT}")


if __name__ == "__main__":
    {"queries": queries, "apply": apply, "textq": textq, "text": text}[sys.argv[1] if len(sys.argv) > 1 else "apply"]()

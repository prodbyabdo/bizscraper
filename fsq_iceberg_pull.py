"""
fsq_iceberg_pull.py - Cairo/Giza slice of the latest Foursquare OS Places release, from the
Foursquare Places Portal Iceberg catalog (token: FSQ_PORTAL_TOKEN in bizscraper/.env, never printed).

Writes data/raw/fsq_cairo_giza.parquet in the same column layout seed_fsq.py reads. The previous
slice (Hugging Face mirror, 2024-11) is kept as data/raw/fsq_cairo_giza_2024.parquet for comparison.

Usage: python fsq_iceberg_pull.py [--describe]
"""
import argparse
import shutil
import sys
import time
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).parent))
from common import BBOX
from keys import key

from settings import FSQ_PARQUET as OUT
RAW = OUT.parent
OLD = OUT.with_name(OUT.stem + "_2024.parquet")
ENDPOINT = "https://catalog.h3-hub.foursquare.com/iceberg"
TABLE = "places.datasets.places_os"
BAD_FLAGS = ("closed", "doesnt_exist", "delete", "duplicate")


def connect():
    tok = key("FSQ_PORTAL_TOKEN")
    if not tok:
        sys.exit("FSQ_PORTAL_TOKEN missing in .env")
    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs; INSTALL iceberg; LOAD iceberg;")
    con.execute("SET memory_limit='1500MB'; SET threads=4; SET preserve_insertion_order=false;")
    con.execute("CREATE SECRET iceberg_secret (TYPE ICEBERG, TOKEN ?)".replace("?", "'" + tok.replace("'", "''") + "'"))
    con.execute(f"ATTACH 'places' AS places (TYPE iceberg, SECRET iceberg_secret, ENDPOINT '{ENDPOINT}')")
    return con


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--describe", action="store_true")
    a = ap.parse_args()
    t = time.time()
    try:
        con = connect()
    except duckdb.Error as e:
        msg = str(e)
        tok = key("FSQ_PORTAL_TOKEN") or ""
        sys.exit("connect failed: " + (msg.replace(tok, "<token>") if tok else msg)[:400])
    if a.describe:
        print(con.execute("SELECT table_catalog, table_schema, table_name FROM information_schema.tables "
                          "WHERE table_catalog = 'places'").fetchall())
        print(con.execute(f"DESCRIBE {TABLE}").fetchall())
        return
    lon0, lat0, lon1, lat1 = BBOX
    flags = ", ".join(f"'{f}'" for f in BAD_FLAGS)
    if OUT.exists() and not OLD.exists():
        shutil.copy(OUT, OLD)
    tmp = OUT.with_suffix(".tmp.parquet")
    con.execute(f"""COPY (
        SELECT fsq_place_id, name, latitude, longitude, address, locality, region, postcode, country,
               date_created, date_refreshed, date_closed, tel, website, email, facebook_id, instagram, twitter,
               fsq_category_ids, fsq_category_labels, unresolved_flags
        FROM {TABLE}
        WHERE country = 'EG'
          AND latitude BETWEEN {lat0} AND {lat1} AND longitude BETWEEN {lon0} AND {lon1}
          AND date_closed IS NULL
          AND NOT list_has_any(coalesce(unresolved_flags, []), [{flags}])
    ) TO '{tmp.as_posix()}' (FORMAT parquet)""")
    tmp.replace(OUT)
    n, newest = con.execute(f"SELECT count(*), max(date_refreshed) FROM '{OUT.as_posix()}'").fetchone()
    print(f"pulled {n} open, unflagged places (newest refresh {newest}) in {time.time() - t:.0f} s")


if __name__ == "__main__":
    main()

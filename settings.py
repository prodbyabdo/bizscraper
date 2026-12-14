"""
settings.py - one place for "where" and "what": the area being scraped and where data lives.

    from settings import AREA, DATA, MASTER

Area:  config/areas/<name>.yaml, chosen by the BIZ_AREA environment variable (default cairo_giza).
       run.py --area sets it for every stage.
Data:  data_dir from the area file (default data/<name>), or BIZ_DATA_DIR if set.
       Each area keeps its own files, so areas never mix.

Also holds the small OS helpers (free RAM, stop a process tree, find the Maps binary), so the
scripts run the same on Windows, Linux and in Docker.
"""
import os
import shutil
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).parent
AREA_NAME = os.environ.get("BIZ_AREA", "cairo_giza")
_AREA_FILE = HERE / "config" / "areas" / f"{AREA_NAME}.yaml"
if not _AREA_FILE.exists():
    sys.exit(f"no area file {_AREA_FILE} - add one or pick another with --area / BIZ_AREA")
AREA = yaml.safe_load(_AREA_FILE.read_text(encoding="utf-8"))

DATA = Path(os.environ.get("BIZ_DATA_DIR") or HERE / AREA.get("data_dir", f"data/{AREA['name']}"))
DATA.mkdir(parents=True, exist_ok=True)
RAW = DATA / "raw"
EXPORTS = DATA / "exports"
MASTER = DATA / AREA.get("master_file", f"{AREA['name']}_businesses.csv")
OVERTURE_PARQUET = DATA / AREA.get("overture_file", f"overture_{AREA['name']}.parquet")
FSQ_PARQUET = DATA / AREA.get("fsq_file", f"raw/fsq_{AREA['name']}.parquet")
QUERIES = DATA / "queries"                    # Google Maps query files made by make_gmaps_queries.py

BBOX = tuple(AREA["bbox"])                     # lon_min, lat_min, lon_max, lat_max
GOVERNORATES = list(AREA["governorates"])
EXPORT_PREFIX = AREA.get("export_prefix", AREA["name"].title() + "_Business_Leads")


def maps_query_files() -> list:
    """Query files for run_maps.py: the area's list if it has one, else what make_gmaps_queries.py made."""
    if AREA.get("maps_query_files"):
        return [DATA / f for f in AREA["maps_query_files"]]
    return sorted(QUERIES.glob("gosom_queries_p*.txt"))


# ---------------------------------------------------------------- OS helpers

def free_ram_gb() -> float:
    import psutil
    return psutil.virtual_memory().available / 1024 ** 3


def kill_tree(pid: int) -> None:
    """Stop a process and every child (browsers included)."""
    import psutil
    try:
        p = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    procs = p.children(recursive=True) + [p]
    for c in procs:
        try:
            c.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(procs, timeout=10)


def process_running(name_part: str) -> bool:
    import psutil
    for p in psutil.process_iter(["name"]):
        if name_part in (p.info["name"] or ""):
            return True
    return False


def gmaps_bin() -> str:
    """gosom google-maps-scraper: GMAPS_BIN, else bin/, else on PATH (the Docker image)."""
    if os.environ.get("GMAPS_BIN"):
        return os.environ["GMAPS_BIN"]
    for name in ("google-maps-scraper.exe", "google-maps-scraper"):
        if (HERE / "bin" / name).exists():
            return str(HERE / "bin" / name)
    return shutil.which("google-maps-scraper") or str(HERE / "bin" / "google-maps-scraper.exe")

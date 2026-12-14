"""
watch_rebuild.py - keep the master file current while long runs are going.

Every few minutes: if any input file changed since the last build, re-run build_master.
Each rebuild runs in a child process, so its memory (~1 GB) is returned to the system afterwards.
While a Google Maps batch is running and free RAM is low, the rebuild waits (at most --max-defer
minutes), so it does not push the scraper under its kill guard. Stops on its own after --hours.

Usage: python watch_rebuild.py [--every 5] [--hours 12] [--defer-below-gb 4] [--max-defer 30]
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from settings import DATA, free_ram_gb as free_gb, process_running  # noqa: E402
INPUTS = ["gmaps_places.csv", "overture_places.csv", "enrichment.csv", "lookups.csv",
          "lookups_owner.csv", "owner_emails.csv", "enrichment_fc.csv", "places_fill.csv", "yello_places.csv",
          "fsq_places.csv", "enrichment_c4a.csv"]


def maps_running() -> bool:
    return process_running("google-maps-scraper")


def stamp() -> float:
    return max((DATA / f).stat().st_mtime for f in INPUTS if (DATA / f).exists())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--every", type=float, default=5, help="minutes between checks")
    ap.add_argument("--hours", type=float, default=12)
    ap.add_argument("--defer-below-gb", type=float, default=4)
    ap.add_argument("--max-defer", type=float, default=30, help="minutes a rebuild may wait for Maps")
    a = ap.parse_args()
    last, last_build, end = 0.0, time.time(), time.time() + a.hours * 3600
    while time.time() < end:
        s = stamp()
        if s > last:
            if (maps_running() and free_gb() < a.defer_below_gb
                    and time.time() - last_build < a.max_defer * 60):
                time.sleep(60)
                continue
            r = subprocess.run([sys.executable, str(HERE / "build_master.py")], capture_output=True, text=True)
            if r.returncode == 0:
                last, last_build = s, time.time()
                subprocess.run([sys.executable, str(HERE / "report_fill.py")], capture_output=True)
                print(time.strftime("%H:%M"), "rebuilt", flush=True)
            else:                                   # a file mid-write: try again next round
                print(time.strftime("%H:%M"), "rebuild failed, retrying later:",
                      (r.stderr or "").strip().splitlines()[-1:] or "", flush=True)
        time.sleep(a.every * 60)


if __name__ == "__main__":
    main()

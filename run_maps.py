"""
run_maps.py - run gosom/google-maps-scraper in small, crash-safe batches.

Why batches: the scraper only writes its CSV when it exits, so one long run loses
everything if the PC crashes. Here each batch (default 10 queries) is its own short run,
its results are merged into data/gmaps_places.csv straight away, and a finished batch is
never re-run. Stop it any time (Ctrl+C) and start it again: it continues where it left off.

Low load by default: 1 browser tab (-c 1). Before each batch it checks free RAM and
waits while it is under --min-free-gb.

Usage:
  python run_maps.py                       # the area's query files (config/areas/<area>.yaml)
  python run_maps.py --queries gosom_queries_p2.txt --c 2
  python run_maps.py --email               # also visit websites for emails (slower)
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from settings import RAW as _RAW, free_ram_gb, gmaps_bin, kill_tree, maps_query_files  # noqa: E402

RAW = _RAW / "batches"
EXE = gmaps_bin()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--queries", nargs="+", default=[str(f) for f in maps_query_files()],
                    help="one or more query files, run in order (p1 then p2 then p3)")
    ap.add_argument("--batch", type=int, default=10)
    ap.add_argument("--c", type=int, default=1, help="browser tabs (keep 1-2 on this PC)")
    ap.add_argument("--c-max", type=int, default=0, help="tabs to use when free RAM >= --fast-above-gb")
    ap.add_argument("--fast-above-gb", type=float, default=6.0)
    ap.add_argument("--passes", type=int, default=2, help="re-run failed batches up to N passes")
    ap.add_argument("--depth", type=int, default=5)
    ap.add_argument("--email", action="store_true")
    ap.add_argument("--reviews", action="store_true", help="also collect review text (gosom -extra-reviews)")
    ap.add_argument("--min-free-gb", type=float, default=3.0)
    ap.add_argument("--kill-below-gb", type=float, default=1.2,
                    help="kill the running batch if free RAM falls under this mid-batch")
    ap.add_argument("--max-batches", type=int, default=0, help="stop after N batches (0 = all)")
    ap.add_argument("--stop-at", default="", help="'YYYY-MM-DD HH:MM': no new batch after this; a running one is stopped")
    a = ap.parse_args()
    a.deadline = time.mktime(time.strptime(a.stop_at, "%Y-%m-%d %H:%M")) if a.stop_at else 0

    RAW.mkdir(parents=True, exist_ok=True)
    ran = 0
    for pss in range(a.passes):
        failed = 0
        for qf in a.queries:
            f, ran = run_file(a, qf, ran)
            failed += f
            if (a.max_batches and ran >= a.max_batches) or past(a):
                return
        print(f"pass {pss + 1} finished; failed batches: {failed}", flush=True)
        if not failed:
            break


def past(a) -> bool:
    return bool(a.deadline) and time.time() >= a.deadline


def run_file(a, queries, ran):
    import import_gosom  # merge step, same process

    lines = [l for l in Path(queries).read_text(encoding="utf-8-sig").splitlines() if l.strip()]
    name = Path(queries).stem
    failed = 0
    batches = [lines[i:i + a.batch] for i in range(0, len(lines), a.batch)]
    done = [i for i in range(len(batches)) if (RAW / f"{name}_{i:03d}.done").exists()]
    print(f"{name}: {len(lines)} queries -> {len(batches)} batches; already done: {len(done)}", flush=True)

    for i, qs in enumerate(batches):
        marker = RAW / f"{name}_{i:03d}.done"
        if marker.exists():
            continue
        if past(a):
            print(f"stop time {a.stop_at} reached - not starting batch {i + 1}", flush=True)
            break
        while (free := free_ram_gb()) < a.min_free_gb:
            print(f"  free RAM {free:.1f} GB < {a.min_free_gb} GB - waiting 60 s (close some Chrome tabs?)", flush=True)
            time.sleep(60)
        qfile = RAW / f"{name}_{i:03d}.txt"
        out = RAW / f"{name}_{i:03d}.csv"
        qfile.write_text("\n".join(qs), encoding="utf-8")
        t = time.time()
        c = a.c_max if a.c_max and free >= a.fast_above_gb else a.c   # adaptive: more tabs only with spare RAM
        cmd = [str(EXE), "-input", str(qfile), "-results", str(out), "-depth", str(a.depth),
               "-c", str(c), "-exit-on-inactivity", "3m"]
        if a.email:
            cmd.append("-email")
        if a.reviews:
            cmd.append("-extra-reviews")
        print(f"[{name} batch {i + 1}/{len(batches)}] {len(qs)} queries, -c {c}, free RAM {free:.1f} GB ...", flush=True)
        p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        killed = False
        while p.poll() is None:  # in-batch watchdog: kill the scraper + its browsers on low RAM
            if free_ram_gb() < a.kill_below_gb:
                print(f"  free RAM {free_ram_gb():.1f} GB < {a.kill_below_gb} GB mid-batch - killing scraper "
                      f"(batch {i + 1} not marked done, reruns next start)", flush=True)
                kill_tree(p.pid)
                p.wait()
                killed = True
                break
            if past(a):
                print(f"  stop time {a.stop_at} reached mid-batch - stopping scraper (batch {i + 1} not marked done)",
                      flush=True)
                kill_tree(p.pid)
                p.wait()
                killed = True
                break
            time.sleep(5)
        if killed or p.returncode != 0 or not out.exists() or out.stat().st_size == 0:
            print(f"  batch {i + 1} failed (exit {p.returncode}); retried in the next pass", flush=True)
            out.unlink(missing_ok=True)
            failed += 1
            continue
        import_gosom.main([str(out)])
        marker.write_text(f"{time.time() - t:.0f}s", encoding="utf-8")
        print(f"  batch {i + 1} done in {(time.time() - t) / 60:.1f} min", flush=True)
        ran += 1
        if a.max_batches and ran >= a.max_batches:
            break
    return failed, ran


if __name__ == "__main__":
    main()

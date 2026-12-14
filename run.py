"""
run.py - one command for the whole bizscraper pipeline.

    python run.py list                              # the stages, in order
    python run.py all                               # every stage for the default area (cairo_giza)
    python run.py all --area alexandria             # another area: config/areas/alexandria.yaml
    python run.py build export                      # only these stages
    python run.py all --from crawl                  # resume from a stage
    python run.py all --skip maps,directory         # leave some out
    python run.py maps -- --max-batches 2           # extra options after -- go to the stage's script
    python run.py all --dry-run                     # print what would run

Stages whose API key is missing, or whose optional tool isn't installed, are skipped with a note.
A stage that fails stops the run (use --keep-going to carry on). Every run is logged to
<data>/logs/run_<time>.log. Exports are never overwritten.
"""
import argparse
import importlib.util
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
PY = sys.executable


def _key(name):
    os.environ.setdefault("BIZ_AREA", "cairo_giza")
    sys.path.insert(0, str(HERE))
    from keys import key
    return key(name)


def _has_module(m):
    return importlib.util.find_spec(m) is not None


def stages(S):
    """(name, what it does, [commands], skip-reason or '') - S is the settings module."""
    egypt = S.AREA.get("country", "Egypt") == "Egypt"
    overture_cmd = ["seed_overture.py"] + ([] if S.OVERTURE_PARQUET.exists() else ["--download"])
    return [
        ("queries", "Google Maps search list from the area's districts x search terms",
         [["make_gmaps_queries.py"]], ""),
        ("overture", "Overture Maps places in the area box (free)",
         [overture_cmd], ""),
        ("foursquare", "Foursquare OS Places in the area box (free, portal token)",
         [["fsq_iceberg_pull.py"], ["seed_fsq.py"]],
         "" if _key("FSQ_PORTAL_TOKEN") else "no FSQ_PORTAL_TOKEN in .env"),
        ("directory", "egyptyello.com directory (free, slow polite crawl)",
         [["yello_scrape.py"]], "" if egypt else "directory is Egypt-only"),
        ("maps", "Google Maps via gosom, crash-safe batches (free)",
         [["run_maps.py"]],
         "" if Path(S.gmaps_bin()).exists() else "google-maps-scraper binary not found (see README)"),
        ("build", "merge + dedupe every source into the master file",
         [["build_master.py"]], ""),
        ("phones", "Google Maps search by name for rows with no phone (free)",
         [["phone_lookup.py", "queries"], ["run_maps.py", "--queries", str(S.QUERIES / "phone_lookup.txt"),
           "--depth", "1"], ["phone_lookup.py", "apply"]],
         "" if Path(S.gmaps_bin()).exists() else "google-maps-scraper binary not found (see README)"),
        ("reviews", "Google ratings for unrated rows + worst review text, then the bad-reviews Excel (free)",
         [["review_lookup.py", "queries"],
          ["run_maps.py", "--queries", str(S.QUERIES / "rating_lookup.txt"), "--depth", "1"],
          ["review_lookup.py", "apply"], ["review_lookup.py", "textq"],
          ["run_maps.py", "--queries", str(S.QUERIES / "review_text.txt"), "--depth", "1", "--reviews"],
          ["review_lookup.py", "text"], ["export_bad_reviews.py"]],
         "" if Path(S.gmaps_bin()).exists() else "google-maps-scraper binary not found (see README)"),
        ("crawl", "company websites: emails, LinkedIn, owner names (free)",
         [["enrich_websites.py"]], ""),
        ("blocked", "Crawl4AI re-fetch of sites that blocked the crawler (free)",
         [["c4a_fallback.py"]], "" if _has_module("crawl4ai") else "crawl4ai not installed"),
        ("search", "LinkedIn company/owner lookup via Serper (trial credits)",
         [["lookup_search.py"]], "" if _key("SERPER_API_KEY") else "no SERPER_API_KEY in .env"),
        ("places", "phones/websites from Geoapify (free tier)",
         [["places_fill.py"]], "" if _key("GEOAPIFY_API_KEY") else "no GEOAPIFY_API_KEY in .env"),
        ("owners", "owner emails from the free-tier finders",
         [["owner_emails.py"]], ""),
        ("rebuild", "merge again with everything the enrichment found",
         [["build_master.py"]], ""),
        ("export", "client Excel file (never overwrites an existing one)",
         [["export_client.py"]], ""),
    ]


def main():
    argv = sys.argv[1:]
    extra = []
    if "--" in argv:
        i = argv.index("--")
        argv, extra = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser(description="bizscraper pipeline", usage=__doc__)
    ap.add_argument("what", nargs="+", help="'all', 'list', or stage names")
    ap.add_argument("--area", default=os.environ.get("BIZ_AREA", "cairo_giza"))
    ap.add_argument("--from", dest="start", default="")
    ap.add_argument("--skip", default="")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--keep-going", action="store_true")
    a = ap.parse_args(argv)

    os.environ["BIZ_AREA"] = a.area
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    sys.path.insert(0, str(HERE))
    import settings as S

    all_stages = stages(S)
    names = [s[0] for s in all_stages]
    if a.what == ["list"]:
        print(f"area: {a.area} ({S.AREA['label']})   data: {S.DATA}")
        for n, what, _, why in all_stages:
            print(f"  {n:<11} {what}" + (f"   [skipped: {why}]" if why else ""))
        return
    want = names if a.what == ["all"] else a.what
    bad = [w for w in want if w not in names]
    if bad:
        sys.exit(f"unknown stage(s): {', '.join(bad)}. Stages: {', '.join(names)}")
    if a.start:
        want = [n for n in want if names.index(n) >= names.index(a.start)]
    skip = set(filter(None, a.skip.split(",")))
    plan = [s for s in all_stages if s[0] in want and s[0] not in skip]
    if extra and len(plan) != 1:
        sys.exit("options after -- only work with a single stage")

    log_dir = S.DATA / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log = log_dir / f"run_{time.strftime('%Y%m%d_%H%M%S')}.log"
    print(f"area {a.area} | {len(plan)} stage(s) | log {log}")
    failed = []
    with open(log, "a", encoding="utf-8") as lf:
        def say(msg):
            print(msg, flush=True)
            lf.write(msg + "\n")
            lf.flush()

        for n, what, cmds, why in plan:
            if why:
                say(f"== {n}: skipped ({why})")
                continue
            say(f"== {n}: {what}")
            t = time.time()
            for c in cmds:
                cmd = [PY, str(HERE / c[0]), *c[1:], *extra]
                say("   $ python " + " ".join(c + extra))
                if a.dry_run:
                    continue
                p = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, encoding="utf-8", errors="replace")
                for line in p.stdout:
                    print("   " + line, end="", flush=True)
                    lf.write(line)
                if p.wait() != 0:
                    say(f"!! {n} failed (exit {p.returncode})")
                    failed.append(n)
                    break
            else:
                if not a.dry_run:
                    say(f"   {n} done in {(time.time() - t) / 60:.1f} min")
            if failed and not a.keep_going:
                break
    if failed:
        sys.exit(f"failed: {', '.join(failed)} - see {log}")
    print("finished")


if __name__ == "__main__":
    main()

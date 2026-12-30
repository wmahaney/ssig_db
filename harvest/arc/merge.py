"""Brings shards from ARC into your store.

  python harvest/arc/merge.py /path/to/ssig_harvest                 merges every shard_*.tar found there
  python harvest/arc/merge.py /path/to/ssig_harvest --work /run/media/wem/WEM_FLASH
  python harvest/arc/merge.py /path/to/ssig_harvest --store /other/store --yes

Runs `python -m ssig.harvest merge` (ssig/shards.py) on each tar: graphs already in the store are skipped,
metadata is taken when the store lacks it or has an older extractor version, and the work is committed one
prime at a time, so it can be stopped and run again. A tar may be the snapshot of a shard that is still
running; when a newer snapshot of it arrives, only the new primes are added. Tars merged before and unchanged
since (same size and time, recorded in <store>/merged_shards.json) are not opened again.

Each tar is unpacked while it is merged, into <store>/tmp or into --work (e.g. a flash drive), which needs
free space of about the tar's size. Stop the local harvester first: merging needs the store's lock.
"""
import argparse, glob, json, os, sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("shards", help="directory with shard_*.tar files (a copy of ARC_OUT)")
    ap.add_argument("--store", help="destination store (default: see `python -m ssig.harvest where`)")
    ap.add_argument("--work", help="directory for the unpacked shards, e.g. a flash drive (default: <store>/tmp)")
    ap.add_argument("--yes", action="store_true", help="answer yes to the storage questions")
    a = ap.parse_args()
    from ssig.harvest import main
    from ssig.location import resolve_store
    root = resolve_store(a.store)[0]
    seen_path = os.path.join(root, "merged_shards.json")
    seen = json.load(open(seen_path)) if os.path.exists(seen_path) else {}
    tars = sorted(glob.glob(os.path.join(a.shards, "shard_*.tar")))
    sig = lambda f: [os.path.getsize(f), int(os.path.getmtime(f))]
    todo = [f for f in tars if seen.get(os.path.basename(f)) != sig(f)]
    print("%d shard tars in %s, %d to merge into %s" % (len(tars), a.shards, len(todo), root), flush=True)
    opts = (["--store", a.store] if a.store else []) + (["--work-dir", a.work] if a.work else []) + (["--yes"] if a.yes else [])
    for f in todo:
        s = sig(f)                                            # taken before merging, in case the file is replaced meanwhile
        main(["merge"] + opts + [f])
        seen[os.path.basename(f)] = s
        with open(seen_path + ".tmp", "w") as fh: json.dump(seen, fh, indent=1)
        os.replace(seen_path + ".tmp", seen_path)
    if todo: main(["status", "--coverage"] + (["--store", a.store] if a.store else []))

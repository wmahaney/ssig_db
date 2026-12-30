"""One shard of the harvest, for a batch job: every prime pmin <= p <= pmax into a store of its own.

The store lives in a local directory while the job runs ($TMPDIR on ARC, the node's own disk: SQLite and one
small file per prime are slow and unsafe on a network filesystem). A consistent snapshot, one tar file, is
written to <out>/shard_<pmin>_<pmax>.tar every --snapshot-min minutes, when the job is told to stop
(SIGUSR1 or SIGTERM: the primes in progress finish first), and at the end. A job that is cut off and
submitted again unpacks that tar and continues. <out>/shard_<pmin>_<pmax>.done is written only when every
prime of the range is in the store and none failed.

Usage (from the repository root):
  python harvest/arc/run_shard.py --pmin 100000 --pmax 131071 --out /scratch/$USER/ssig_harvest --jobs 16
"""
import argparse, json, os, shlex, shutil, signal, sqlite3, subprocess, sys, time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)


def status(store):
    """Counts and the record of the last run, read straight from the catalog (safe while the harvester writes)."""
    db = sqlite3.connect(os.path.join(store, "catalog.sqlite"), timeout=120)
    try:
        q = lambda s: db.execute(s).fetchone()[0]
        r = db.execute("SELECT value FROM info WHERE key='last_run'").fetchone()
        return {"graphs": q("SELECT COUNT(*) FROM graphs"), "max_p": q("SELECT MAX(p) FROM graphs"),
                "tasks_done": q("SELECT COUNT(*) FROM tasks WHERE status='done'"),
                "tasks_failed": q("SELECT COUNT(*) FROM tasks WHERE status='failed'"),
                "last_run": json.loads(r[0]) if r else None}
    finally: db.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pmin", type=int, required=True); ap.add_argument("--pmax", type=int, required=True)
    ap.add_argument("--out", required=True, help="shared directory for the snapshot tar, the status file and the done marker")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--local", help="directory for the live store (default: $TMPDIR, else /tmp)")
    ap.add_argument("--snapshot-min", type=float, default=45, help="minutes between snapshots")
    ap.add_argument("--min-free-gb", type=float, default=5, help="stop cleanly when the local disk has less than this free")
    ap.add_argument("--run-args", default="", help="extra options for `python -m ssig.harvest run`, as one string")
    a = ap.parse_args()
    from ssig.shards import extract_snapshot, snapshot

    name = "shard_%d_%d" % (a.pmin, a.pmax)
    os.makedirs(a.out, exist_ok=True)
    tar, done = os.path.join(a.out, name + ".tar"), os.path.join(a.out, name + ".done")
    if os.path.exists(done): print("%s already done" % name); sys.exit(0)
    local = os.path.join(a.local or os.environ.get("TMPDIR") or "/tmp", "ssig_%s_%s" % (name, os.environ.get("SLURM_JOB_ID", os.getpid())))
    store = os.path.join(local, name)
    os.makedirs(local, exist_ok=True)
    t0 = time.time()
    try:
        if os.path.exists(tar):
            store = extract_snapshot(tar, local)
            print("%s resumes from %s: %s" % (name, tar, json.dumps(status(store))), flush=True)
        print("%s p in [%d, %d], %d workers, live store %s" % (name, a.pmin, a.pmax, a.jobs, store), flush=True)
        cmd = [sys.executable, "-u", "-m", "ssig.harvest", "run", "--store", store, "--yes", "--force",
               "--pmin", str(a.pmin), "--pmax", str(a.pmax), "--jobs", str(a.jobs),
               "--max-store-gb", "0", "--min-free-gb", str(a.min_free_gb)] + shlex.split(a.run_args)
        # own session: a Ctrl-C in the terminal then reaches the harvester once (through wind_down), not twice
        child = subprocess.Popen(cmd, cwd=REPO, start_new_session=True)
        stopping = []

        def wind_down(signum, frame):
            if not stopping:                                  # a second signal would make the harvester abort its primes
                stopping.append(signum)
                print("signal %d: asking the harvester to finish the primes in progress" % signum, flush=True)
                child.send_signal(signal.SIGTERM)
        for s in (signal.SIGUSR1, signal.SIGTERM, signal.SIGINT): signal.signal(s, wind_down)

        def snap():
            info = snapshot(store, tar, name)                 # atomic: the previous tar stays until this one is complete
            print("  snapshot %.1f MB in %.0fs, %s" % (info["bytes"] / 1e6, info["seconds"], json.dumps(status(store))), flush=True)

        last = time.time()
        while child.poll() is None:
            time.sleep(10)
            if not stopping and time.time() - last >= a.snapshot_min * 60 and os.path.exists(os.path.join(store, "catalog.sqlite")):
                snap(); last = time.time()
        rc = child.wait()
        if not os.path.exists(os.path.join(store, "catalog.sqlite")): sys.exit("%s: the harvester wrote no store (exit %d)" % (name, rc))
        snap()
        st = status(store)
        complete = bool(st["last_run"] and st["last_run"].get("complete")) and st["tasks_failed"] == 0
        st.update(shard=name, pmin=a.pmin, pmax=a.pmax, complete=complete, harvester_exit=rc)
        with open(os.path.join(a.out, name + ".json.tmp"), "w") as fh: json.dump(st, fh, indent=1)
        os.replace(os.path.join(a.out, name + ".json.tmp"), os.path.join(a.out, name + ".json"))
        if complete: open(done, "w").write(time.strftime("%Y-%m-%d %H:%M:%S\n"))
        print("%s complete=%s graphs=%d max_p=%s failed=%d exit=%d %.0fs" % (
            name, complete, st["graphs"], st["max_p"], st["tasks_failed"], rc, time.time() - t0), flush=True)
        if not complete: print("not finished: submit the same command again to continue" + (
            "; some primes failed, add --retry-failed to ARC_RUN_ARGS" if st["tasks_failed"] else ""), flush=True)
        sys.exit(rc)
    finally:
        shutil.rmtree(local, ignore_errors=True)

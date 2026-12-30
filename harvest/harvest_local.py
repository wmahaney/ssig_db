"""Overnight harvest on your own machine: every supersingular isogeny graph for p = 2, 3, 5, ... into the store.

Runs `python -m ssig.harvest run` (see docs/STORE.md) at low priority, smallest primes first, so whatever
finishes before you stop it is already saved. It continues from where the store stops.

    python3 harvest/harvest_local.py --hours 9                 # until 9 hours have passed
    python3 harvest/harvest_local.py --hours 9 --pmax 100000   # or until p = 100000 is done
    python3 harvest/harvest_local.py --dry-run                 # show where it would start and the time estimate
    python3 harvest/harvest_local.py --hours 9 --work /run/media/wem/WEM_FLASH

Output: the store (default: the one saved by `python -m ssig.harvest init`, see `python -m ssig.harvest where`;
--store overrides). The run can be stopped at any time (Ctrl-C once: the primes in progress finish first) and
started again with the same command: finished primes are skipped. Progress is in <store>/logs/harvest.log.

Intermediate files can go on another disk, e.g. a flash drive, with --work DIR. What goes to DIR/ssig_work:
SQLite temporary files, Python temporary files, and ARC shards while harvest/arc/merge.py unpacks them. If DIR
is on the system disk (the drive is not plugged in), the harvester warns and asks y/n before writing there.
Only the write-then-rename temporary file of each pack stays next to the pack, on the store's disk: a rename
is atomic only inside one filesystem. Use the same --work when restarting, or save it once:
    python -m ssig.harvest workdir /run/media/wem/WEM_FLASH

Disk: the harvester stops cleanly before the store passes 8 GB or the disk has less than 5 GB free; change
with --max-store-gb / --min-free-gb, which are passed through like every option this script does not know
(e.g. --ell-pmax "11:100000,13:100000", --sets-pmax 20000; see `python -m ssig.harvest run --help`).

Time model (measured 30 Dec 2026 in a cloud container, one core, degrees 2,3,5,7,11,13 and no sets):
about 3.5e-4 * p core-seconds per prime (27.7 s at p = 80021, 56.6 s at p = 160001), so reaching P from 0
costs about 1.75e-4 * P^2 / ln P core-seconds: 160 core-hours for 2e5, 350 for 3e5, 930 for 5e5. Not yet
measured on this machine; the first night's harvest.log gives the real figure.

Needs python-flint, numpy, scipy (pip install -r requirements.txt). To go further than one machine can, see
harvest/arc/README.md.
"""
import argparse, math, os, signal, sqlite3, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SEC_PER_P = 3.5e-4          # core-seconds per unit of p (see the time model above)
EFF = 0.8                   # assumed efficiency of the worker pool


def primes(lo, hi):
    """Primes in [lo, hi] by a plain sieve (fine up to about 1e8)."""
    s = bytearray([1]) * (hi + 1); s[0:2] = b"\0\0"
    for i in range(2, int(hi ** 0.5) + 1):
        if s[i]: s[i * i::i] = bytearray(len(range(i * i, hi + 1, i)))
    return [p for p in range(max(lo, 2), hi + 1) if s[p]]


def store_root(cli):
    sys.path.insert(0, REPO)
    from ssig.location import resolve_store
    return resolve_store(cli)[0]


def max_p(root):
    """Largest p in the store, or 0. Read-only, safe while a harvester runs."""
    path = os.path.join(root, "catalog.sqlite")
    if not os.path.exists(path): return 0
    db = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
    try: return db.execute("SELECT MAX(p) FROM graphs").fetchone()[0] or 0
    finally: db.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="extra options are passed to `python -m ssig.harvest run`")
    ap.add_argument("--hours", type=float, default=9.0, help="stop starting new primes after this long")
    ap.add_argument("--pmax", type=int, help="stop at this p (default: no limit)")
    ap.add_argument("--store", help="store directory (default: see `python -m ssig.harvest where`)")
    ap.add_argument("--work", help="directory for intermediate files, e.g. a flash drive (default: <store>/tmp)")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--nice", type=int, default=15, help="CPU priority of the harvester, 0..19 (19 = lowest)")
    ap.add_argument("--dry-run", action="store_true")
    a, extra = ap.parse_known_args()
    root = store_root(a.store)
    start = max_p(root)
    print("store %s: largest p so far %s" % (root, start or "none"), flush=True)
    if a.dry_run:
        rate = a.jobs * EFF / SEC_PER_P                       # units of p per second at p = 1
        # hours h reach P with sum_{start < p <= P} p = h * 3600 * rate; with pi(x) ~ x / ln x the sum is about P^2 / (2 ln P)
        if a.pmax:
            sec = SEC_PER_P * sum(primes(start + 1, a.pmax)) / (a.jobs * EFF) if a.pmax <= 10 ** 8 else float("nan")
            print("p in (%d, %d]: about %.1f h with %d workers (budget %.1f h)" % (start, a.pmax, sec / 3600, a.jobs, a.hours))
        P = max(start, 1000)
        while (P * P / (2 * math.log(P)) - (start * start / (2 * math.log(start)) if start > 2 else 0)) < a.hours * 3600 * rate: P = int(P * 1.02) + 1
        print("in %.1f h with %d workers: p up to about %d (estimate; the disk budget may stop it earlier)" % (a.hours, a.jobs, P))
        print("command: python -m ssig.harvest run" + "".join(" " + x for x in extra))
        sys.exit(0)
    cmd = [sys.executable, "-u", "-m", "ssig.harvest", "run", "--hours", str(a.hours), "--jobs", str(a.jobs)]
    if a.store: cmd += ["--store", a.store]
    if a.work: cmd += ["--work-dir", os.path.abspath(os.path.expanduser(a.work))]
    if a.pmax: cmd += ["--pmax", str(a.pmax)]
    # The child shares this terminal: it asks its y/n questions here, and Ctrl-C reaches it directly.
    child = subprocess.Popen(cmd + extra, cwd=REPO, preexec_fn=(lambda: os.nice(a.nice)) if hasattr(os, "nice") else None)
    signal.signal(signal.SIGINT, signal.SIG_IGN)              # the harvester handles Ctrl-C (once: finish; twice: abort)
    rc = child.wait()
    print("harvester exit=%d; largest p now %s" % (rc, max_p(root) or "none"), flush=True)
    sys.exit(rc)

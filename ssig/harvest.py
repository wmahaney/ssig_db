"""Long-running, resumable harvester.

    python -m ssig.harvest run --store ~/ssig_store            # runs until stopped
    python -m ssig.harvest status --store ~/ssig_store
    python -m ssig.harvest extract --store ~/ssig_store        # (re)compute stale metadata
    python -m ssig.harvest export --store ~/ssig_store --out data --pmax 2000

Safety properties
-----------------
* **Checkpointed.** Each task (one prime p of one family) is recorded in the
  catalog in a single transaction together with its graphs and metadata. A
  restart skips every graph already in the catalog, so Ctrl-C / reboot / power
  loss costs at most the tasks that were in flight. Changing options (more
  degrees, more sets) computes only the new graphs.
* **Atomic files.** Matrix files are written to a temp file and renamed.
* **One writer.** A lock file prevents two harvesters on one store; workers only
  compute and write their own matrix files, the parent alone writes the catalog.
* **Logged.** Progress goes to the console and to ``<store>/logs/harvest.log``.
"""
from __future__ import annotations

import os

# One BLAS thread per worker process: the harvester parallelises over processes.
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_v, "1")

import argparse
import json
import logging
import logging.handlers
import multiprocessing.util
import shutil
import signal
import sys
import time
import traceback
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait

from .catalog import Catalog
from .extractors import EXTRACTORS, run_extractors
from .families import get_family
from .pack import add_to_pack, read_pack
from .sparse import SparseGraph, atomic_write_text, combine

log = logging.getLogger("ssig.harvest")

STORE_FORMAT = 2  # 2: matrices in per-task packs (ssig/pack.py)
DEFAULT_KEEP_SPECTRA = 200
DEFAULT_MAX_STORE_GB = 8.0
DEFAULT_MIN_FREE_GB = 5.0
DEFAULT_ELLS = [2, 3, 5, 7, 11, 13]
DEFAULT_SETS = "2,3;2,5;2,7;3,5;3,7;5,7;2,3,5;2,3,7;2,5,7;3,5,7;2,3,5,7"


# --------------------------------------------------------------------- store
class Store:
    def __init__(self, root: str):
        self.root = os.path.abspath(os.path.expanduser(root))
        os.makedirs(os.path.join(self.root, "logs"), exist_ok=True)
        info = os.path.join(self.root, "STORE.json")
        if not os.path.exists(info):
            atomic_write_text(info, json.dumps({"store_format": STORE_FORMAT,
                                                "layout": "see docs/STORE.md"}, indent=2))
        self.catalog = Catalog(os.path.join(self.root, "catalog.sqlite"))

    def abspath(self, rel: str) -> str:
        return os.path.join(self.root, rel)

    def load_graph(self, row: dict) -> SparseGraph:
        if row["kind"] == "base":
            return load_base(self.root, row["path"], row["id"])
        parts = [self.load_graph(self.catalog.graph(c)) for c in row["components"]]
        return combine(parts, row["id"], row["params"])

    def size_bytes(self) -> int:
        return dir_size(self.root)


def load_base(root: str, path: str, gid: str) -> SparseGraph:
    """path is 'packs/...ssgpack#<id>' (format 2) or 'graphs/....npz' (format 1)."""
    if "#" in path:
        f, gid = path.split("#", 1)
        return read_pack(os.path.join(root, f), [gid])[gid]
    return SparseGraph.load(os.path.join(root, path))


def dir_size(root: str) -> int:
    total = 0
    stack = [root]
    while stack:
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    if e.is_dir(follow_symlinks=False):
                        stack.append(e.path)
                    elif e.is_file(follow_symlinks=False):
                        total += e.stat().st_size
        except OSError:
            pass
    return total


class StoreLock:
    def __init__(self, root: str, force: bool = False):
        self.path = os.path.join(root, "harvest.lock")
        self.force = force

    def __enter__(self):
        if os.path.exists(self.path) and not self.force:
            try:
                pid = int(open(self.path).read().strip())
            except ValueError:
                pid = None
            if pid and _pid_alive(pid):
                raise SystemExit(f"another harvester (pid {pid}) is using this store; "
                                 f"stop it or pass --force")
        with open(self.path, "w") as f:
            f.write(str(os.getpid()))
        return self

    def __exit__(self, *exc):
        try:
            os.remove(self.path)
        except OSError:
            pass


def _pid_alive(pid: int) -> bool:
    if os.name == "nt":  # no cheap portable check; assume stale lock after a crash
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


# -------------------------------------------------------------------- worker
def _init_worker():
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # parent handles Ctrl-C


def run_task(store_root: str, family_name: str, family_options: dict, payload: dict,
             extractor_limits: dict, have: list, keep_spectra: int = DEFAULT_KEEP_SPECTRA) -> dict:
    """Executed in a worker process. Writes the task's pack; returns catalog rows."""
    from .extractors import spectral
    spectral.STORE_SPECTRUM_MAX = keep_spectra
    t0 = time.perf_counter()
    fam = get_family(family_name, **family_options)
    by_id = {}

    def load(gid):
        if gid not in by_id:
            cat = Catalog(os.path.join(store_root, "catalog.sqlite"))  # read-only use
            row = cat.graph(gid)
            cat.close()
            by_id[gid] = load_base(store_root, row["path"], gid)
        return by_id[gid]

    res = fam.run(payload, set(have), load)
    graph_rows, meta_rows = [], []
    nbytes = 0
    if res.base:
        rel = fam.pack_path(payload)
        full = os.path.join(store_root, rel)
        before = os.path.getsize(full) if os.path.exists(full) else 0
        sha, size = add_to_pack(full, res.base, {"family": fam.name, "task": payload})
        nbytes = size - before
    for g in res.base:
        by_id[g.id] = g
        graph_rows.append({**g.params, "id": g.id, "family": fam.name, "kind": "base",
                           "params": g.params, "n": g.n, "nnz": g.nnz, "path": f"{rel}#{g.id}",
                           "sha256": sha})
        meta_rows += run_extractors(g, limits=extractor_limits)
    for c in res.composites:
        G = combine([by_id[i] if i in by_id else load(i) for i in c.components], c.id, c.params)
        graph_rows.append({**c.params, "id": c.id, "family": fam.name, "kind": "composite",
                           "params": c.params, "n": G.n, "nnz": G.nnz,
                           "components": c.components})
        meta_rows += run_extractors(G, limits=extractor_limits)
    return {"graphs": graph_rows, "metadata": meta_rows, "bytes": nbytes,
            "seconds": time.perf_counter() - t0,
            "max_n": max((g["n"] for g in graph_rows), default=0)}


# ------------------------------------------------------------------- logging
def setup_logging(store: Store, verbose: bool = False):
    log.setLevel(logging.DEBUG if verbose else logging.INFO)
    if log.handlers:
        return
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    fh = logging.handlers.RotatingFileHandler(os.path.join(store.root, "logs", "harvest.log"),
                                              maxBytes=20_000_000, backupCount=5)
    sh = logging.StreamHandler(sys.stdout)
    for h in (fh, sh):
        h.setFormatter(fmt)
        log.addHandler(h)


# ----------------------------------------------------------------------- run
def harvest(store: Store, family_name: str, family_options: dict, jobs: int,
            extractor_limits: dict | None = None, retry_failed: bool = False,
            max_tasks: int | None = None, stop_after_seconds: float | None = None,
            keep_spectra: int = DEFAULT_KEEP_SPECTRA, max_store_bytes: int | None = None,
            min_free_bytes: int | None = None) -> int:
    """Run tasks until exhausted, max_tasks, time limit, disk budget or Ctrl-C.

    Disk budget: before submitting a task, the harvester checks that
    (store size + a margin for the tasks in flight) stays below ``max_store_bytes``
    and that the free space on the store's disk stays above ``min_free_bytes``.
    The margin is twice the largest recent task, so the limits are not overshot.
    Hitting a limit is a clean stop: in-flight tasks finish and are recorded.
    Returns the number of tasks completed.
    """
    extractor_limits = extractor_limits or {}
    fam = get_family(family_name, **family_options)
    cat = store.catalog
    existing = {r[0] for r in cat.db.execute("SELECT id FROM graphs")}
    failed = {r[0] for r in cat.db.execute("SELECT key FROM tasks WHERE status='failed'")}
    todo = (t for t in fam.tasks()
            if not set(t.graph_ids) <= existing and (retry_failed or t.key not in failed))

    stopping = {"flag": False}

    def _stop(*_):
        if not stopping["flag"]:
            log.info("stop requested: finishing in-flight tasks (Ctrl-C again to abort)")
        else:
            raise KeyboardInterrupt
        stopping["flag"] = True

    old = signal.signal(signal.SIGINT, _stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _stop)

    completed, t_start = 0, time.time()
    exhausted = False
    log.info("harvest start: family=%s options=%s jobs=%d store=%s",
             family_name, json.dumps(fam.options_json()), jobs, store.root)
    inflight = {}
    budget = DiskBudget(store, max_store_bytes, min_free_bytes)
    if max_store_bytes or min_free_bytes:
        log.info("disk budget: %s", budget.describe())
    try:
        with ProcessPoolExecutor(jobs, initializer=_init_worker) as ex:
            while True:
                while (not stopping["flag"] and len(inflight) < 2 * jobs
                       and (max_tasks is None or completed + len(inflight) < max_tasks)
                       and (stop_after_seconds is None or time.time() - t_start < stop_after_seconds)):
                    why = budget.exceeded(len(inflight) + 1)
                    if why:
                        log.warning("disk budget reached (%s): stopping cleanly; raise the "
                                    "limit or free space to continue", why)
                        stopping["flag"] = True
                        break
                    t = next(todo, None)
                    if t is None:
                        exhausted = True
                        break
                    have = sorted(existing & set(t.graph_ids))
                    fut = ex.submit(run_task, store.root, family_name, fam.options_json(),
                                    t.payload, extractor_limits, have, keep_spectra)
                    inflight[fut] = t
                if not inflight:
                    break
                finished, _ = wait(list(inflight), timeout=5, return_when=FIRST_COMPLETED)
                for fut in finished:
                    t = inflight.pop(fut)
                    try:
                        r = fut.result()
                    except Exception as e:  # noqa: BLE001
                        cat.set_task(t.key, "failed", "".join(traceback.format_exception(e))[-4000:])
                        log.error("task %s failed: %r", t.key, e)
                        continue
                    stats = {"seconds": round(r["seconds"], 3), "bytes": r["bytes"],
                             "max_n": r["max_n"], "payload": t.payload}
                    cat.record(r["graphs"], r["metadata"], task_key=t.key,
                               detail=json.dumps(stats))
                    budget.add(r["bytes"])
                    existing.update(g["id"] for g in r["graphs"])
                    completed += 1
                    el = time.time() - t_start
                    log.info("done %s: %d graphs, max n=%d, %.1fs | %d tasks this run, %.2f/min",
                             t.key, len(r["graphs"]), r["max_n"], r["seconds"],
                             completed, 60 * completed / max(el, 1e-9))
    except KeyboardInterrupt:
        log.warning("aborted; in-flight tasks will be redone on restart")
    finally:
        signal.signal(signal.SIGINT, old)
    failed_now = cat.db.execute("SELECT COUNT(*) FROM tasks WHERE status='failed'").fetchone()[0]
    with cat.db:
        cat.db.execute("INSERT OR REPLACE INTO info VALUES ('last_run', ?)", (json.dumps({
            "finished": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "family": family_name,
            "options": fam.options_json(), "completed": completed,
            "complete": exhausted and not inflight, "failed_tasks": failed_now}),))
    log.info("harvest stop: %d tasks completed%s; catalog %s", completed,
             " (all tasks in range done)" if exhausted and not inflight else "", cat.counts())
    return completed


class DiskBudget:
    """Tracks store size incrementally (one full scan at start)."""

    def __init__(self, store: Store, max_store_bytes: int | None, min_free_bytes: int | None):
        self.store, self.max_bytes, self.min_free = store, max_store_bytes, min_free_bytes
        self.files = (store.size_bytes() - self._catalog_bytes()) if max_store_bytes else 0
        self.recent = [0]

    def add(self, nbytes: int):
        self.files += max(nbytes, 0)
        self.recent = (self.recent + [max(nbytes, 0)])[-50:]

    def _catalog_bytes(self) -> int:
        base = os.path.join(self.store.root, "catalog.sqlite")
        return sum(os.path.getsize(base + s) for s in ("", "-wal", "-shm")
                   if os.path.exists(base + s))

    def size(self) -> int:
        return self.files + self._catalog_bytes()

    def exceeded(self, inflight: int) -> str | None:
        margin = 2 * max(self.recent) * inflight
        if self.max_bytes and self.size() + margin > self.max_bytes:
            return f"store {self.size() / 1e9:.2f} GB + margin > max {self.max_bytes / 1e9:.2f} GB"
        if self.min_free:
            free = shutil.disk_usage(self.store.root).free
            if free - margin < self.min_free:
                return f"free {free / 1e9:.2f} GB - margin < floor {self.min_free / 1e9:.2f} GB"
        return None

    def describe(self) -> str:
        free = shutil.disk_usage(self.store.root).free
        return (f"store {self.size() / 1e9:.2f} GB (max {_gb(self.max_bytes)}), "
                f"disk free {free / 1e9:.2f} GB (floor {_gb(self.min_free)})")


def _gb(x):
    return "none" if not x else f"{x / 1e9:.2f} GB"


def extract(store: Store, names: list[str] | None, limits: dict, jobs: int = 1) -> int:
    """Compute metadata that is missing, outdated, or was skipped under a smaller limit."""
    cat = store.catalog
    names = names or list(EXTRACTORS)
    count = 0
    for name in names:
        ex = EXTRACTORS[name]
        ids = set(cat.stale(name, ex.version))
        lim = limits.get(name, ex.max_vertices)
        for gid, data in cat.db.execute("SELECT graph_id, data FROM metadata WHERE extractor=?",
                                        (name,)).fetchall():
            if "skipped" in json.loads(data):
                ids.add(gid)
        for gid in sorted(ids):
            row = cat.graph(gid)
            if lim is not None and row["n"] > lim:
                continue
            g = store.load_graph(row)
            cat.record([], run_extractors(g, [name], {name: lim}))
            count += 1
            if count % 100 == 0:
                log.info("extract: %d rows", count)
    log.info("extract: %d rows (re)computed", count)
    return count


# ----------------------------------------------------------------------- cli
def _parse_sets(s: str):
    return [sorted({int(x) for x in part.split(",")}) for part in s.split(";") if part.strip()]


def _parse_levels(s: str) -> list[int]:
    out = set()
    for part in s.split(","):
        if "-" in part:
            lo, hi = part.split("-")
            out.update(range(int(lo), int(hi) + 1))
        elif part.strip():
            out.add(int(part))
    return sorted(out)


def _parse_caps(s: str) -> dict:
    return {int(k): int(v) for k, v in (x.split(":") for x in s.split(",") if x.strip())}


def _limits(args) -> dict:
    out = {}
    for item in args.limit or []:
        k, v = item.split("=")
        out[k] = None if v.lower() in ("none", "inf") else int(v)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m ssig.harvest", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--store", default=None,
                       help="store directory (default: $SSIG_STORE, else the store set by "
                            "'init'/'move', else ~/ssig_store)")
        p.add_argument("--work-dir", default=None,
                       help="directory for intermediate files, e.g. on a flash drive "
                            "(default: $SSIG_WORK, else the one saved by 'workdir', else <store>/tmp)")
        p.add_argument("-v", "--verbose", action="store_true")
        p.add_argument("-y", "--yes", action="store_true",
                       help="answer yes to storage warnings (for unattended runs)")

    r = sub.add_parser("run", help="harvest graphs (resumable)")
    common(r)
    r.add_argument("--family", default="elliptic",
                   help="'elliptic' (N = 1) or 'elliptic_gamma0' (Gamma0(N) level structure)")
    r.add_argument("--levels", default="2-12",
                   help='levels N for --family elliptic_gamma0, e.g. "2-12" or "2,3,4,9" '
                        "(default 2-12; N not coprime to p, and degrees dividing N, are skipped)")
    r.add_argument("--pmin", type=int, default=2)
    r.add_argument("--pmax", type=int, default=None, help="default: no limit (run until stopped)")
    r.add_argument("--ells", default=",".join(map(str, DEFAULT_ELLS)))
    r.add_argument("--sets", default=DEFAULT_SETS, help='degree sets, e.g. "2,3;3,5"; "" for none')
    r.add_argument("--sets-pmax", type=int, default=20000)
    r.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    r.add_argument("--hours", type=float, default=None, help="stop submitting after this long")
    r.add_argument("--max-tasks", type=int, default=None)
    r.add_argument("--retry-failed", action="store_true")
    r.add_argument("--force", action="store_true", help="ignore a stale lock file")
    r.add_argument("--limit", action="append", metavar="EXTRACTOR=N",
                   help="override max_vertices of an extractor, e.g. --limit hecke=800")
    r.add_argument("--ell-pmax", default="",
                   help='per-degree p caps, e.g. "11:50000,13:50000" (default: none)')
    r.add_argument("--max-store-gb", type=float, default=DEFAULT_MAX_STORE_GB,
                   help=f"stop cleanly when the store would exceed this (default {DEFAULT_MAX_STORE_GB}; 0 = no limit)")
    r.add_argument("--min-free-gb", type=float, default=DEFAULT_MIN_FREE_GB,
                   help=f"stop cleanly when free disk space would drop below this (default {DEFAULT_MIN_FREE_GB}; 0 = no floor)")
    r.add_argument("--keep-spectra", type=int, default=DEFAULT_KEEP_SPECTRA,
                   help="store full spectra only for graphs with at most this many vertices "
                        f"(default {DEFAULT_KEEP_SPECTRA}); summaries are always stored")

    c = sub.add_parser("compact", help="convert old .npz files to packs, drop big spectra, vacuum")
    common(c)
    c.add_argument("--keep-spectra", type=int, default=DEFAULT_KEEP_SPECTRA)
    c.add_argument("--no-vacuum", action="store_true")
    c.add_argument("--force", action="store_true")

    m = sub.add_parser("estimate", help="project store size and run time against p")
    common(m)
    m.add_argument("--ells", default=",".join(map(str, DEFAULT_ELLS)))
    m.add_argument("--sets", default=DEFAULT_SETS)
    m.add_argument("--sets-pmax", type=int, default=20000)
    m.add_argument("--ell-pmax", default="")
    m.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    m.add_argument("--p", default="25000,50000,100000,200000,300000,500000",
                   help="comma-separated p bounds")

    e = sub.add_parser("extract", help="(re)compute missing / outdated / skipped metadata")
    common(e)
    e.add_argument("--only", default=None, help="comma-separated extractor names")
    e.add_argument("--limit", action="append", metavar="EXTRACTOR=N")
    e.add_argument("--force", action="store_true")

    s = sub.add_parser("status", help="summarise the store")
    common(s)
    s.add_argument("--coverage", action="store_true", help="also list the ranges of p present")

    pl = sub.add_parser("plan", help="split a range of p into shards of about equal work")
    common(pl)
    pl.add_argument("--pmin", type=int, required=True)
    pl.add_argument("--pmax", type=int, required=True)
    pl.add_argument("--shards", type=int, required=True)
    pl.add_argument("--alpha", type=float, default=1.1,
                    help="cost ~ n^alpha when the store has no timings to fit (default 1.1, measured)")

    sn = sub.add_parser("snapshot", help="write a consistent .tar of the store (safe while running)")
    common(sn)
    sn.add_argument("--to", required=True, help="output .tar path (written atomically)")
    sn.add_argument("--name", default=None, help="top-level directory name inside the tar")

    mg = sub.add_parser("merge", help="merge other stores or snapshot .tar files into this store")
    common(mg)
    mg.add_argument("sources", nargs="+", help="store directories or snapshot .tar files")
    mg.add_argument("--force", action="store_true", help="ignore a stale lock file")

    i = sub.add_parser("init", help="create a store (e.g. on an external drive) and make it the default")
    common(i)
    i.add_argument("--no-default", action="store_true", help="do not save it as the default store")

    mv = sub.add_parser("move", help="copy the store to a new location, verify, make it the default")
    common(mv)
    mv.add_argument("--to", required=True, help="new store directory (must not exist)")
    mv.add_argument("--delete-source", action="store_true",
                    help="delete the old store after the copy is verified")
    mv.add_argument("--force", action="store_true")

    w = sub.add_parser("where", help="show which store would be used and why")
    common(w)

    wd = sub.add_parser("workdir", help="save (or clear) the default directory for intermediate files")
    common(wd)
    wd.add_argument("path", nargs="?", help="e.g. /media/you/FLASH; omit to show the current one")
    wd.add_argument("--clear", action="store_true", help="go back to <store>/tmp")

    x = sub.add_parser("export", help="write the website's data/index.json + graph files")
    common(x)
    x.add_argument("--out", default="data")
    x.add_argument("--pmax", type=int, default=2000)
    x.add_argument("--max-vertices", type=int, default=400,
                   help="write per-graph JSON only up to this size (index gets all)")

    a = ap.parse_args(argv)
    from .location import check_store, init_store, move_store, resolve_store
    root, source = resolve_store(a.store)
    if a.cmd == "where":
        from .location import config_path, mount_point
        from .location import resolve_work
        work, wsrc = resolve_work(a.work_dir)
        print(json.dumps({"store": root, "from": source, "config_file": config_path(),
                          "mount_point": mount_point(root), "exists": os.path.isdir(root),
                          "work_dir": work or os.path.join(root, "tmp"), "work_dir_from": wsrc,
                          "work_dir_mount_point": mount_point(work or root)}, indent=2))
        return
    if a.cmd == "workdir":
        from .location import check_work, config_path, resolve_work, save_config
        if a.clear:
            save_config(work_dir=None)
            print(f"intermediate files go to <store>/tmp again (saved in {config_path()})")
        elif a.path:
            path = os.path.abspath(os.path.expanduser(a.path))
            work = check_work(path, "workdir", root, a.yes)
            save_config(work_dir=path)
            print(f"intermediate files will go to {work} (saved in {config_path()})")
        else:
            work, wsrc = resolve_work(a.work_dir)
            print(f"{work or os.path.join(root, 'tmp')} (from {wsrc})")
        return
    from .location import confirm, mount_point, system_mounts
    if a.cmd in ("init", "move"):
        target = root if a.cmd == "init" else os.path.abspath(os.path.expanduser(a.to))
        mnt = mount_point(target)
        if mnt in system_mounts():
            print(f"WARNING: {target} is on the system disk ({mnt}), not on a separate drive; "
                  f"{shutil.disk_usage(mnt).free / 1e9:.1f} GB free there.")
            if not confirm(f"{'Create the store' if a.cmd == 'init' else 'Move the store'} there anyway?",
                           a.yes):
                raise SystemExit("nothing done.")
    if a.cmd == "init":
        info = init_store(root, set_default=not a.no_default)
        print(f"store ready at {root} (mount point {info['mount_point']})"
              + ("" if a.no_default else "; saved as the default store"))
        return
    if a.cmd == "plan" and not os.path.isdir(root):
        from .shards import format_plan, plan_shards
        print(format_plan(plan_shards(a.pmin, a.pmax, a.shards, None, a.alpha)))
        return
    check_store(root, source, allow_mount_change=getattr(a, "force", False), assume_yes=a.yes,
                ask=a.cmd in ("run", "compact", "extract", "move", "merge"))
    if a.cmd == "move":
        with StoreLock(root, force=a.force):
            move_store(root, a.to, a.delete_source)
        return
    # Intermediate files (SQLite VACUUM, Python tempfile, unpacked shards during merge) go to
    # the work directory if one is set (e.g. a flash drive), else to the store's own disk.
    from .location import check_work, resolve_work
    work, wsrc = resolve_work(a.work_dir)
    tmp = os.path.join(root, "tmp")
    if work:
        tmp = check_work(work, wsrc, root, a.yes,
                         ask=a.cmd in ("run", "compact", "extract", "merge"))
    os.makedirs(tmp, exist_ok=True)
    # Python >= 3.14 starts workers through a Unix socket that multiprocessing creates in its temp
    # directory. FAT/exFAT flash drives cannot hold sockets (bind fails with EPERM), so fix that
    # directory on the system's temp dir (it is cached) before redirecting everything else.
    multiprocessing.util.get_temp_dir()
    os.environ["SQLITE_TMPDIR"] = os.environ["TMPDIR"] = tmp
    import tempfile
    tempfile.tempdir = tmp
    store = Store(root)
    setup_logging(store, a.verbose)
    if a.cmd == "status":
        lr = store.catalog.db.execute("SELECT value FROM info WHERE key='last_run'").fetchone()
        out = {"store": store.root, **store.catalog.counts(),
               "extractors": {k: v.version for k, v in EXTRACTORS.items()},
               "last_run": json.loads(lr[0]) if lr else None}
        if a.coverage:
            from .shards import coverage
            out["coverage"] = coverage(store)
        print(json.dumps(out, indent=2))
        return
    if a.cmd == "plan":
        from .shards import format_plan, plan_shards
        model = None
        if os.path.exists(os.path.join(store.root, "catalog.sqlite")):
            from .maintenance import fit_model
            model = fit_model(store)
        print(format_plan(plan_shards(a.pmin, a.pmax, a.shards, model, a.alpha)))
        return
    if a.cmd == "snapshot":
        from .shards import snapshot
        print(json.dumps(snapshot(store.root, a.to, a.name), indent=2))
        return
    if a.cmd == "estimate":
        from .maintenance import estimate_table
        print(estimate_table(store, [int(x) for x in a.ells.split(",") if x], _parse_sets(a.sets),
                             a.sets_pmax, _parse_caps(a.ell_pmax), a.jobs,
                             [int(x) for x in a.p.split(",")]))
        return
    if a.cmd == "export":
        from .export import export
        export(store, a.out, a.pmax, a.max_vertices)
        return
    with StoreLock(store.root, force=a.force):
        if a.cmd == "run":
            opts = {"ells": [int(x) for x in a.ells.split(",") if x],
                    "sets": _parse_sets(a.sets), "pmin": a.pmin, "pmax": a.pmax,
                    "sets_pmax": a.sets_pmax, "ell_pmax": _parse_caps(a.ell_pmax)}
            if a.family == "elliptic_gamma0":
                opts["levels"] = _parse_levels(a.levels)
            harvest(store, a.family, opts, a.jobs, _limits(a), a.retry_failed, a.max_tasks,
                    a.hours * 3600 if a.hours else None, a.keep_spectra,
                    int(a.max_store_gb * 1e9) or None, int(a.min_free_gb * 1e9) or None)
        elif a.cmd == "compact":
            from .maintenance import compact
            print(json.dumps(compact(store, a.keep_spectra, not a.no_vacuum), indent=2))
        elif a.cmd == "extract":
            extract(store, a.only.split(",") if a.only else None, _limits(a))
        elif a.cmd == "merge":
            from .shards import coverage, merge
            for src in a.sources:
                print(json.dumps(merge(store, src), indent=2))
            cov = coverage(store)
            print(json.dumps({"store": store.root, **store.catalog.counts(),
                              "p_ranges": cov["ranges"][:20]}, indent=2))


if __name__ == "__main__":
    main()

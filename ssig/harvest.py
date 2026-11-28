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
import signal
import sys
import time
import traceback
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait

from .catalog import Catalog
from .extractors import EXTRACTORS, run_extractors
from .families import get_family
from .sparse import SparseGraph, atomic_write_text, combine

log = logging.getLogger("ssig.harvest")

STORE_FORMAT = 1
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
            return SparseGraph.load(self.abspath(row["path"]))
        parts = [self.load_graph(self.catalog.graph(c)) for c in row["components"]]
        return combine(parts, row["id"], row["params"])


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
             extractor_limits: dict, have: list) -> dict:
    """Executed in a worker process. Writes matrix files; returns catalog rows."""
    t0 = time.perf_counter()
    fam = get_family(family_name, **family_options)
    by_id = {}

    def load(gid):
        if gid not in by_id:
            cat = Catalog(os.path.join(store_root, "catalog.sqlite"))  # read-only use
            row = cat.graph(gid)
            cat.close()
            by_id[gid] = SparseGraph.load(os.path.join(store_root, row["path"]))
        return by_id[gid]

    res = fam.run(payload, set(have), load)
    graph_rows, meta_rows = [], []
    for g in res.base:
        rel = fam.path_for(g)
        sha = g.save(os.path.join(store_root, rel))
        by_id[g.id] = g
        graph_rows.append({**g.params, "id": g.id, "family": fam.name, "kind": "base",
                           "params": g.params, "n": g.n, "nnz": g.nnz, "path": rel,
                           "sha256": sha})
        meta_rows += run_extractors(g, limits=extractor_limits)
    for c in res.composites:
        G = combine([by_id[i] if i in by_id else load(i) for i in c.components], c.id, c.params)
        graph_rows.append({**c.params, "id": c.id, "family": fam.name, "kind": "composite",
                           "params": c.params, "n": G.n, "nnz": G.nnz,
                           "components": c.components})
        meta_rows += run_extractors(G, limits=extractor_limits)
    return {"graphs": graph_rows, "metadata": meta_rows,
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
            max_tasks: int | None = None, stop_after_seconds: float | None = None) -> int:
    """Run tasks until exhausted, max_tasks, time limit or Ctrl-C. Returns tasks completed."""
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
    log.info("harvest start: family=%s options=%s jobs=%d store=%s",
             family_name, json.dumps(fam.options_json()), jobs, store.root)
    inflight = {}
    try:
        with ProcessPoolExecutor(jobs, initializer=_init_worker) as ex:
            while True:
                while (not stopping["flag"] and len(inflight) < 2 * jobs
                       and (max_tasks is None or completed + len(inflight) < max_tasks)
                       and (stop_after_seconds is None or time.time() - t_start < stop_after_seconds)):
                    t = next(todo, None)
                    if t is None:
                        break
                    have = sorted(existing & set(t.graph_ids))
                    fut = ex.submit(run_task, store.root, family_name, fam.options_json(),
                                    t.payload, extractor_limits, have)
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
                    cat.record(r["graphs"], r["metadata"], task_key=t.key)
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
    log.info("harvest stop: %d tasks completed; catalog %s", completed, cat.counts())
    return completed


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
        p.add_argument("--store", default=os.environ.get("SSIG_STORE", "~/ssig_store"),
                       help="store directory (default $SSIG_STORE or ~/ssig_store)")
        p.add_argument("-v", "--verbose", action="store_true")

    r = sub.add_parser("run", help="harvest graphs (resumable)")
    common(r)
    r.add_argument("--family", default="elliptic")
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

    e = sub.add_parser("extract", help="(re)compute missing / outdated / skipped metadata")
    common(e)
    e.add_argument("--only", default=None, help="comma-separated extractor names")
    e.add_argument("--limit", action="append", metavar="EXTRACTOR=N")
    e.add_argument("--force", action="store_true")

    s = sub.add_parser("status", help="summarise the store")
    common(s)

    x = sub.add_parser("export", help="write the website's data/index.json + graph files")
    common(x)
    x.add_argument("--out", default="data")
    x.add_argument("--pmax", type=int, default=2000)
    x.add_argument("--max-vertices", type=int, default=400,
                   help="write per-graph JSON only up to this size (index gets all)")

    a = ap.parse_args(argv)
    store = Store(a.store)
    setup_logging(store, a.verbose)
    if a.cmd == "status":
        print(json.dumps({"store": store.root, **store.catalog.counts(),
                          "extractors": {k: v.version for k, v in EXTRACTORS.items()}}, indent=2))
        return
    if a.cmd == "export":
        from .export import export
        export(store, a.out, a.pmax, a.max_vertices)
        return
    with StoreLock(store.root, force=a.force):
        if a.cmd == "run":
            opts = {"ells": [int(x) for x in a.ells.split(",") if x],
                    "sets": _parse_sets(a.sets), "pmin": a.pmin, "pmax": a.pmax,
                    "sets_pmax": a.sets_pmax}
            harvest(store, a.family, opts, a.jobs, _limits(a), a.retry_failed, a.max_tasks,
                    a.hours * 3600 if a.hours else None)
        elif a.cmd == "extract":
            extract(store, a.only.split(",") if a.only else None, _limits(a))


if __name__ == "__main__":
    main()

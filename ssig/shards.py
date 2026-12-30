"""Splitting a harvest across machines, and putting the pieces back together.

The catalog is one SQLite file with one writer, so parallel harvesters never
share a store. Instead each one gets its own *shard*: an ordinary store that
covers a disjoint range of primes p. Because one task is one prime and a prime's
pack file and catalog rows belong to that task alone, shards never conflict and
can be merged into any store afterwards.

    python -m ssig.harvest plan --pmin 24000 --pmax 300000 --shards 8
    python -m ssig.harvest snapshot --store SHARD --to shard.tar      # consistent copy
    python -m ssig.harvest merge shard0.tar shard1.tar ...            # into the default store

``plan``     splits [pmin, pmax] into ranges of about equal CPU time, using the
             cost model of ``estimate`` (fitted to an existing store when there
             is one, else cost ~ n^alpha with n ~ p/12, alpha = 1.1 measured).
``snapshot`` writes a tar of a store that is consistent even while a harvester
             is writing to it: the catalog is copied with SQLite's backup API
             first, then the pack files. Packs are only ever replaced atomically
             by a superset of themselves, so every pack a copied catalog row points
             to is in the tar. The tar is written to ``<to>.partial`` and renamed.
``merge``    copies graphs, metadata and task records from a store or snapshot
             tar into the destination store. Graphs already in the destination
             are skipped; metadata is taken when the destination lacks it or has a
             lower extractor version. Work is committed one prime at a time
             (pack file first, then its catalog rows), so a merge can be stopped
             and re-run.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import sqlite3
import tarfile
import tempfile
import time

import numpy as np

log = logging.getLogger("ssig.harvest")


# ---------------------------------------------------------------------- plan
def prime_costs(ps: np.ndarray, model: dict | None, alpha: float = 1.1) -> np.ndarray:
    """Relative cost of each prime's task. Uses the fitted time model when present."""
    from .maintenance import _n_vertices
    n = np.maximum(_n_vertices(ps).astype(float), 1.0)
    tm = (model or {}).get("time_singles")
    if tm:
        return tm["c"] * n ** tm["alpha"]
    return n ** alpha


def plan_shards(pmin: int, pmax: int, shards: int, model: dict | None = None,
                alpha: float = 1.1) -> list[dict]:
    """Split the primes in [pmin, pmax] into `shards` contiguous ranges of ~equal cost."""
    from .maintenance import _primes_upto
    if pmax < pmin:
        raise ValueError("pmax < pmin")
    ps = _primes_upto(pmax)
    ps = ps[ps >= pmin]
    if len(ps) == 0:
        return []
    shards = max(1, min(shards, len(ps)))
    cost = prime_costs(ps, model, alpha)
    cum = np.cumsum(cost)
    cuts = [0]
    for k in range(1, shards):
        i = int(np.searchsorted(cum, cum[-1] * k / shards))
        cuts.append(min(max(i, cuts[-1] + 1), len(ps) - (shards - k)))
    cuts.append(len(ps))
    out = []
    timed = bool((model or {}).get("time_singles"))
    for k in range(shards):
        a, b = cuts[k], cuts[k + 1]
        lo = int(pmin) if k == 0 else int(ps[a])
        hi = int(pmax) if k == shards - 1 else int(ps[b] - 1)
        row = {"index": k, "pmin": lo, "pmax": hi, "primes": int(b - a),
               "share": float(cost[a:b].sum() / cum[-1])}
        if timed:
            row["cpu_hours"] = float(cost[a:b].sum() / 3600)
        out.append(row)
    return out


def format_plan(rows: list[dict]) -> str:
    lines = ["# index\tpmin\tpmax\tprimes\tshare" + ("\tcpu_hours" if rows and "cpu_hours" in rows[0] else "")]
    for r in rows:
        line = f"{r['index']}\t{r['pmin']}\t{r['pmax']}\t{r['primes']}\t{r['share']:.4f}"
        if "cpu_hours" in r:
            line += f"\t{r['cpu_hours']:.2f}"
        lines.append(line)
    return "\n".join(lines)


# ------------------------------------------------------------------ snapshot
_SKIP = ("harvest.lock", "catalog.sqlite", "catalog.sqlite-wal", "catalog.sqlite-shm")


def snapshot(root: str, dest: str, arcname: str | None = None) -> dict:
    """Write a consistent tar of the store at root to dest (atomically)."""
    root = os.path.abspath(root)
    arcname = arcname or os.path.basename(root.rstrip(os.sep)) or "store"
    dest = os.path.abspath(dest)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    partial = dest + ".partial"
    t0 = time.time()
    with tempfile.TemporaryDirectory(dir=os.path.dirname(dest), prefix=".snap-") as tmp:
        cat_copy = os.path.join(tmp, "catalog.sqlite")
        src = sqlite3.connect(os.path.join(root, "catalog.sqlite"), timeout=120)
        dst = sqlite3.connect(cat_copy)
        with dst:
            src.backup(dst)
        dst.execute("PRAGMA journal_mode=DELETE")
        dst.close()
        src.close()
        files = 1
        with tarfile.open(partial, "w") as tar:
            tar.add(cat_copy, arcname=f"{arcname}/catalog.sqlite")
            for d, dirs, fs in os.walk(root):
                rel = os.path.relpath(d, root)
                if rel == ".":
                    dirs[:] = [x for x in dirs if x != "tmp"]
                dirs.sort()
                for f in sorted(fs):
                    if (rel == "." and f in _SKIP) or ".tmp-" in f or f.startswith(".write-test-"):
                        continue
                    try:
                        tar.add(os.path.join(d, f),
                                arcname=os.path.normpath(os.path.join(arcname, rel, f)))
                    except FileNotFoundError:  # a log rotated away meanwhile
                        continue
                    files += 1
        with open(partial, "rb+") as fh:
            os.fsync(fh.fileno())
    os.replace(partial, dest)
    info = {"tar": dest, "files": files, "bytes": os.path.getsize(dest),
            "seconds": round(time.time() - t0, 1)}
    log.info("snapshot: %s", info)
    return info


def extract_snapshot(tar_path: str, into: str) -> str:
    """Unpack a snapshot tar into the directory `into`; return the store root inside it."""
    os.makedirs(into, exist_ok=True)
    with tarfile.open(tar_path) as tar:
        try:
            tar.extractall(into, filter="data")
        except TypeError:  # Python < 3.12 without extraction filters
            for m in tar.getmembers():
                if m.name.startswith(("/", "..")) or ".." in m.name.split("/") or not (m.isfile() or m.isdir()):
                    raise ValueError(f"unsafe member in {tar_path}: {m.name}")
            tar.extractall(into)
    return find_store(into)


def find_store(d: str) -> str:
    if os.path.exists(os.path.join(d, "catalog.sqlite")):
        return d
    for e in sorted(os.listdir(d)):
        sub = os.path.join(d, e)
        if os.path.isdir(sub) and os.path.exists(os.path.join(sub, "catalog.sqlite")):
            return sub
    raise ValueError(f"no store (catalog.sqlite) found in {d}")


# --------------------------------------------------------------------- merge
def merge(store, source: str, log_every: int = 500) -> dict:
    """Merge a store directory or snapshot tar into `store` (a harvest.Store)."""
    if os.path.isfile(source):
        tmp_parent = tempfile.gettempdir()  # the work directory (see location.check_work)
        with tempfile.TemporaryDirectory(dir=tmp_parent, prefix="merge-") as tmp:
            log.info("merge: unpacking %s", source)
            return _merge_dir(store, extract_snapshot(source, tmp), source, log_every)
    return _merge_dir(store, find_store(os.path.abspath(source)), source, log_every)


def _merge_dir(store, src_root: str, label: str, log_every: int) -> dict:
    from .catalog import CATALOG_VERSION
    from .pack import add_to_pack, read_pack
    from .sparse import atomic_write_bytes

    if os.path.realpath(src_root) == os.path.realpath(store.root):
        raise ValueError("cannot merge a store into itself")
    db = store.catalog.db
    db.execute("ATTACH DATABASE ? AS s", (os.path.join(src_root, "catalog.sqlite"),))
    try:
        v = db.execute("SELECT value FROM s.info WHERE key='catalog_version'").fetchone()
        if v and int(v[0]) != CATALOG_VERSION:
            raise ValueError(f"{label}: catalog version {v[0]} != {CATALOG_VERSION}")
        cols = [r[1] for r in db.execute("PRAGMA main.table_info(graphs)")]
        scols = [r[1] for r in db.execute("PRAGMA s.table_info(graphs)")]
        if cols != scols:
            raise ValueError(f"{label}: graphs table columns differ")
        new = db.execute("SELECT p, id, kind, path FROM s.graphs WHERE id NOT IN "
                         "(SELECT id FROM main.graphs) ORDER BY p, kind, id").fetchall()
        groups: dict[int, list] = {}
        for p, gid, kind, path in new:
            groups.setdefault(p, []).append((gid, kind, path))
        collist = ",".join(cols)
        stats = {"source": label, "graphs_added": 0, "packs_copied": 0, "packs_merged": 0,
                 "metadata_rows": 0, "tasks": 0, "graphs_skipped":
                 db.execute("SELECT COUNT(*) FROM s.graphs").fetchone()[0] - len(new)}
        t0 = time.time()
        for i, (p, rows) in enumerate(sorted(groups.items())):
            # 1. files first: a pack whose rows are not committed is harmless
            by_file: dict[str, list[str]] = {}
            for gid, kind, path in rows:
                if kind == "base" and path:
                    by_file.setdefault(path.split("#")[0], []).append(gid)
            new_sha = {}
            for rel, gids in by_file.items():
                s_full, d_full = os.path.join(src_root, rel), os.path.join(store.root, rel)
                if not os.path.exists(s_full):
                    raise FileNotFoundError(f"{label}: {rel} is referenced but missing")
                if not os.path.exists(d_full):
                    with open(s_full, "rb") as fh:
                        atomic_write_bytes(d_full, fh.read())
                    stats["packs_copied"] += 1
                elif rel.endswith(".npz"):
                    pass  # format-1 file with this exact path already present
                else:
                    graphs = read_pack(s_full, gids)
                    sha, _ = add_to_pack(d_full, list(graphs.values()),
                                         {"family": next(iter(graphs.values())).family,
                                          "task": {"p": p}})
                    new_sha[rel] = sha
                    stats["packs_merged"] += 1
            # 2. catalog rows of this prime, one transaction
            ids = [r[0] for r in rows]
            q = ",".join("?" * len(ids))
            with db:
                db.execute(f"INSERT INTO main.graphs ({collist}) SELECT {collist} FROM s.graphs "
                           f"WHERE id IN ({q})", ids)
                for rel, sha in new_sha.items():
                    db.execute("UPDATE main.graphs SET sha256=? WHERE substr(path, 1, ?) = ?",
                               (sha, len(rel) + 1, rel + "#"))
                cur = db.execute(f"INSERT OR REPLACE INTO main.metadata SELECT * FROM s.metadata "
                                 f"WHERE graph_id IN ({q})", ids)
                stats["metadata_rows"] += cur.rowcount
            stats["graphs_added"] += len(ids)
            if log_every and (i + 1) % log_every == 0:
                log.info("merge %s: %d / %d primes, %d graphs (%.0fs)", label, i + 1,
                         len(groups), stats["graphs_added"], time.time() - t0)
        # 3. newer metadata for graphs that were already present
        with db:
            cur = db.execute(
                "INSERT OR REPLACE INTO main.metadata SELECT sm.* FROM s.metadata sm "
                "JOIN main.graphs g ON g.id = sm.graph_id "
                "LEFT JOIN main.metadata dm ON dm.graph_id = sm.graph_id AND dm.extractor = sm.extractor "
                "WHERE dm.version IS NULL OR dm.version < sm.version")
            stats["metadata_rows"] += cur.rowcount
            # 4. task records: 'done' wins over 'failed'; never overwrite a 'done'
            cur = db.execute(
                "INSERT OR REPLACE INTO main.tasks SELECT st.* FROM s.tasks st "
                "LEFT JOIN main.tasks dt ON dt.key = st.key "
                "WHERE dt.key IS NULL OR (dt.status <> 'done' AND st.status = 'done')")
            stats["tasks"] = cur.rowcount
    finally:
        db.execute("DETACH DATABASE s")
    stats["seconds"] = round(time.time() - t0, 1)
    log.info("merge: %s", json.dumps(stats))
    return stats


def coverage(store) -> dict:
    """Ranges of p present in the store, for a quick check after merging."""
    ps = [r[0] for r in store.catalog.db.execute("SELECT DISTINCT p FROM graphs ORDER BY p")]
    if not ps:
        return {"primes": 0, "ranges": []}
    from .maintenance import _primes_upto
    allp = set(_primes_upto(ps[-1]).tolist())
    have = set(ps)
    ranges, start, prev = [], None, None
    for q in sorted(allp):
        if q in have:
            if start is None:
                start = q
            prev = q
        elif start is not None:
            ranges.append([start, prev])
            start = None
    if start is not None:
        ranges.append([start, prev])
    return {"primes": len(ps), "ranges": ranges, "max_p": ps[-1]}


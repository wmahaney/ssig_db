"""Disk maintenance: migrate/compact a store, and project its size.

    python -m ssig.harvest compact  --store ~/ssig_store     # convert to packs, drop big spectra
    python -m ssig.harvest estimate --store ~/ssig_store     # size/time projection vs p
"""
from __future__ import annotations

import json
import logging
import math
import os
import shutil
from collections import defaultdict

import numpy as np

from .families import get_family
from .pack import add_to_pack

log = logging.getLogger("ssig.harvest")

# Fallback model constants, measured on packs near p = 20000 (bytes):
#   pack bytes ~ A_LABELS * n + B_BITS * (entries * log2 n / 8),  entries = n * sum(ell+1) / 2
A_LABELS = 4.6
C_FILE = 1500.0  # zip + LZMA headers per pack
B_BITS = 1.15
CATALOG_BYTES_PER_GRAPH = 1500.0  # metadata rows without stored spectra


# ------------------------------------------------------------------ compact
def compact(store, keep_spectra: int = 200, vacuum: bool = True) -> dict:
    """Move format-1 .npz matrices into packs, drop spectra of graphs with n > keep_spectra,
    and reclaim catalog space. Safe to interrupt and re-run."""
    from .harvest import dir_size, load_base
    cat = store.catalog
    before = dir_size(store.root)
    rows = cat.graphs("kind='base' AND instr(path, '#') = 0")
    groups = defaultdict(list)
    for r in rows:
        fam = get_family(r["family"])
        groups[(r["family"], fam.pack_path({"p": r["params"]["p"]}))].append(r)
    moved = 0
    for (family, rel), rs in sorted(groups.items(), key=lambda kv: kv[1][0]["p"]):
        graphs = [load_base(store.root, r["path"], r["id"]) for r in rs]
        sha, _ = add_to_pack(os.path.join(store.root, rel), graphs,
                             {"family": family, "task": {"p": rs[0]["p"]}})
        with cat.db:  # repoint rows, one transaction per pack
            for r in rs:
                cat.db.execute("UPDATE graphs SET path=?, sha256=? WHERE id=?",
                               (f"{rel}#{r['id']}", sha, r["id"]))
        for r in rs:  # delete old files only after the catalog points at the pack
            try:
                os.remove(os.path.join(store.root, r["path"]))
            except OSError:
                pass
        moved += len(rs)
        if moved and moved % 600 < len(rs):
            log.info("compact: %d / %d matrices moved into packs", moved, len(rows))
    _remove_empty_dirs(os.path.join(store.root, "graphs"))

    stripped = 0
    cur = cat.db.execute("SELECT m.graph_id, m.data FROM metadata m JOIN graphs g ON g.id=m.graph_id "
                         "WHERE m.extractor='spectral' AND g.n_vertices > ? "
                         "AND instr(m.data, '\"eigenvalues\"') > 0", (keep_spectra,))
    batch = []
    for gid, data in cur.fetchall():
        d = json.loads(data)
        d.pop("eigenvalues", None)
        batch.append((json.dumps(d), gid))
        if len(batch) >= 2000:
            stripped += _write_meta(cat, batch)
            batch = []
    stripped += _write_meta(cat, batch)

    cat.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    vac = False
    if vacuum:
        size = os.path.getsize(os.path.join(store.root, "catalog.sqlite"))
        if shutil.disk_usage(store.root).free > 2 * size:
            cat.db.execute("VACUUM")
            vac = True
        else:
            log.warning("compact: not enough free space to VACUUM the catalog; skipped")
    info_path = os.path.join(store.root, "STORE.json")
    if moved or not rows:
        from .harvest import STORE_FORMAT
        from .sparse import atomic_write_text
        info = json.load(open(info_path)) if os.path.exists(info_path) else {}
        info["store_format"] = STORE_FORMAT
        atomic_write_text(info_path, json.dumps(info, indent=2))
    after = dir_size(store.root)
    out = {"matrices_moved": moved, "spectra_stripped": stripped, "vacuumed": vac,
           "bytes_before": before, "bytes_after": after}
    log.info("compact: %s", out)
    return out


def _write_meta(cat, batch):
    if batch:
        with cat.db:
            cat.db.executemany("UPDATE metadata SET data=? WHERE graph_id=? AND extractor='spectral'",
                               batch)
    return len(batch)


def _remove_empty_dirs(root):
    if not os.path.isdir(root):
        return
    for d, _, _ in sorted(os.walk(root), key=lambda t: -len(t[0])):
        try:
            os.rmdir(d)
        except OSError:
            pass


# ----------------------------------------------------------------- estimate
def _primes_upto(n: int) -> np.ndarray:
    s = np.ones(n + 1, dtype=bool)
    s[:2] = False
    for i in range(2, int(n ** 0.5) + 1):
        if s[i]:
            s[i * i::i] = False
    return np.nonzero(s)[0]


def _n_vertices(p: np.ndarray) -> np.ndarray:
    """Silverman AEC V.4.1(c)."""
    extra = np.select([p % 12 == 1, p % 12 == 5, p % 12 == 7, p % 12 == 11], [0, 1, 1, 2], 1)
    return np.where(p <= 3, 1, p // 12 + extra)


def fit_model(store) -> dict:
    """Fit pack-size and time models from the store (fallback: built-in constants)."""
    cat = store.catalog
    sizes, X = [], []
    rows = cat.db.execute("SELECT detail FROM tasks WHERE status='done' AND detail IS NOT NULL")
    times = []
    for (d,) in rows.fetchall():
        try:
            d = json.loads(d)
        except ValueError:
            continue
        if d["payload"].get("N", 1) != 1:
            continue  # the model is for N = 1; level-N tasks have psi(N) times the vertices
        p = d["payload"]["p"]
        n = int(_n_vertices(np.array([p]))[0])
        if d.get("bytes", 0) > 0 and n > 50:
            deg = sum(l + 1 for l in d["payload"]["ells"] if l != p)
            sizes.append(d["bytes"])
            X.append([1.0, n, n * deg / 2 * math.log2(n) / 8])
        if d.get("seconds") and n > 500:
            times.append((n, d["seconds"], len(d["payload"]["sets"])))
    model = {"A_labels": A_LABELS, "B_bits": B_BITS, "source": "built-in"}
    if len(sizes) >= 20:
        coef, *_ = np.linalg.lstsq(np.array(X), np.array(sizes, dtype=float), rcond=None)
        if coef[2] > 0:
            model.update(C_file=float(coef[0]), A_labels=float(coef[1]), B_bits=float(coef[2]),
                         source="fitted")
    ng = cat.db.execute("SELECT COUNT(*) FROM graphs").fetchone()[0]
    cbytes = sum(os.path.getsize(os.path.join(store.root, "catalog.sqlite" + s))
                 for s in ("", "-wal") if os.path.exists(os.path.join(store.root, "catalog.sqlite" + s)))
    model["catalog_bytes_per_graph"] = cbytes / ng if ng > 100 else CATALOG_BYTES_PER_GRAPH
    # seconds per task ~ c * n^alpha (separately with / without composite sets)
    for key, sel in (("time_with_sets", lambda s: s > 0), ("time_singles", lambda s: s == 0)):
        t = [(n, s) for n, s, k in times if sel(k)]
        if len(t) >= 50:
            ln = np.log([x[0] for x in t])
            ls = np.log([max(x[1], 1e-3) for x in t])
            alpha, logc = np.polyfit(ln, ls, 1)
            if 0.8 <= alpha <= 3.5:  # otherwise the timings are too noisy to extrapolate
                model[key] = {"c": float(math.exp(logc)), "alpha": float(alpha)}
    return model


def project(model: dict, pmax: int, ells, sets, sets_pmax, ell_pmax=None, jobs: int = 1,
            pmin: int = 2) -> dict:
    ell_pmax = ell_pmax or {}
    ps = _primes_upto(pmax)
    ps = ps[ps >= pmin]
    n = _n_vertices(ps).astype(float)
    deg = np.zeros_like(n)
    ngraphs = np.zeros_like(n)
    for l in ells:
        on = (ps != l) & (ps <= ell_pmax.get(l, pmax))
        deg += on * (l + 1)
        ngraphs += on
    with_sets = ps <= (sets_pmax if sets_pmax is not None else pmax)
    nsets = np.zeros_like(n)
    for s in sets:
        nsets += with_sets & np.all([ps <= ell_pmax.get(l, pmax) for l in s], axis=0)
    ngraphs += nsets
    bits = n * deg / 2 * np.log2(np.maximum(n, 2)) / 8
    pack = (model.get("C_file", C_FILE) + model["A_labels"] * n) * (deg > 0) + model["B_bits"] * bits
    cat = model["catalog_bytes_per_graph"] * ngraphs
    out = {"primes": int(len(ps)), "graphs": int(ngraphs.sum()),
           "pack_bytes": float(pack.sum()), "catalog_bytes": float(cat.sum())}
    out["total_bytes"] = out["pack_bytes"] + out["catalog_bytes"]
    if "time_singles" in model:
        ts, tw = model["time_singles"], model.get("time_with_sets", model["time_singles"])
        sec = np.where(nsets > 0, tw["c"] * n ** tw["alpha"], ts["c"] * n ** ts["alpha"])
        out["cpu_hours"] = float(sec.sum() / 3600)
        out["wall_hours"] = out["cpu_hours"] / max(jobs, 1)
    return out


def estimate_table(store, ells, sets, sets_pmax, ell_pmax, jobs, pmaxes) -> str:
    model = fit_model(store)
    lines = [f"model: {json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in model.items()})}",
             f"{'p <=':>9} {'primes':>7} {'graphs':>9} {'matrices':>10} {'catalog':>10} {'total':>10}"
             + ("  wall hours" if "time_singles" in model else "")]
    for P in pmaxes:
        r = project(model, P, ells, sets, sets_pmax, ell_pmax, jobs)
        line = (f"{P:>9} {r['primes']:>7} {r['graphs']:>9} {r['pack_bytes'] / 1e9:>8.2f}GB "
                f"{r['catalog_bytes'] / 1e9:>8.2f}GB {r['total_bytes'] / 1e9:>8.2f}GB")
        if "wall_hours" in r:
            line += f"  {r['wall_hours']:>10.1f}"
        lines.append(line)
    return "\n".join(lines)

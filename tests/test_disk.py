"""Packs, disk budget, caps, compaction and size projection."""
import json
import os

import numpy as np
import pytest
import scipy.sparse as sp

from ssig.extractors import run_extractors
from ssig.families import get_family
from ssig.harvest import Store, dir_size, harvest, load_base
from ssig.maintenance import compact, fit_model, project
from ssig.pack import read_pack, write_pack
from ssig.sparse import SparseGraph


def _base(p, ells=(2, 3, 5, 7, 11, 13)):
    return get_family("elliptic").run({"p": p, "ells": list(ells), "sets": []}).base


@pytest.mark.parametrize("p", [2, 3, 11, 37, 1009, 4001])
def test_pack_roundtrip(tmp_path, p):
    gs = _base(p)
    write_pack(str(tmp_path / "x.ssgpack"), gs)
    back = read_pack(str(tmp_path / "x.ssgpack"))
    for g in gs:
        h = back[g.id]
        assert (h.A != g.A).nnz == 0
        assert np.array_equal(h.labels, g.labels) and np.array_equal(h.weights, g.weights)
        assert h.params == g.params


def test_pack_upper_triangle_and_full_fallback(tmp_path):
    g = _base(1009, (3,))[0]
    # a matrix without the weighted symmetry must be stored in full and still round-trip
    A = sp.csr_matrix(np.array([[0, 2, 0], [0, 0, 2], [1, 1, 0]], dtype=np.int32))
    h = SparseGraph("x", "test", {"p": 5}, A, np.zeros((3, 2), np.int64), np.ones(3, np.int64))
    write_pack(str(tmp_path / "a.ssgpack"), [g])
    write_pack(str(tmp_path / "b.ssgpack"), [h])
    from ssig.pack import read_meta
    assert read_meta(str(tmp_path / "a.ssgpack"))["graphs"][g.id]["encoding"] == "ut"
    assert read_meta(str(tmp_path / "b.ssgpack"))["graphs"]["x"]["encoding"] == "full"
    assert (read_pack(str(tmp_path / "b.ssgpack"))["x"].A != A).nnz == 0


def test_pack_smaller_than_npz(tmp_path):
    gs = _base(10007)
    _, b = write_pack(str(tmp_path / "x.ssgpack"), gs)
    old = sum(len(g.to_bytes()) for g in gs)
    assert b < old / 3


OPTS = {"ells": [2, 3, 5], "sets": [[2, 3]], "pmin": 2, "pmax": 400, "sets_pmax": None}


def test_budget_stops_cleanly(tmp_path):
    store = Store(str(tmp_path))
    harvest(store, "elliptic", OPTS, jobs=2, max_tasks=10)
    size = dir_size(store.root)
    n = harvest(store, "elliptic", OPTS, jobs=2, max_store_bytes=size + 30_000)
    assert 0 < n < 70  # stopped before all 78 primes <= 400
    assert dir_size(store.root) <= size + 30_000 + 200_000  # catalog page granularity
    # the stopped run is consistent and resumable
    assert harvest(store, "elliptic", OPTS, jobs=2) > 0
    assert store.catalog.counts()["max_p"] == 397


def test_min_free_floor(tmp_path):
    import shutil
    store = Store(str(tmp_path))
    free = shutil.disk_usage(store.root).free
    assert harvest(store, "elliptic", OPTS, jobs=1, min_free_bytes=free + 10**9) == 0


def test_ell_caps(tmp_path):
    store = Store(str(tmp_path))
    harvest(store, "elliptic", {**OPTS, "ell_pmax": {5: 100, 3: 200}}, jobs=2)
    ids = {r["id"] for r in store.catalog.graphs()}
    assert "d1.N1.p97.L5" in ids and "d1.N1.p101.L5" not in ids
    assert "d1.N1.p199.L2-3" in ids and "d1.N1.p211.L2-3" not in ids
    assert "d1.N1.p397.L2" in ids


def test_capped_forever_run_terminates():
    fam = get_family("elliptic", ells=[2], sets=[], pmax=None, ell_pmax={2: 50})
    assert [t.payload["p"] for t in fam.tasks()][-1] == 47


def test_keep_spectra(tmp_path):
    store = Store(str(tmp_path))
    harvest(store, "elliptic", {**OPTS, "pmax": 1300, "pmin": 1200}, jobs=2, keep_spectra=50)
    for r in store.catalog.graphs():
        sp_ = store.catalog.metadata(r["id"])["spectral"]["data"]
        assert ("eigenvalues" in sp_) == (r["n"] <= 50)
        assert sp_["lambda2"] is not None


def _old_store(root, pmax=300):
    """A format-1 store as written by the first harvester (one .npz per graph)."""
    store = Store(root)
    fam = get_family("elliptic")
    for p in [q for q in range(2, pmax) if all(q % d for d in range(2, int(q ** .5) + 1))]:
        res = fam.run({"p": p, "ells": [2, 3], "sets": []})
        rows, meta = [], []
        for g in res.base:
            rel = f"graphs/d1/N1/000/p{p}/{g.id}.npz"
            sha = g.save(os.path.join(root, rel))
            rows.append({**g.params, "id": g.id, "family": "elliptic", "kind": "base",
                         "params": g.params, "n": g.n, "nnz": g.nnz, "path": rel, "sha256": sha})
            meta += run_extractors(g)
        store.catalog.record(rows, meta, task_key=f"elliptic:p={p}")
    return store


def test_compact_migrates_old_store(tmp_path):
    store = _old_store(str(tmp_path))
    before = {r["id"]: store.load_graph(r).A.toarray() for r in store.catalog.graphs()}
    out = compact(store, keep_spectra=10)
    assert out["matrices_moved"] == len(before)
    assert not os.path.exists(tmp_path / "graphs")
    for r in store.catalog.graphs():
        assert "#" in r["path"]
        assert np.array_equal(store.load_graph(r).A.toarray(), before[r["id"]])
        has = "eigenvalues" in store.catalog.metadata(r["id"])["spectral"]["data"]
        assert has == (r["n"] <= 10)
    assert out["bytes_after"] < out["bytes_before"]
    assert compact(store)["matrices_moved"] == 0  # idempotent
    # and harvesting continues on the migrated store
    assert harvest(store, "elliptic", {"ells": [2, 3], "sets": [], "pmin": 2, "pmax": 400,
                                       "sets_pmax": None}, jobs=2) == 16


def test_projection(tmp_path):
    store = Store(str(tmp_path))
    harvest(store, "elliptic", {**OPTS, "pmax": 1500}, jobs=2)
    m = fit_model(store)
    assert 0.5 < m["B_bits"] < 3
    small = project(m, 1500, [2, 3, 5], [[2, 3]], None)
    big = project(m, 100000, [2, 3, 5], [[2, 3]], None)
    actual = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(tmp_path / "packs")
                 for f in fs)
    assert 0.5 < small["pack_bytes"] / actual < 2
    assert big["total_bytes"] > 100 * small["total_bytes"]
    capped = project(m, 100000, [2, 3, 5], [[2, 3]], None, ell_pmax={5: 10000})
    assert capped["pack_bytes"] < big["pack_bytes"]

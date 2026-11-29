"""Tests for the store: sparse format, catalog, families, extractors, harvester."""
import json
import os

import numpy as np
import pytest

from ssig.catalog import Catalog
from ssig.extractors import EXTRACTORS, run_extractors
from ssig.families import FAMILIES, get_family
from ssig.graph import build_graph, invariants
from ssig.harvest import Store, extract, harvest
from ssig.sparse import SparseGraph, combine


def _graph(p=37, ells=(2,)):
    fam = get_family("elliptic", ells=list(ells))
    return fam.run({"p": p, "ells": list(ells), "sets": []}).base


def test_sparse_roundtrip(tmp_path):
    g = _graph(101)[0]
    path = tmp_path / "x" / "g.npz"
    sha = g.save(str(path))
    assert len(sha) == 64 and not [f for f in os.listdir(path.parent) if "tmp" in f]
    h = SparseGraph.load(str(path))
    assert h.id == g.id and h.params == g.params
    assert (h.A != g.A).nnz == 0 and np.array_equal(h.labels, g.labels)
    assert h.neighbour_lists() == g.neighbour_lists()


@pytest.mark.parametrize("p,ell", [(37, 2), (101, 3), (431, 5), (1009, 2)])
def test_sparse_matches_reference(p, ell):
    """The family module reproduces the reference builder exactly."""
    G = build_graph(p, ell)
    g = get_family("elliptic").run({"p": p, "ells": [ell], "sets": []}).base[0]
    assert g.neighbour_lists() == G.adjacency
    assert [tuple(x) for x in g.labels.tolist()] == G.vertices
    inv, ex = invariants(G)
    md = {m["extractor"]: m["data"] for m in run_extractors(g)}
    for k in ("num_vertices", "num_edges", "num_loops", "num_multi_edges", "num_fp_vertices"):
        assert md["basic"][k] == inv[k]
    assert md["distance"]["diameter"] == inv["diameter"]
    assert md["girth"]["girth"] == inv["girth"]
    assert abs(md["spectral"]["lambda2"] - inv["lambda2"]) < 1e-8
    assert md["hecke"]["charpoly_factor_degrees"] == inv["charpoly_factor_degrees"]


def test_combine_is_sum():
    gs = _graph(37, (2, 3))
    G = combine(gs, "c", {"L": [2, 3]})
    assert (G.A - (gs[0].A + gs[1].A)).nnz == 0 and G.degree == 7


def test_arpack_agrees_with_dense(monkeypatch):
    from ssig.extractors import spectral
    g = _graph(2003)[0]
    dense = spectral.spectral(g)
    monkeypatch.setattr(spectral, "DENSE_MAX", 10)
    sparse = spectral.spectral(g)
    assert sparse["spectrum_method"] == "arpack"
    assert abs(sparse["lambda2"] - dense["lambda2"]) < 1e-6


def test_extractor_skips_above_limit():
    g = _graph(1009)[0]
    out = run_extractors(g, ["hecke"], {"hecke": 10})[0]["data"]
    assert "skipped" in out


def test_registry():
    assert "elliptic" in FAMILIES
    assert {"basic", "spectral", "distance", "girth", "hecke"} <= set(EXTRACTORS)


def test_harvest_resume_and_incremental(tmp_path):
    store = Store(str(tmp_path))
    opts = {"ells": [2, 3], "sets": [], "pmin": 2, "pmax": 60, "sets_pmax": None}
    n1 = harvest(store, "elliptic", opts, jobs=2, max_tasks=5)
    assert n1 == 5
    n2 = harvest(store, "elliptic", opts, jobs=2)  # resumes, does the rest
    assert n2 == 17 - 5  # 17 primes <= 60
    assert harvest(store, "elliptic", opts, jobs=2) == 0  # nothing left
    c = store.catalog.counts()
    assert c["base"] == 2 * 17 - 2  # p = 2, 3 have no ell = 2 resp. 3 graph
    # incremental: adding a degree and a set computes only the new graphs
    opts2 = {**opts, "ells": [2, 3, 5], "sets": [[2, 3]]}
    harvest(store, "elliptic", opts2, jobs=2)
    rows = store.catalog.graphs("p = 37")
    assert sorted(r["id"] for r in rows) == ["d1.N1.p37.L2", "d1.N1.p37.L2-3", "d1.N1.p37.L3",
                                              "d1.N1.p37.L5"]
    comp = store.catalog.graph("d1.N1.p37.L2-3")
    G = store.load_graph(comp)
    assert G.degree == 7
    md = store.catalog.metadata("d1.N1.p37.L2-3")
    assert md["spectral"]["data"]["eigenvalues"] == [7.0, 1.0, -5.0]
    # every base row points at an existing file with the recorded checksum
    import hashlib
    for r in store.catalog.graphs("kind='base'"):
        b = open(store.abspath(r["path"].split("#")[0]), "rb").read()
        assert hashlib.sha256(b).hexdigest() == r["sha256"]


def test_extract_fills_skipped(tmp_path):
    store = Store(str(tmp_path))
    opts = {"ells": [2], "sets": [], "pmin": 2, "pmax": 200, "sets_pmax": None}
    harvest(store, "elliptic", opts, jobs=1, extractor_limits={"hecke": 5})
    skipped = [r for r in store.catalog.graphs()
               if "skipped" in store.catalog.metadata(r["id"])["hecke"]["data"]]
    assert skipped
    extract(store, ["hecke"], {"hecke": 400})
    for r in skipped:
        assert "charpoly_factor_degrees" in store.catalog.metadata(r["id"])["hecke"]["data"]


def test_export_matches_schema(tmp_path):
    jsonschema = pytest.importorskip("jsonschema")
    store = Store(str(tmp_path / "s"))
    harvest(store, "elliptic", {"ells": [2, 3], "sets": [[2, 3]], "pmin": 2, "pmax": 100,
                                "sets_pmax": None}, jobs=2)
    from ssig.export import export
    out = tmp_path / "data"
    n = export(store, str(out), 100)
    doc = json.load(open(out / "index.json"))
    assert doc["count"] == n == len(doc["entries"])
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    schema = json.load(open(os.path.join(root, "schema", "entry.schema.json")))
    v = jsonschema.Draft202012Validator(schema)
    for e in doc["entries"]:
        v.validate(e)
        assert os.path.exists(tmp_path / e["graph_file"])

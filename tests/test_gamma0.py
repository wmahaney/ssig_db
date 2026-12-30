"""Tests for Gamma0(N) level structure graphs (ssig/gamma0.py, family elliptic_gamma0).

Sources for the expected values are in docs/MATH.md ("Level structure").
"""
import json
import os
from fractions import Fraction
from math import gcd

import flint
import numpy as np
import pytest

from ssig.families import FAMILIES, get_family
from ssig.field import Fp2, encode
from ssig.gamma0 import (Curve, eichler_class_number, expected_vertices, gamma0_graphs, genus_X0,
                         j_invariant, model, psi)
from ssig.graph import ell_adjacency
from ssig.harvest import Store, _parse_levels, harvest
from ssig.supersingular import supersingular_js

LEVELS = list(range(2, 13))


def _matrix(rows, n):
    A = np.zeros((n, n), dtype=np.int64)
    for i, r in enumerate(rows):
        for k in r:
            A[i, k] += 1
    return A


def _spectrum(A, w):
    w = np.asarray(w, dtype=float)
    S = A * np.sqrt(w[None, :] / w[:, None])
    return np.sort(np.linalg.eigvalsh((S + S.T) / 2))[::-1]


def _ells(p, N, cand=(2, 3, 5, 7)):
    return [l for l in cand if l != p and N % l]


# ------------------------------------------------------------ arithmetic
def test_psi_and_genus_known_values():
    assert [psi(N) for N in range(1, 13)] == [1, 3, 4, 6, 6, 12, 8, 12, 12, 18, 12, 24]
    # genus of X_0(M): classical table (e.g. Diamond-Shurman §3.1; LMFDB modular curves)
    known = {1: 0, 2: 0, 11: 1, 14: 1, 15: 1, 22: 2, 23: 2, 25: 0, 27: 1, 30: 3, 32: 1, 36: 1,
             37: 2, 49: 1, 64: 3, 100: 7}
    assert {M: genus_X0(M) for M in known} == known


def test_two_class_number_formulas_agree():
    """1 + dim S_2(Gamma0(pN))^{p-new} (genus formula) = Eichler's class number formula."""
    for p in [q for q in range(5, 400) if flint.fmpz(q).is_prime()]:
        for N in range(1, 61):
            if gcd(N, p) == 1:
                assert expected_vertices(p, N) == eichler_class_number(p, N), (p, N)


# ------------------------------------------------------------ curves
@pytest.mark.parametrize("p", [5, 7, 13, 37, 101])
def test_models_and_subgroup_counts(p):
    F = Fp2(p)
    for j in supersingular_js(p):
        a, b = model(F, j)
        assert j_invariant(F, a, b) == j
        E = Curve(F, a, b)
        for n in (2, 3, 4, 5, 7, 8, 9, 11, 13):
            if n % p == 0:
                continue
            hs = E.cyclic_subgroups(n)
            assert len(hs) == psi(n) and len({str(h) for h in hs}) == psi(n)
            assert all(h.degree() == n // 2 for h in hs)
            # every kernel polynomial divides the n-torsion polynomial
            D = E.torsion_x_poly(n)
            assert all((D % h).is_zero() for h in hs)


@pytest.mark.parametrize("p,ell", [(5, 2), (5, 3), (7, 5), (37, 2), (37, 7), (61, 3), (101, 11),
                                   (101, 13)])
def test_velu_codomains_match_modular_polynomial(p, ell):
    """The multiset of j(E/K) over the ell+1 kernels K equals the roots of Phi_ell(j, Y)."""
    F = Fp2(p)
    js = supersingular_js(p)
    ref = ell_adjacency(p, ell, js)
    idx = {encode(j): i for i, j in enumerate(js)}
    for i, j in enumerate(js):
        E = Curve(F, *model(F, j))
        got = sorted(idx[encode(j_invariant(F, *E.velu(h, ell)[:2]))]
                     for h in E.cyclic_subgroups(ell))
        assert got == ref[i]


# ------------------------------------------------------------ graphs
@pytest.mark.parametrize("p", [5, 7, 11, 13, 37, 61])
@pytest.mark.parametrize("N", LEVELS)
def test_gamma0_graph_invariants(p, N):
    if gcd(N, p) != 1:
        pytest.skip("N not coprime to p")
    ells = _ells(p, N)
    labels, w, rows, info = gamma0_graphs(p, N, ells, check=True)
    n = len(labels)
    # vertex count: modular forms / Eichler class number, independent of the computation
    assert n == expected_vertices(p, N) == eichler_class_number(p, N)
    # Eichler mass formula for level N
    assert sum(Fraction(1, x) for x in w) == Fraction((p - 1) * psi(N), 12)
    assert labels == sorted(labels, key=lambda r: (r[1], r[0], r)) and len({tuple(r) for r in labels}) == n
    assert len(labels[0]) == 2 + 2 * sum(info["label_degrees"])
    # forgetting C gives the N = 1 graph
    js = supersingular_js(p)
    jidx = {encode(j): i for i, j in enumerate(js)}
    proj = [jidx[(r[0], r[1])] for r in labels]
    W = np.asarray(w)
    mats = {}
    for ell in ells:
        assert all(len(r) == ell + 1 for r in rows[ell])
        ref = ell_adjacency(p, ell, js)
        for v, r in enumerate(rows[ell]):
            assert sorted(proj[k] for k in r) == ref[proj[v]]
        A = mats[ell] = _matrix(rows[ell], n)
        WA = A * W[None, :]
        assert np.array_equal(WA, WA.T)  # w_{v'} A_{vv'} = w_v A_{v'v}
        ev = _spectrum(A, w)
        assert abs(ev[0] - (ell + 1)) < 1e-8
        if n > 1:
            assert ev[1] < ell + 1 - 1e-8  # connected
            assert np.max(np.abs(ev[1:])) <= 2 * np.sqrt(ell) + 1e-8  # Ramanujan (Deligne)
    for l1 in ells:  # Hecke operators commute
        for l2 in ells:
            assert np.array_equal(mats[l1] @ mats[l2], mats[l2] @ mats[l1])


@pytest.mark.parametrize("p,N,M", [(7, 12, 4), (7, 12, 3), (7, 12, 6), (11, 8, 4), (11, 8, 2),
                                   (11, 9, 3), (13, 10, 5), (13, 6, 1), (37, 4, 2)])
def test_lower_level_divides_charpoly(p, N, M):
    """(E, C) -> (E, (N/M) C) intertwines the graphs, so det(x - A_M) divides det(x - A_N)."""
    ell = _ells(p, N)[-1]

    def cp(level):
        if level == 1:
            A = _matrix(ell_adjacency(p, ell, supersingular_js(p)), len(supersingular_js(p)))
        else:
            labels, _, rows, _ = gamma0_graphs(p, level, [ell])
            A = _matrix(rows[ell], len(labels))
        return flint.fmpz_mat(A.shape[0], A.shape[0], [int(x) for x in A.flatten()]).charpoly()

    big, small = cp(N), cp(M)
    q, r = divmod(big, small)
    assert r == 0


@pytest.mark.parametrize("p,N,expected", [
    # eigenvalues = ell+1 and a_ell(f) for f in S_2(Gamma0(pN))^{p-new}; a_ell from Cremona's tables
    (7, 2, {3: [4, -2], 5: [6, 0]}),              # 14a
    (5, 3, {2: [3, -1], 7: [8, 0]}),              # 15a
    (5, 4, {3: [4, -2], 7: [8, 2]}),              # 20a
    (7, 3, {2: [3, -1], 5: [6, -2]}),             # 21a
    (11, 2, {3: [4, -1, -1], 5: [6, 1, 1]}),      # 11a twice (old at 2), no newform of level 22
    (5, 6, {7: [8, 0, 0, -4]}),                   # 30a, and 15a twice
])
def test_hecke_eigenvalues(p, N, expected):
    labels, w, rows, _ = gamma0_graphs(p, N, sorted(expected))
    for ell, ev in expected.items():
        got = _spectrum(_matrix(rows[ell], len(labels)), w)
        assert np.allclose(got, sorted(ev, reverse=True), atol=1e-8)


def test_argument_checks():
    for bad in [(3, 2, [5]), (7, 7, [2]), (7, 6, [2]), (7, 5, [7]), (7, 5, [4])]:
        with pytest.raises(ValueError):
            gamma0_graphs(*bad)


# ------------------------------------------------------------ family / store
def test_family_tasks():
    assert "elliptic_gamma0" in FAMILIES
    fam = get_family("elliptic_gamma0", levels=[2, 4, 6, 7, 9], ells=[2, 3, 5], sets=[[2, 3], [3, 5]],
                     pmin=2, pmax=11)
    tasks = list(fam.tasks())
    assert [t.sort_key for t in tasks] == sorted(t.sort_key for t in tasks)
    got = {t.key: set(t.graph_ids) for t in tasks}
    assert not any(":p=2" in k or ":p=3" in k for k in got)  # p >= 5
    assert "elliptic_gamma0:N=7:p=7" not in got  # N = p
    assert got["elliptic_gamma0:N=6:p=7"] == {"d1.N6.p7.L5"}  # 2, 3 divide N
    assert got["elliptic_gamma0:N=4:p=7"] == {"d1.N4.p7.L3", "d1.N4.p7.L5", "d1.N4.p7.L3-5"}
    assert got["elliptic_gamma0:N=9:p=5"] == {"d1.N9.p5.L2"}  # 3 | N, 5 = p
    assert _parse_levels("2-5,9,12") == [2, 3, 4, 5, 9, 12]
    with pytest.raises(ValueError):
        get_family("elliptic_gamma0", levels=[1])


def test_harvest_export_and_incremental(tmp_path):
    from ssig.pack import read_pack
    store = Store(str(tmp_path / "s"))
    opts = {"levels": [4, 6], "ells": [5], "sets": [], "pmin": 5, "pmax": 13, "sets_pmax": None}
    harvest(store, "elliptic_gamma0", opts, jobs=1)
    harvest(store, "elliptic_gamma0", {**opts, "ells": [5, 7], "sets": [[5, 7]]}, jobs=1)
    rows = {r["id"]: r for r in store.catalog.graphs()}
    assert {"d1.N4.p13.L5", "d1.N4.p13.L7", "d1.N4.p13.L5-7", "d1.N6.p11.L7"} <= set(rows)
    assert "d1.N4.p5.L5" not in rows and "d1.N6.p7.L7" not in rows
    r = rows["d1.N6.p13.L7"]
    assert (r["N"], r["level_structure"], r["n"]) == (6, "Gamma0", expected_vertices(13, 6))
    pack = read_pack(store.abspath(r["path"].split("#")[0]))
    assert set(pack) == {"d1.N6.p13.L5", "d1.N6.p13.L7"}  # both degrees share one vertex list
    labels, w, nb, info = gamma0_graphs(13, 6, [7])
    g = pack["d1.N6.p13.L7"]
    assert g.neighbour_lists() == nb[7] and g.labels.tolist() == labels and g.weights.tolist() == w
    assert g.label_kind == "Fp2+Gamma0" and g.extra["prime_powers"] == [2, 3]
    md = store.catalog.metadata("d1.N4.p13.L5-7")
    assert md["basic"]["data"]["degree"] == 14
    assert abs(md["basic"]["data"]["mass"] - 6.0) < 1e-12  # (p-1) psi(4) / 12
    assert md["spectral"]["data"]["within_hecke_bound"]

    jsonschema = pytest.importorskip("jsonschema")
    from ssig.export import export
    out = tmp_path / "data"
    export(store, str(out), 100)
    doc = json.load(open(out / "index.json"))
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    v = jsonschema.Draft202012Validator(json.load(open(os.path.join(root, "schema", "entry.schema.json"))))
    for e in doc["entries"]:
        v.validate(e)
    G = json.load(open(out / "graphs/d1/N6/p13/L7.json"))
    assert G["level"]["prime_powers"] == [2, 3] and G["vertices"] == labels
    assert G["level_structure"] == "Gamma0" and G["adjacency_by_ell"]["7"] == nb[7]

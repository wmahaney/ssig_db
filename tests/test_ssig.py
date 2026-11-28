"""Sanity checks against independent, published facts."""
import math

import pytest

from ssig.graph import build_graph, invariants
from ssig.modpoly import modular_polynomial
from ssig.supersingular import expected_count, supersingular_js
from ssig.field import encode

PRIMES = [p for p in range(2, 400) if all(p % q for q in range(2, int(p ** .5) + 1))]


def test_phi2_known():
    # Phi_2, e.g. Silverman, Advanced Topics, Ch. II exercise / Cox Prop. 11.? (classical)
    C = modular_polynomial(2)
    assert C[3][0] == 1 and C[2][2] == -1 and C[2][1] == 1488
    assert C[2][0] == -162000 and C[1][1] == 40773375
    assert C[1][0] == 8748000000 and C[0][0] == -157464000000000


def test_phi3_known():
    C = modular_polynomial(3)
    assert C[0][0] == 0
    assert C[1][0] == 1855425871872000000000
    assert C[1][1] == -770845966336000000
    assert C[3][3] == -1 and C[4][0] == 1


def _hasse_js(p):
    """All supersingular j via every root of the Hasse polynomial (AEC Thm V.4.1(b))."""
    from math import comb
    import flint
    from ssig.field import Fp2
    F = Fp2(p)
    m = (p - 1) // 2
    H = flint.fq_default_poly_ctx(F)([F(comb(m, i) ** 2 % p) for i in range(m + 1)])
    return {encode(F(256) * (l * l - l + 1) ** 3 / (l * l * (l - 1) ** 2))
            for l in H.roots(multiplicities=False)}


@pytest.mark.parametrize("p", [p for p in PRIMES if p > 3])
def test_vertex_set_matches_hasse(p):
    assert {encode(j) for j in supersingular_js(p)} == _hasse_js(p)


def test_p37_vertices():
    vals = {encode(j) for j in supersingular_js(37)}
    # t^2 = 2 in our model of F_{37^2}; 3 +- sqrt(15)
    assert (8, 0) in vals
    others = [v for v in vals if v[1]]
    assert len(others) == 2 and all(v[0] == 3 and (v[1] ** 2 * 2) % 37 == 15 for v in others)


def class_number(D: int) -> int:
    """h(D) for a negative discriminant D: count reduced primitive forms."""
    h, a = 0, 1
    while 3 * a * a <= -D:
        for b in range(-a + 1, a + 1):
            if (b * b - D) % (4 * a):
                continue
            c = (b * b - D) // (4 * a)
            if c < a or (c == a and b < 0):
                continue
            if math.gcd(math.gcd(a, abs(b)), c) == 1:
                h += 1
        a += 1
    return h


@pytest.mark.parametrize("p", [p for p in PRIMES if p > 3])
def test_counts_and_fp_vertices(p):
    G = build_graph(p, 2 if p != 2 else 3)
    assert G.n == expected_count(p)
    inv, _ = invariants(G, charpoly=False)
    # Eichler mass formula: sum 1/|Aut E| = (p-1)/24
    assert abs(inv["mass"] - (p - 1) / 12) < 1e-9
    # number of supersingular j in F_p (Delfs-Galbraith 2016, Thm 2.? / Cox)
    if p % 4 == 1:
        expect = class_number(-4 * p) // 2
    elif p % 8 == 7:
        expect = class_number(-p)
    else:
        expect = 2 * class_number(-p)
    assert inv["num_fp_vertices"] == expect


@pytest.mark.parametrize("p,ell", [(p, l) for p in PRIMES[:40] for l in (2, 3, 5, 7) if l != p])
def test_ramanujan_and_trace(p, ell):
    G = build_graph(p, ell)
    inv, ex = invariants(G, charpoly=True)
    assert inv["is_ramanujan"]
    assert all(len(row) == ell + 1 for row in G.adjacency)
    assert abs(sum(ex["eigenvalues"]) - inv["num_loops"]) < 1e-6
    # nontrivial part has dimension genus(X_0(p)) = n - 1
    assert sum(inv["charpoly_factor_degrees"]) == G.n


@pytest.mark.parametrize("p,ell,ap", [
    # Hecke eigenvalues a_ell of the newforms of level 11 and 37 (Cremona's tables:
    # 11a, 37a, 37b). Brandt matrix B(ell) has eigenvalues {ell+1} u {a_ell(f)}.
    (11, 2, [-2]), (11, 3, [-1]), (11, 5, [1]), (11, 7, [-2]),
    (37, 2, [-2, 0]), (37, 3, [-3, 1]), (37, 5, [-2, 0]),
])
def test_hecke_eigenvalues(p, ell, ap):
    G = build_graph(p, ell)
    _, ex = invariants(G)
    assert sorted(round(x) for x in ex["eigenvalues"]) == sorted(ap + [ell + 1])


@pytest.mark.parametrize("p,L,ap", [
    # A_L = sum of commuting Brandt matrices; eigenvalue on f is sum a_ell(f)
    (11, (2, 3), [-3]), (11, (2, 3, 5), [-2]),
    (37, (2, 3), [-5, 1]), (37, (3, 5), [-5, 1]),
])
def test_multi_degree_eigenvalues(p, L, ap):
    G = build_graph(p, L)
    assert G.degree == sum(l + 1 for l in L)
    assert all(len(r) == G.degree for r in G.adjacency)
    _, ex = invariants(G)
    assert sorted(round(x) for x in ex["eigenvalues"]) == sorted(ap + [G.degree])


def test_index_matches_schema():
    import json, os
    jsonschema = pytest.importorskip("jsonschema")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    idx = os.path.join(root, "data", "index.json")
    if not os.path.exists(idx):
        pytest.skip("no data generated")
    schema = json.load(open(os.path.join(root, "schema", "entry.schema.json")))
    doc = json.load(open(idx))
    assert doc["schema_version"] == 2 and doc["count"] == len(doc["entries"])
    v = jsonschema.Draft202012Validator(schema)
    for e in doc["entries"]:
        v.validate(e)
        assert os.path.exists(os.path.join(root, e["graph_file"]))
        assert e["within_hecke_bound"]
        if e["num_degrees"] == 1:
            assert e["is_ramanujan"]

r"""Supersingular :math:`\ell`-isogeny graphs :math:`G(p, \ell)` and their invariants.

Convention (Pizer 1990, §1; Kohel's thesis 1996, Ch. 7). Vertices are the
supersingular j-invariants in :math:`\mathbb{F}_{p^2}`. The adjacency matrix
:math:`A` has :math:`A_{jj'} =` multiplicity of :math:`j'` as a root of
:math:`\Phi_\ell(j, Y)`, i.e. the number of the :math:`\ell+1` cyclic subgroups
:math:`C \subset E_j[\ell]` with :math:`j(E_j/C) = j'`. Every row sums to
:math:`\ell+1`. :math:`A` equals the Brandt matrix :math:`B(\ell)` of the maximal
order of :math:`B_{p,\infty}` (Gross 1987, §§1-2), and is self-adjoint for the
weights :math:`w_j = |\mathrm{Aut}(E_j)|/2`, i.e. :math:`w_{j'} A_{jj'} = w_j A_{j'j}`
(Gross 1987, §1). Hence :math:`S = W^{-1/2} A W^{1/2}` is real symmetric with
the same spectrum, and every eigenvalue other than :math:`\ell+1` satisfies the
Ramanujan bound :math:`|\lambda| \le 2\sqrt{\ell}` (Pizer 1990, via Eichler's
correspondence with weight-2 cusp forms on :math:`\Gamma_0(p)` and Deligne's
proof of the Ramanujan-Petersson conjecture).

For a set :math:`L` of primes the :math:`L`-isogeny graph has adjacency
:math:`A_L = \sum_{\ell\in L} A_\ell`, of degree :math:`d = \sum (\ell+1)`. The
:math:`A_\ell = B(\ell)` commute and are simultaneously diagonalised by the
Hecke eigenforms, so every nontrivial eigenvalue of :math:`A_L` is
:math:`\sum_\ell a_\ell(f)` and satisfies :math:`|\lambda| \le \sum 2\sqrt{\ell}`
("Hecke bound"). This is weaker than the graph Ramanujan bound
:math:`2\sqrt{d-1}` when :math:`|L| \ge 2`, so such graphs need not be Ramanujan.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from math import sqrt

import flint
import numpy as np

from .field import encode
from .supersingular import NeighborFinder, supersingular_js


@dataclass
class IsogenyGraph:
    r"""The :math:`L`-isogeny graph: union over :math:`\ell \in L` of the :math:`\ell`-isogeny graphs."""
    p: int
    L: tuple  # sorted tuple of distinct primes != p
    vertices: list  # list of (a, b)
    adjacency_by_ell: dict  # ell -> list of sorted out-neighbour lists (with repetition)
    weights: list  # w_j = |Aut(E_j)|/2
    dimension: int = 1
    N: int = 1
    level_structure: str = "none"
    polarization: str = "principal"
    mu: str | None = None
    rm_disc: int | None = None
    mu_norm: int | None = None
    extra: dict = field(default_factory=dict)

    @property
    def n(self) -> int:
        return len(self.vertices)

    @property
    def degree(self) -> int:
        return sum(ell + 1 for ell in self.L)

    @property
    def adjacency(self) -> list:
        rows = [[] for _ in range(self.n)]
        for ell in self.L:
            for i, r in enumerate(self.adjacency_by_ell[ell]):
                rows[i].extend(r)
        return [sorted(r) for r in rows]

    def matrix(self) -> np.ndarray:
        A = np.zeros((self.n, self.n), dtype=np.int64)
        for i, row in enumerate(self.adjacency):
            for k in row:
                A[i, k] += 1
        return A


def aut_weight(p: int, ab: tuple[int, int]) -> int:
    """|Aut(E)|/2 for E with j-invariant a + b t (Silverman AEC, Thm III.10.1, A.1.2)."""
    a, b = ab
    if p == 2:
        return 12  # |Aut| = 24 for j = 0 = 1728
    if p == 3:
        return 6  # |Aut| = 12
    if b == 0 and a == 0:
        return 3
    if b == 0 and a == 1728 % p:
        return 2
    return 1


def ell_adjacency(p: int, ell: int, js: list) -> list:
    """Out-neighbour lists of the ell-isogeny graph on the vertex list js."""
    if ell == p:
        raise ValueError("ell must differ from p")
    index = {encode(j): i for i, j in enumerate(js)}
    nf = NeighborFinder(p, ell)
    adj = []
    for j in js:
        row = []
        for r, m in nf(j):
            row.extend([index[encode(r)]] * m)
        adj.append(sorted(row))
    return adj


def build_graph(p: int, L, vertices=None, cache: dict | None = None) -> IsogenyGraph:
    """Build G(p, L). ``L`` is an int or an iterable of primes. ``cache`` maps ell -> adjacency."""
    L = tuple(sorted({L} if isinstance(L, int) else set(L)))
    js = vertices if vertices is not None else supersingular_js(p)
    keys = [encode(j) for j in js]
    by_ell = {}
    for ell in L:
        if cache is not None and ell in cache:
            by_ell[ell] = cache[ell]
        else:
            by_ell[ell] = ell_adjacency(p, ell, js)
            if cache is not None:
                cache[ell] = by_ell[ell]
    w = [aut_weight(p, k) for k in keys]
    return IsogenyGraph(p=p, L=L, vertices=keys, adjacency_by_ell=by_ell, weights=w)


# ---------------------------------------------------------------------------
# invariants
# ---------------------------------------------------------------------------

def _undirected_neighbours(G: IsogenyGraph) -> list[set[int]]:
    nb = [set() for _ in range(G.n)]
    for i, row in enumerate(G.adjacency):
        for k in row:
            if k != i:
                nb[i].add(k)
                nb[k].add(i)
    return nb


def diameter(nb: list[set[int]]) -> int | None:
    n, best = len(nb), 0
    for s in range(n):
        dist = [-1] * n
        dist[s] = 0
        q = deque([s])
        while q:
            u = q.popleft()
            for v in nb[u]:
                if dist[v] < 0:
                    dist[v] = dist[u] + 1
                    q.append(v)
        if min(dist) < 0:
            return None  # disconnected
        best = max(best, max(dist))
    return best


def simple_girth(nb: list[set[int]]) -> int | None:
    """Girth of the underlying simple graph (no loops / multi-edges); None if a forest."""
    n, best = len(nb), None
    for s in range(n):
        dist, par = [-1] * n, [-1] * n
        dist[s] = 0
        q = deque([s])
        while q:
            u = q.popleft()
            for v in nb[u]:
                if dist[v] < 0:
                    dist[v], par[v] = dist[u] + 1, u
                    q.append(v)
                elif par[u] != v:
                    c = dist[u] + dist[v] + 1
                    if best is None or c < best:
                        best = c
    return best


def spectrum(G: IsogenyGraph) -> np.ndarray:
    A = G.matrix().astype(float)
    w = np.array(G.weights, dtype=float)
    # self-adjointness check: w_{j'} A_{jj'} = w_j A_{j'j}
    WA = A * w[None, :]
    if not np.array_equal(WA, WA.T):
        raise AssertionError(f"Brandt self-adjointness failed for p={G.p}, L={G.L}")
    S = A * np.sqrt(w[None, :] / w[:, None])
    return np.sort(np.linalg.eigvalsh((S + S.T) / 2))[::-1]


def charpoly_factorization(G: IsogenyGraph):
    """Exact factorisation of det(x - A) over Z: list of (coeffs low->high, multiplicity)."""
    M = flint.fmpz_mat(G.n, G.n, [int(x) for x in G.matrix().flatten()])
    cp = M.charpoly()
    _, facs = cp.factor()
    out = [([int(c) for c in f.coeffs()], int(m)) for f, m in facs]
    out.sort(key=lambda t: (len(t[0]), t[0]))
    return out


def invariants(G: IsogenyGraph, charpoly: bool = True) -> dict:
    p, n = G.p, G.n
    d = G.degree
    nb = _undirected_neighbours(G)
    ev = spectrum(G)
    # remove one copy of the trivial eigenvalue d (graph is connected)
    k = int(np.argmin(np.abs(ev - d)))
    if abs(ev[k] - d) > 1e-6:
        raise AssertionError("trivial eigenvalue missing")
    nontriv = np.delete(ev, k)
    bound = 2 * sqrt(d - 1)  # Ramanujan bound for a d-regular graph
    hecke = sum(2 * sqrt(ell) for ell in G.L)  # Deligne bound for sum of T_ell
    if len(nontriv):
        lam_abs = float(np.max(np.abs(nontriv)))
        lam_second = float(np.max(nontriv))
        lam_min = float(np.min(nontriv))
    else:
        lam_abs = lam_second = lam_min = None

    loops = sum(row.count(i) for i, row in enumerate(G.adjacency))
    loop_vertices = sum(1 for i, row in enumerate(G.adjacency) if i in row)
    multi = set()
    for i, row in enumerate(G.adjacency):
        for k2 in set(row):
            if k2 != i and row.count(k2) >= 2:
                multi.add((min(i, k2), max(i, k2)))
    num_edges = sum(len(s) for s in nb) // 2
    keys = G.vertices
    inv = {
        "num_vertices": n,
        "num_edges": num_edges,
        "num_directed_edges": n * d,
        "degree": d,
        "num_loops": loops,
        "num_loop_vertices": loop_vertices,
        "num_multi_edges": len(multi),
        "is_simple": loops == 0 and not multi,
        "num_fp_vertices": sum(1 for (_, b) in keys if b == 0),
        "has_j0": (0, 0) in keys,
        "has_j1728": (1728 % p, 0) in keys,
        "mass": sum(1.0 / w for w in G.weights),  # Eichler mass = (p-1)/24 * 2 = (p-1)/12
        "diameter": diameter(nb),
        "girth": simple_girth(nb),
        "lambda2": _r(lam_abs),
        "lambda_second": _r(lam_second),
        "lambda_min": _r(lam_min),
        "spectral_gap": _r(d - lam_abs) if lam_abs is not None else None,
        "one_sided_gap": _r(d - lam_second) if lam_second is not None else None,
        "ramanujan_bound": _r(bound),
        "hecke_bound": _r(hecke),
        "is_ramanujan": bool(lam_abs is None or lam_abs <= bound + 1e-9),
        "within_hecke_bound": bool(lam_abs is None or lam_abs <= hecke + 1e-9),
        "p_mod_12": p % 12,
    }
    extra = {"eigenvalues": [_r(float(x)) for x in ev]}
    if charpoly:
        facs = charpoly_factorization(G)
        inv["charpoly_factor_degrees"] = sorted(
            [len(c) - 1 for c, m in facs for _ in range(m)])
        extra["charpoly_factors"] = facs
    return inv, extra


def _r(x, nd=10):
    return None if x is None else round(float(x), nd)

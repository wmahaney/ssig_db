#!/usr/bin/env python3
"""Generate a small *sample* dataset so the web frontend has real data to show.

Builds supersingular isogeny graphs of elliptic curves over F_{p^2}
(dimension 1, no level structure) for L = {2}, {3}, {2, 3} and small primes p.
This is a stand-in until the main generation pipeline lands; it writes
data in the format documented in docs/DATA_FORMAT.md.

Method (all brute force, fine for p < ~200):
  1. Supersingular j-invariants: Legendre lambda in F_{p^2} is supersingular iff
     H_p(lambda) = sum_{i=0}^{m} C(m,i)^2 lambda^i = 0, m = (p-1)/2
     (Silverman, AEC, Thm V.4.1(b)); j = 2^8 (l^2-l+1)^3 / (l^2 (l-1)^2).
  2. Edges: j -> j' with multiplicity = multiplicity of j' as a root of
     Phi_ell(j, Y), the classical modular polynomial.
  3. Spectrum of the (directed, multiplicity-weighted) adjacency matrix.

Usage: python3 scripts/make_sample_data.py [--max-p 200] [--out web/sample]
graph_file paths are written relative to the parent of --out, matching how the
frontend resolves them (relative to the parent of the index's directory).
"""
import argparse, json, math, os, datetime
from collections import Counter
import numpy as np

# Classical modular polynomials Phi_ell(X, Y) as {(i, j): coeff}, symmetric.
PHI = {
    2: {(3, 0): 1, (2, 2): -1, (2, 1): 1488, (2, 0): -162000, (1, 1): 40773375,
        (1, 0): 8748000000, (0, 0): -157464000000000},
    3: {(4, 0): 1, (3, 3): -1, (3, 2): 2232, (3, 1): -1069956, (3, 0): 36864000,
        (2, 2): 2587918086, (2, 1): 8900222976000, (2, 0): 452984832000000,
        (1, 1): -770845966336000000, (1, 0): 1855425871872000000000, (0, 0): 0},
}
for poly in PHI.values():
    for (i, j), c in list(poly.items()):
        poly[(j, i)] = c


def is_prime(n):
    return n > 1 and all(n % d for d in range(2, int(n ** 0.5) + 1))


class Fp2:
    """F_{p^2} = F_p[s]/(s^2 - n). Elements are tuples (a, b) = a + b s."""
    def __init__(self, p):
        self.p = p
        self.n = next(x for x in range(2, p) if pow(x, (p - 1) // 2, p) == p - 1) if p > 2 else 1
    def add(self, x, y): p = self.p; return ((x[0] + y[0]) % p, (x[1] + y[1]) % p)
    def sub(self, x, y): p = self.p; return ((x[0] - y[0]) % p, (x[1] - y[1]) % p)
    def mul(self, x, y):
        p = self.p
        return ((x[0] * y[0] + self.n * x[1] * y[1]) % p, (x[0] * y[1] + x[1] * y[0]) % p)
    def inv(self, x):
        p = self.p
        norm = (x[0] * x[0] - self.n * x[1] * x[1]) % p
        ni = pow(norm, p - 2, p)
        return (x[0] * ni % p, (-x[1]) * ni % p)
    def c(self, k): return (k % self.p, 0)
    def pow(self, x, e):
        r = (1, 0)
        while e:
            if e & 1: r = self.mul(r, x)
            x = self.mul(x, x); e >>= 1
        return r
    def elements(self):
        for a in range(self.p):
            for b in range(self.p):
                yield (a, b)


def poly_eval(F, coeffs, x):
    r = (0, 0)
    for c in reversed(coeffs):
        r = F.add(F.mul(r, x), c)
    return r


def poly_divide_linear(F, coeffs, root):
    """Divide polynomial (low->high coeffs) by (Y - root); return quotient, remainder."""
    n = len(coeffs) - 1
    q = [None] * n
    acc = coeffs[n]
    for k in range(n - 1, -1, -1):
        q[k] = acc
        acc = F.add(coeffs[k], F.mul(acc, root))
    return q, acc


def supersingular_js(p, F):
    m = (p - 1) // 2
    hasse = [F.c(math.comb(m, i) ** 2) for i in range(m + 1)]
    js = set()
    for lam in F.elements():
        if lam in ((0, 0), (1, 0)):
            continue
        if poly_eval(F, hasse, lam) == (0, 0):
            l2 = F.mul(lam, lam)
            num = F.mul(F.c(256), F.pow(F.add(F.sub(l2, lam), (1, 0)), 3))
            den = F.mul(l2, F.pow(F.sub(lam, (1, 0)), 2))
            js.add(F.mul(num, F.inv(den)))
    return sorted(js)


def neighbours(F, ell, j, candidates):
    deg = ell + 1
    coeffs = []
    for k in range(deg + 1):
        c = (0, 0)
        for i in range(deg + 1):
            a = PHI[ell].get((i, k), 0)
            if a:
                c = F.add(c, F.mul(F.c(a), F.pow(j, i)))
        coeffs.append(c)
    out = Counter()
    for r in candidates:
        cur = coeffs
        while len(cur) > 1:
            q, rem = poly_divide_linear(F, cur, r)
            if rem != (0, 0):
                break
            out[r] += 1
            cur = q
    assert sum(out.values()) == deg, f"ell={ell}: expected {deg} roots at j={j}"
    return out


def build(p, ell):
    F = Fp2(p)
    js = supersingular_js(p, F)
    idx = {j: k for k, j in enumerate(js)}
    n = len(js)
    A = np.zeros((n, n), dtype=int)
    for j in js:
        for r, mult in neighbours(F, ell, j, js).items():
            A[idx[j], idx[r]] += mult
    return F, js, A


def graph_stats(A, Ls):
    n = A.shape[0]
    degree = sum(l + 1 for l in Ls)
    # A is self-adjoint for the inner product weighted by 1/|Aut(E)| (Brandt
    # matrix), so the spectrum is real; eigvals returns tiny imaginary noise.
    eig = np.linalg.eigvals(A.astype(float))
    order = np.argsort(-np.abs(eig))
    eig = eig[order]
    lam2 = float(np.abs(eig[1])) if n > 1 else 0.0
    und = (A + A.T) > 0
    # BFS diameter on the underlying undirected simple graph
    diam = 0
    for s in range(n):
        dist = {s: 0}; frontier = [s]
        while frontier:
            nxt = []
            for u in frontier:
                for v in np.nonzero(und[u])[0]:
                    if v not in dist:
                        dist[v] = dist[u] + 1; nxt.append(v)
            frontier = nxt
        diam = max(diam, max(dist.values()))
    loops = int(np.trace(A))
    multi = int(sum(max(0, A[i, j] - 1) for i in range(n) for j in range(n) if i != j))
    ram = 2 * math.sqrt(degree - 1)
    return {
        "num_vertices": n,
        "num_directed_edges": int(A.sum()),  # = n * degree
        "degree": degree,
        "lambda2": round(lam2, 6),
        "spectral_gap": round(degree - lam2, 6),
        "hecke_bound": round(sum(2 * math.sqrt(l) for l in Ls), 6),
        "ramanujan_bound": round(ram, 6),
        "is_ramanujan": bool(lam2 <= ram + 1e-9),
        "diameter": diam,
        "num_loops": loops,
        "num_multi_edges": multi,
        "is_symmetric": bool(np.array_equal(A, A.T)),
    }, sorted((round(float(e.real), 6) for e in eig), reverse=True)


def lists(A):
    """Out-neighbour lists with repetition: A[i][k] = lists[i].count(k)."""
    n = A.shape[0]
    return [[k for k in range(n) for _ in range(A[i, k])] for i in range(n)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-p", type=int, default=200)
    ap.add_argument("--out", default="web/sample")
    args = ap.parse_args()
    os.makedirs(os.path.join(args.out, "graphs"), exist_ok=True)
    entries = []
    for p in range(5, args.max_p + 1):
        if not is_prime(p):
            continue
        mats = {}
        for ell in (2, 3):
            F, js, mats[ell] = build(p, ell)
        # Single-degree graphs, and the union graph for L = {2, 3}
        # (A_2 and A_3 are commuting Hecke operators on the same vertex set).
        for Ls in ([2], [3], [2, 3]):
            A = sum(mats[l] for l in Ls)
            stats, spectrum = graph_stats(A, Ls)
            Llab = "-".join(map(str, Ls))
            gid = f"d1.N1.p{p}.L{Llab}"
            graph = {
                "id": gid, "field": {"p": p, "modulus_str": f"t^2 - {F.n}"},
                "vertices": [list(j) for j in js],  # [a, b] means j = a + b t
                "adjacency": lists(A),
                "adjacency_by_ell": {str(l): lists(mats[l]) for l in Ls},
                "eigenvalues": spectrum,
            }
            fname = f"p{p}-L{Llab}.json"
            with open(os.path.join(args.out, "graphs", fname), "w") as fh:
                json.dump(graph, fh, separators=(",", ":"))
            entries.append({
                "id": gid, "dimension": 1, "p": p, "L": Ls, "L_label": ",".join(map(str, Ls)), "N": 1,
                "level_structure": "none", "polarization": "principal", "mu": None, **stats,
                "graph_file": f"{os.path.basename(os.path.normpath(args.out))}/graphs/{fname}", "source": "sample",
            })
            print(gid, stats["num_vertices"], stats["lambda2"])
    index = {
        "schema_version": 2,
        "generated": datetime.date.today().isoformat(),
        "description": "SAMPLE data from scripts/make_sample_data.py (elliptic curves, L ⊆ {2,3}, no level structure).",
        "entries": entries,
    }
    with open(os.path.join(args.out, "index.json"), "w") as fh:
        json.dump(index, fh, indent=1)


if __name__ == "__main__":
    main()

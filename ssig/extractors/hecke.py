"""Exact characteristic polynomial of A over Z and its factorisation (Hecke data)."""
from __future__ import annotations

import flint

from . import extractor

STORE_FACTORS_MAX = 60


@extractor("hecke", 1, max_vertices=400,
           description="degrees of irreducible factors of det(x - A); factors if n <= 60")
def hecke(g):
    n = g.n
    M = flint.fmpz_mat(n, n, [int(x) for x in g.A.toarray().ravel()])
    _, facs = M.charpoly().factor()
    facs = sorted(([int(c) for c in f.coeffs()], int(m)) for f, m in facs)
    out = {"charpoly_factor_degrees": sorted(len(c) - 1 for c, m in facs for _ in range(m))}
    if n <= STORE_FACTORS_MAX:
        out["charpoly_factors"] = [{"coeffs": [str(c) for c in cs], "multiplicity": m}
                                   for cs, m in facs]
    return out

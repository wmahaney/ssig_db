r"""Spectral invariants.

The matrices are self-adjoint for the weights (w_{j'} A_{jj'} = w_j A_{j'j}), so
S = W^{-1/2} A W^{1/2} is symmetric with the same spectrum. For n <= DENSE_MAX we
compute the whole spectrum densely; above that, the extreme eigenvalues with
ARPACK (scipy.sparse.linalg.eigsh), which is what the gap needs.
"""
from __future__ import annotations

from math import sqrt

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as sla

from . import extractor

DENSE_MAX = 3000
STORE_SPECTRUM_MAX = 3000


def symmetrized(g):
    w = g.weights.astype(float)
    A = g.A.astype(float).tocsr()
    WA = sp.diags(1.0 / w) @ A  # (W^{-1}A)_{jj'} = A_{jj'}/w_j must be symmetric
    if abs(WA - WA.T).max() > 1e-9:
        raise AssertionError(f"{g.id}: weighted self-adjointness fails")
    s = np.sqrt(w)
    return (sp.diags(1.0 / s) @ A @ sp.diags(s)).tocsr()


def _r(x):
    return None if x is None else round(float(x), 10) + 0.0


@extractor("spectral", 1, max_vertices=200000,
           description="lambda2, gaps, Ramanujan / Hecke bounds; full spectrum if n <= 3000")
def spectral(g):
    d = g.degree
    L = g.params.get("L") or []
    S = symmetrized(g)
    n = g.n
    out = {"ramanujan_bound": _r(2 * sqrt(d - 1)),
           "hecke_bound": _r(sum(2 * sqrt(l) for l in L)) if L else None}
    if n == 1:
        out.update(lambda2=None, lambda_second=None, lambda_min=None, spectral_gap=None,
                   one_sided_gap=None, is_ramanujan=True, within_hecke_bound=True,
                   eigenvalues=[_r(S[0, 0])], spectrum_method="exact")
        return out
    if n <= DENSE_MAX:
        ev = np.sort(np.linalg.eigvalsh(S.toarray()))[::-1]
        method = "dense"
    else:
        k = 3
        top = sla.eigsh(S, k=k, which="LA", return_eigenvectors=False, tol=1e-10)
        bot = sla.eigsh(S, k=1, which="SA", return_eigenvectors=False, tol=1e-10)
        ev = np.sort(np.concatenate([top, bot]))[::-1]
        method = "arpack"
    i = int(np.argmin(np.abs(ev - d)))
    if abs(ev[i] - d) > 1e-6:
        raise AssertionError(f"{g.id}: trivial eigenvalue {d} missing")
    nt = np.delete(ev, i)
    lam_second, lam_min = float(nt.max()), float(nt.min())
    lam = max(abs(lam_second), abs(lam_min))
    out.update(
        lambda2=_r(lam), lambda_second=_r(lam_second), lambda_min=_r(lam_min),
        spectral_gap=_r(d - lam), one_sided_gap=_r(d - lam_second),
        is_ramanujan=bool(lam <= 2 * sqrt(d - 1) + 1e-9),
        within_hecke_bound=bool(not L or lam <= sum(2 * sqrt(l) for l in L) + 1e-9),
        spectrum_method=method,
    )
    if method == "dense" and n <= STORE_SPECTRUM_MAX:
        out["eigenvalues"] = [_r(x) for x in ev]
    return out

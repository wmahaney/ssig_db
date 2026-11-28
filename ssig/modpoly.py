r"""Classical modular polynomials :math:`\Phi_\ell(X, Y) \in \mathbb{Z}[X, Y]`.

We compute :math:`\Phi_\ell` from scratch from the :math:`q`-expansion of
:math:`j`, so the database does not depend on any external table.

Method (see e.g. Cox, *Primes of the form x^2+ny^2*, Thm 11.18, and
Elkies, "Elliptic and modular curves over finite fields...", 1998, §3):
for prime :math:`\ell` the roots of :math:`\Phi_\ell(X, j(\tau))` are
:math:`j(\ell\tau)` and :math:`j((\tau+k)/\ell)`, :math:`0 \le k < \ell`.
Their power sums

.. math::  P_s = j(q^\ell)^s + \ell \sum_{\ell \mid n} c^{(s)}_n q^{n/\ell},
           \qquad j(x)^s = \sum_n c^{(s)}_n x^n,

are modular functions for :math:`SL_2(\mathbb{Z})`, holomorphic away from the cusp,
hence polynomials in :math:`j` that are determined by their principal part and
constant term. Newton's identities turn power sums into elementary symmetric
polynomials, i.e. the coefficients of :math:`\Phi_\ell` in :math:`X`.
"""
from __future__ import annotations

from functools import lru_cache

import flint


def _sigma3(n: int) -> int:
    s, d = 0, 1
    while d * d <= n:
        if n % d == 0:
            s += d ** 3
            e = n // d
            if e != d:
                s += e ** 3
        d += 1
    return s


@lru_cache(maxsize=None)
def j_series(prec: int) -> flint.fmpz_poly:
    r"""Return :math:`J(q) = q\, j(q) \bmod q^{prec}` (so ``J[0] = 1``)."""
    e4 = flint.fmpz_poly([1] + [240 * _sigma3(n) for n in range(1, prec)])
    # Delta/q = prod (1-q^n)^24
    eta = flint.fmpz_poly([1])
    for n in range(1, prec):
        f = flint.fmpz_poly([1] + [0] * (n - 1) + [-1])
        eta = (eta * f)
        eta = flint.fmpz_poly(eta.coeffs()[:prec])
    d = _trunc(_pow_trunc(eta, 24, prec), prec)
    e43 = _trunc(_pow_trunc(e4, 3, prec), prec)
    return _trunc(e43 * _inv_series(d, prec), prec)


def _trunc(f: flint.fmpz_poly, n: int) -> flint.fmpz_poly:
    c = f.coeffs()
    return flint.fmpz_poly(c[:n]) if len(c) > n else f


def _pow_trunc(f, e, n):
    r = flint.fmpz_poly([1])
    for _ in range(e):
        r = _trunc(r * f, n)
    return r


def _inv_series(f: flint.fmpz_poly, n: int) -> flint.fmpz_poly:
    """Inverse of a power series with constant term 1, mod q^n."""
    c = f.coeffs() + [0] * n
    assert c[0] == 1
    inv = [0] * n
    inv[0] = 1
    for k in range(1, n):
        inv[k] = -sum(c[i] * inv[k - i] for i in range(1, k + 1))
    return flint.fmpz_poly(inv)


@lru_cache(maxsize=None)
def modular_polynomial(ell: int) -> tuple[tuple[int, ...], ...]:
    r"""Return the coefficient matrix ``C`` with
    :math:`\Phi_\ell(X, Y) = \sum_{a,b} C[a][b] X^a Y^b`.

    ``C`` is symmetric, ``(ell+2) x (ell+2)``, with integer entries.
    """
    m = ell * (ell + 1)  # maximal pole order that occurs
    prec = m + 1  # need coefficients of q^{-m} .. q^0
    J = j_series(prec)
    # Jpow[d] = J^d mod q^{d+1}   ->  j^d = q^{-d} * Jpow[d]
    Jpow = [flint.fmpz_poly([1])]
    for d in range(1, m + 1):
        Jpow.append(_trunc(Jpow[-1] * J, prec))
    Jc = [list(P.coeffs()) + [0] * (prec - len(P.coeffs())) for P in Jpow]

    def principal_part_to_poly(lau: dict[int, int]) -> flint.fmpz_poly:
        """lau: exponent -> coeff, exponents in [-m, 0]. Return poly in j."""
        lau = dict(lau)
        top = -min(lau) if lau else 0
        out = [0] * (top + 1)
        for d in range(top, 0, -1):
            a = lau.get(-d, 0)
            if a:
                out[d] = a
                # subtract a * j^d = a * sum_k Jc[d][k] q^{k-d}
                for k in range(0, d + 1):
                    lau[k - d] = lau.get(k - d, 0) - a * Jc[d][k]
            assert lau.get(-d, 0) == 0
        out[0] = lau.get(0, 0)
        return flint.fmpz_poly(out)

    P = []  # power sums as polynomials in j
    for s in range(1, ell + 2):
        lau: dict[int, int] = {}
        # j(x)^s = sum_k Jc[s][k] x^{k-s}, k-s <= 0
        for k in range(0, s + 1):
            c = Jc[s][k]
            n = k - s
            # j(q^ell)^s term: exponent ell*n
            lau[ell * n] = lau.get(ell * n, 0) + c
            if n % ell == 0:
                lau[n // ell] = lau.get(n // ell, 0) + ell * c
        P.append(principal_part_to_poly(lau))

    # Newton: k e_k = sum_{i=1}^k (-1)^{i-1} e_{k-i} P_i
    e = [flint.fmpz_poly([1])]
    for k in range(1, ell + 2):
        acc = flint.fmpz_poly([0])
        for i in range(1, k + 1):
            t = e[k - i] * P[i - 1]
            acc = acc + t if i % 2 == 1 else acc - t
        cs = acc.coeffs()
        assert all(c % k == 0 for c in cs), "Newton identity not integral"
        e.append(flint.fmpz_poly([c // k for c in cs]))

    n = ell + 2
    C = [[0] * n for _ in range(n)]
    for k in range(0, ell + 2):
        a = ell + 1 - k  # power of X
        sign = -1 if k % 2 else 1
        for b, c in enumerate(e[k].coeffs()):
            C[a][b] += sign * int(c)
    for a in range(n):
        for b in range(n):
            assert C[a][b] == C[b][a], "Phi_ell should be symmetric"
    return tuple(tuple(r) for r in C)

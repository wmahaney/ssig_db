r"""Supersingular j-invariants in characteristic p.

Facts used (all standard):

1. (Deuring; Silverman, *AEC* 2nd ed., Thm V.3.1) supersingular j lie in
   :math:`\mathbb{F}_{p^2}`.
2. (Silverman, *AEC*, Thm V.4.1(b)) for p odd, :math:`E_\lambda: y^2=x(x-1)(x-\lambda)`
   is supersingular iff :math:`H_p(\lambda)=\sum_{i=0}^{m}\binom{m}{i}^2\lambda^i=0`,
   :math:`m=(p-1)/2`; and :math:`j(E_\lambda) = 2^8(\lambda^2-\lambda+1)^3/(\lambda^2(\lambda-1)^2)`.
3. (Silverman, *AEC*, Thm V.4.1(c)) the number of supersingular j is
   :math:`\lfloor p/12 \rfloor + \{0,1,1,2\}` for :math:`p \equiv 1,5,7,11 \pmod{12}`
   (and 1 for p = 2, 3).
4. (Mestre 1986; Pizer 1990) for any prime :math:`\ell \ne p` the
   :math:`\ell`-isogeny graph on supersingular j is connected, and all
   :math:`\ell+1` roots of :math:`\Phi_\ell(j, Y)` lie in :math:`\mathbb{F}_{p^2}`.

We find one supersingular j (j = 1728 if p = 3 mod 4, j = 0 if p = 2 mod 3,
otherwise a root of :math:`H_p`), then take the connected component under
2-isogenies (3-isogenies if p = 2... irrelevant: p = 2, 3 have one vertex).
"""
from __future__ import annotations

from math import comb

import flint

from .field import Fp2, encode
from .modpoly import modular_polynomial


def expected_count(p: int) -> int:
    if p in (2, 3):
        return 1
    return p // 12 + {1: 0, 5: 1, 7: 1, 11: 2}[p % 12]


def one_supersingular_j(p: int):
    F = Fp2(p)
    if p in (2, 3):
        return F(0)
    if p % 4 == 3:
        return F(1728)
    if p % 3 == 2:
        return F(0)
    m = (p - 1) // 2
    R = flint.fq_default_poly_ctx(F)
    H = R([F(comb(m, i) ** 2 % p) for i in range(m + 1)])
    lam = H.roots(multiplicities=False)[0]
    return F(256) * (lam * lam - lam + 1) ** 3 / (lam * lam * (lam - 1) ** 2)


class NeighborFinder:
    r"""Roots (with multiplicity) of :math:`\Phi_\ell(j, Y)` over :math:`\mathbb{F}_{p^2}`."""

    def __init__(self, p: int, ell: int):
        self.p, self.ell = p, ell
        self.F = Fp2(p)
        self.R = flint.fq_default_poly_ctx(self.F)
        C = modular_polynomial(ell)
        self.C = [[self.F(c % p) for c in row] for row in C]

    def __call__(self, j):
        F, C, n = self.F, self.C, self.ell + 2
        jp = [F(1)]
        for _ in range(n - 1):
            jp.append(jp[-1] * j)
        # Phi(j, Y) = sum_b Y^b sum_a C[a][b] j^a
        coeffs = []
        for b in range(n):
            s = F(0)
            for a in range(n):
                s += C[a][b] * jp[a]
            coeffs.append(s)
        f = self.R(coeffs)
        roots = f.roots()
        if sum(m for _, m in roots) != self.ell + 1:
            raise ArithmeticError(
                f"Phi_{self.ell}({j}, Y) does not split over F_{self.p}^2; j not supersingular?")
        return roots


def supersingular_js(p: int) -> list:
    """All supersingular j in F_{p^2}, sorted canonically by (b, a)."""
    j0 = one_supersingular_j(p)
    nf = NeighborFinder(p, 2 if p != 2 else 3)
    seen = {encode(j0): j0}
    stack = [j0]
    while stack:
        j = stack.pop()
        for r, _ in nf(j):
            k = encode(r)
            if k not in seen:
                seen[k] = r
                stack.append(r)
    if len(seen) != expected_count(p):
        raise AssertionError(f"p={p}: found {len(seen)} vertices, expected {expected_count(p)}")
    return [seen[k] for k in sorted(seen, key=lambda ab: (ab[1], ab[0]))]

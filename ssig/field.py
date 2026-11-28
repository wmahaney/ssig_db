r"""The fixed model of :math:`\mathbb{F}_{p^2}` used throughout the database.

Every j-invariant is stored as a pair ``[a, b]`` meaning :math:`a + b\,t` in
:math:`\mathbb{F}_p[t]/(f(t))`, where ``f`` is chosen deterministically:

* ``p = 2``:            :math:`f = t^2 + t + 1`;
* ``p \equiv 3 \pmod 4``: :math:`f = t^2 + 1`;
* otherwise:            :math:`f = t^2 - n`, with ``n`` the least positive
  quadratic non-residue mod ``p``.

Elements of :math:`\mathbb{F}_p` are exactly those with ``b = 0``.
"""
from __future__ import annotations

from functools import lru_cache

import flint


def legendre(a: int, p: int) -> int:
    a %= p
    if a == 0:
        return 0
    return 1 if pow(a, (p - 1) // 2, p) == 1 else -1


def least_nonresidue(p: int) -> int:
    n = 2
    while legendre(n, p) != -1:
        n += 1
    return n


def modulus_coeffs(p: int) -> list[int]:
    """Coefficients ``[c0, c1, 1]`` of the defining polynomial f(t), in [0, p)."""
    if p == 2:
        return [1, 1, 1]
    if p % 4 == 3:
        return [1, 0, 1]
    return [(-least_nonresidue(p)) % p, 0, 1]


@lru_cache(maxsize=None)
def Fp2(p: int) -> flint.fq_default_ctx:
    M = flint.fmpz_mod_poly_ctx(p)
    return flint.fq_default_ctx(p, 2, "t", modulus=M(modulus_coeffs(p)))


def encode(x) -> tuple[int, int]:
    """Field element -> (a, b) with x = a + b t."""
    c = [int(v) for v in x.to_list()] + [0, 0]
    return (c[0], c[1])


def decode(F, ab) -> object:
    return F([int(ab[0]), int(ab[1])])


def modulus_string(p: int) -> str:
    c0, c1, _ = modulus_coeffs(p)
    s = "t^2"
    if c1:
        s += f" + {c1}*t"
    if c0:
        s += f" + {c0}"
    return s

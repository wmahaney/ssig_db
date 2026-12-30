r"""Supersingular isogeny graphs with :math:`\Gamma_0(N)` level structure (g = 1).

Mathematics, with sources, is in docs/MATH.md ("Level structure"). Summary:

* A vertex is a pair :math:`(E, C)`, E supersingular over :math:`\bar{\mathbb{F}}_p`
  and :math:`C \subset E[N]` a **cyclic** subgroup of order N, up to isomorphism;
  an :math:`\ell`-isogeny :math:`\varphi` sends :math:`(E, C)` to
  :math:`(E/\ker\varphi, \varphi(C))` (Arpin 2024). N is coprime to p and to :math:`\ell`.
* By the Chinese remainder theorem :math:`C = \bigoplus_{q^e \| N} C_q` with
  :math:`C_q` cyclic of order :math:`q^e`, so C is stored as the tuple of the
  *kernel polynomials* :math:`h_{C_q}(x) = \prod (x - x(P))` over the distinct
  x-coordinates of the nonzero points of :math:`C_q`.
* Everything is defined over :math:`\mathbb{F}_{p^2}`: on the fixed model of each
  curve (below) the :math:`p^2`-Frobenius is the scalar :math:`\pm p`, so every
  finite subgroup is Galois-stable and every kernel polynomial has coefficients
  in :math:`\mathbb{F}_{p^2}`. No torsion point is ever written down.

Fixed models (p >= 5): :math:`y^2 = x^3 + 1` for j = 0, :math:`y^2 = x^3 + x`
for j = 1728, and :math:`y^2 = x^3 + 3j(1728-j)x + 2j(1728-j)^2` otherwise.
"""
from __future__ import annotations

import itertools
from functools import lru_cache
from math import gcd

import flint

from .field import Fp2, encode
from .supersingular import supersingular_js


# --------------------------------------------------------------------------
# arithmetic functions: psi(N), genus of X_0(M), class numbers of Eichler orders
# --------------------------------------------------------------------------
def factorint(n: int) -> dict[int, int]:
    out, q = {}, 2
    while q * q <= n:
        while n % q == 0:
            out[q] = out.get(q, 0) + 1
            n //= q
        q += 1
    if n > 1:
        out[n] = out.get(n, 0) + 1
    return out


def psi(N: int) -> int:
    r""":math:`\psi(N) = N\prod_{q \mid N}(1 + 1/q)` = number of cyclic subgroups of order N
    of :math:`(\mathbb{Z}/N)^2` = :math:`[\mathrm{SL}_2(\mathbb{Z}) : \Gamma_0(N)]`."""
    out = 1
    for q, e in factorint(N).items():
        out *= q ** (e - 1) * (q + 1)
    return out


def _kronecker_m4(q: int) -> int:  # (-4 / q)
    return 0 if q == 2 else (1 if q % 4 == 1 else -1)


def _kronecker_m3(q: int) -> int:  # (-3 / q)
    return 0 if q == 3 else (1 if q % 3 == 1 else -1)


def _euler_phi(n: int) -> int:
    out = n
    for q in factorint(n):
        out = out // q * (q - 1)
    return out


def genus_X0(M: int) -> int:
    r"""Genus of :math:`X_0(M)` = :math:`\dim S_2(\Gamma_0(M))`
    (Shimura, *Introduction to the Arithmetic Theory of Automorphic Functions*,
    Prop. 1.40 and 1.43; Diamond-Shurman, *A First Course in Modular Forms*, Thm 3.1.1)."""
    fac = factorint(M)
    nu2 = 0 if M % 4 == 0 else 1
    nu3 = 0 if M % 9 == 0 else 1
    for q in fac:
        nu2 *= 1 + _kronecker_m4(q)
        nu3 *= 1 + _kronecker_m3(q)
    cusps = sum(_euler_phi(gcd(d, M // d)) for d in range(1, M + 1) if M % d == 0)
    g12 = 12 + psi(M) - 3 * nu2 - 4 * nu3 - 6 * cusps
    assert g12 % 12 == 0
    return g12 // 12


def expected_vertices(p: int, N: int) -> int:
    r"""Number of vertices, from modular forms: :math:`1 + \dim S_2(\Gamma_0(pN))^{p\text{-new}}`
    :math:`= 1 + g(X_0(pN)) - 2 g(X_0(N))` for :math:`p \nmid N`.

    It is the class number of an Eichler order of level N in :math:`B_{p,\infty}`;
    see docs/MATH.md for the sources. Independent of the curve computation."""
    if N % p == 0:
        raise ValueError("N must be coprime to p")
    return 1 + genus_X0(p * N) - 2 * genus_X0(N)


def eichler_class_number(p: int, N: int) -> int:
    r"""The same number from Eichler's class number formula (Pizer 1980, §1; Voight,
    *Quaternion Algebras*, Ch. 30):
    :math:`\frac{(p-1)\psi(N)}{12} + \frac14\bigl(1-(\tfrac{-4}{p})\bigr)\prod_{q^e\|N}\nu_2(q^e)
    + \frac13\bigl(1-(\tfrac{-3}{p})\bigr)\prod_{q^e\|N}\nu_3(q^e)`."""
    e2 = 0 if N % 4 == 0 else 1
    e3 = 0 if N % 9 == 0 else 1
    for q in factorint(N):
        e2 *= 1 + _kronecker_m4(q)
        e3 *= 1 + _kronecker_m3(q)
    num = (p - 1) * psi(N) + 3 * (1 - _kronecker_m4(p)) * e2 + 4 * (1 - _kronecker_m3(p)) * e3
    assert num % 12 == 0
    return num // 12


# --------------------------------------------------------------------------
# curves
# --------------------------------------------------------------------------
def model(F, j):
    """Coefficients (a, b) of the fixed model y^2 = x^3 + a x + b with j-invariant j."""
    if j == F(0):
        return F(0), F(1)
    if j == F(1728):
        return F(1), F(0)
    k = F(1728) - j
    return 3 * j * k, 2 * j * k * k


def j_invariant(F, a, b):
    a3 = 4 * a * a * a
    return F(1728) * a3 / (a3 + 27 * b * b)


def aut_scalings(F, R, j) -> list:
    r"""The action of :math:`\mathrm{Aut}(E)/\{\pm1\}` on x-coordinates of the fixed
    model: x -> s x for s in the returned list (Silverman, *AEC*, Thm III.10.1)."""
    if j == F(0):  # (x, y) -> (zeta x, y), zeta^3 = 1
        return [F(1)] + sorted(R([1, 1, 1]).roots(multiplicities=False), key=encode)
    if j == F(1728):  # (x, y) -> (-x, i y)
        return [F(1), F(-1)]
    return [F(1)]


class Curve:
    """y^2 = x^3 + a x + b over F_{p^2} with scalar Frobenius; x-only arithmetic."""

    def __init__(self, F, a, b):
        self.F, self.a, self.b = F, a, b
        self.R = flint.fq_default_poly_ctx(F)
        x = self.R([0, 1])
        self.x = x
        self.rhs = x * x * x + a * x + b
        self._g = {}

    # ---- division polynomials -------------------------------------------
    def _psi(self, n: int):
        r"""g_n with :math:`\psi_n = g_n` (n odd), :math:`\psi_n = y\,g_n` (n even), where
        :math:`\psi_n` is the n-th division polynomial (Silverman, *AEC*, Exercise 3.7)."""
        g = self._g
        if n in g:
            return g[n]
        R, x, a, b = self.R, self.x, self.a, self.b
        one = R([1])
        if n == 0:
            r = R([0])
        elif n == 1:
            r = one
        elif n == 2:
            r = R([2])
        elif n == 3:
            r = 3 * x**4 + 6 * a * x**2 + 12 * b * x - a * a
        elif n == 4:
            r = 4 * (x**6 + 5 * a * x**4 + 20 * b * x**3 - 5 * a * a * x**2
                     - 4 * a * b * x - 8 * b * b - a * a * a)
        elif n % 2:
            m = (n - 1) // 2
            A = self._psi(m + 2) * self._psi(m) ** 3
            B = self._psi(m - 1) * self._psi(m + 1) ** 3
            y4 = self.rhs * self.rhs
            r = y4 * A - B if m % 2 == 0 else A - y4 * B
        else:
            m = n // 2
            r = self._psi(m) * (self._psi(m + 2) * self._psi(m - 1) ** 2
                                - self._psi(m - 2) * self._psi(m + 1) ** 2) / self.F(2)
        g[n] = r
        return r

    def torsion_x_poly(self, n: int):
        """Monic squarefree polynomial whose roots are x(P), P in E[n] minus 0."""
        if n == 1:
            return self.R([1])
        r = self._psi(n)
        if n % 2 == 0:
            r = r * self.rhs
        return r.monic()

    # ---- cyclic subgroups -----------------------------------------------
    def cyclic_subgroups(self, n: int) -> list:
        r"""Kernel polynomials of all cyclic subgroups of order :math:`n = q^e`
        (n coprime to p), sorted. There are :math:`q^e + q^{e-1}` of them."""
        fac = factorint(n)
        if len(fac) != 1:
            raise ValueError("n must be a prime power")
        (q, _), = fac.items()
        prim = self.torsion_x_poly(n).exact_division(self.torsion_x_poly(n // q))
        found: list = []
        for f, mult in prim.factor()[1]:
            if mult != 1:
                raise ArithmeticError("division polynomial not squarefree")
            if any((h % f).is_zero() for h in found):
                continue
            found.append(self._subgroup_generated_by(f, n))
        if len(found) != n + n // q:
            raise ArithmeticError(f"found {len(found)} cyclic subgroups of order {n}")
        return sorted(found, key=poly_key)

    def _subgroup_generated_by(self, f, n: int):
        r"""Kernel polynomial of <P>, where x(P) is a root of the irreducible f and P has
        order n. Computed in K = F[x]/(f) with x-only formulas; the result has
        coefficients in F because Frobenius is a scalar."""
        R, a, b = self.R, self.a, self.b
        m = n // 2  # distinct x-coordinates x(kP), k = 1..m
        if f.degree() == 1:
            x1 = R([-f[0] / f[1]])
        else:
            x1 = self.x % f
        mul = lambda u, v: u.mul_mod(v, f)  # noqa: E731
        inv = lambda u: u.inverse_mod(f)  # noqa: E731
        xs = [None, x1]
        if m >= 2:  # doubling: x(2P) = ((x^2 - a)^2 - 8 b x) / (4 (x^3 + a x + b))
            x1sq = mul(x1, x1)
            num = mul(x1sq - a, x1sq - a) - 8 * b * x1
            den = 4 * (mul(x1sq, x1) + a * x1 + b)
            xs.append(mul(num, inv(den)))
        for k in range(2, m):
            # x((k+1)P) + x((k-1)P) = 2((x_k + x_1)(x_k x_1 + a) + 2b) / (x_k - x_1)^2
            xk = xs[k]
            d = xk - x1
            s = 2 * (mul(xk + x1, mul(xk, x1) + a) + 2 * b)
            xs.append(mul(s, inv(mul(d, d))) - xs[k - 1])
        coeffs = [R([1])]  # product of (X - x_k), coefficients in K, low degree first
        for xk in xs[1:]:
            new = [R([0])] * (len(coeffs) + 1)
            for i, c in enumerate(coeffs):
                new[i + 1] = new[i + 1] + c
                new[i] = new[i] - mul(c, xk)
            coeffs = new
        if any(c.degree() > 0 for c in coeffs):
            raise ArithmeticError("kernel polynomial not defined over F_{p^2}: "
                                  "Frobenius is not scalar on this model")
        return R([c[0] for c in coeffs])

    # ---- Velu ------------------------------------------------------------
    def velu(self, h, ell: int):
        r"""The isogeny with kernel polynomial h, of prime degree ell.

        Returns (a', b', num, den): the codomain :math:`y^2 = x^3 + a'x + b'` and the
        x-coordinate map :math:`x \mapsto num(x)/den(x)` (Vélu 1971; in kernel
        polynomial form, Kohel 1996, §2.4)."""
        R, x, a, b = self.R, self.x, self.a, self.b
        if ell == 2:
            x0 = -h[0]
            t = 3 * x0 * x0 + a
            w = x0 * t
            num, den = x * (x - x0) + t, x - x0
        else:
            d = (ell - 1) // 2
            e = [(-1) ** i * h[d - i] for i in range(4)] if d >= 3 else \
                [(-1) ** i * h[d - i] if i <= d else self.F(0) for i in range(4)]
            p1 = e[1]
            p2 = e[1] * p1 - 2 * e[2]
            p3 = e[1] * p2 - e[2] * p1 + 3 * e[3]
            t = 6 * p2 + 2 * d * a
            w = 10 * p3 + 6 * a * p1 + 4 * d * b
            h1 = h.derivative()
            h2 = h1.derivative()
            num = ((ell * x - 2 * p1) * h * h - 2 * (3 * x * x + a) * h1 * h
                   + 4 * self.rhs * (h1 * h1 - h * h2))
            den = h * h
        return a - 5 * t, b - 7 * w, num, den


def poly_key(h) -> tuple:
    """Canonical sortable key of a monic polynomial: its non-leading coefficients, low first."""
    return tuple(encode(c) for c in h.coeffs()[:-1])


def scale_roots(R, h, s):
    """The monic polynomial (in the ring R) whose roots are s * (roots of h)."""
    c = h.coeffs()
    m = len(c) - 1
    out, sp = [None] * (m + 1), s ** 0
    for k in range(m, -1, -1):
        out[k] = c[k] * sp
        sp = sp * s
    return R(out)


def _power_sums(h):
    """p_0..p_{m-1} of the roots of the monic h (Newton's identities, no division)."""
    c = h.coeffs()
    m = len(c) - 1
    e = [(-1) ** i * c[m - i] for i in range(m + 1)]
    ps = [m * (c[m] ** 0)]
    for k in range(1, m):
        s = (-1) ** (k - 1) * k * e[k]
        for i in range(1, k):
            s = s + (-1) ** (i - 1) * e[i] * ps[k - i]
        ps.append(s)
    return ps


def _trace_mod(r, ps):
    """Sum of r(c) over the roots c of h, for r reduced mod h and ps = power sums of h."""
    t = ps[0] * 0
    for i, c in enumerate(r.coeffs()):
        t = t + c * ps[i]
    return t


# --------------------------------------------------------------------------
# the graphs
# --------------------------------------------------------------------------
class _Node:
    """One supersingular curve with its cyclic subgroups of each prime-power order."""

    def __init__(self, F, R, j, prime_powers, ells):
        self.j = j
        a, b = model(F, j)
        self.E = E = Curve(F, a, b)
        self.subs = {n: E.cyclic_subgroups(n) for n in prime_powers}
        self.index = {n: {poly_key(h): i for i, h in enumerate(hs)} for n, hs in self.subs.items()}
        self.psums = {n: [_power_sums(h) for h in hs] for n, hs in self.subs.items()}
        # candidates by x^{m-1} coefficient, to find the image subgroup quickly
        self.by_trace = {}
        for n, hs in self.subs.items():
            d = {}
            for i, h in enumerate(hs):
                d.setdefault(encode(-h[h.degree() - 1]), []).append(i)
            self.by_trace[n] = d
        self.kernels = {ell: E.cyclic_subgroups(ell) for ell in ells}
        # Aut(E)/{+-1} as permutations of each subgroup list
        self.scalings = aut_scalings(F, R, j)
        self.aut_perms = []
        for s in self.scalings:
            self.aut_perms.append({n: [self.index[n][poly_key(scale_roots(R, h, s))] for h in hs]
                                   for n, hs in self.subs.items()})


def gamma0_graphs(p: int, N: int, ells, check: bool = False):
    r"""The :math:`\ell`-isogeny graphs with :math:`\Gamma_0(N)` structure, for each ell in ells.

    Returns ``(labels, weights, rows, info)``:

    * ``labels[v]``: ``[a, b, c_0, c_1, ...]``: j = a + b t, followed by the non-leading
      coefficients (low degree first, each as a pair) of the kernel polynomials of
      :math:`C_q` on the fixed model, for the prime powers :math:`q^e \| N` in
      increasing order of q. C is the representative of its Aut(E)-orbit with the
      smallest label. Vertices are sorted by (b, a) and then by label.
    * ``weights[v]`` = :math:`\#\mathrm{Aut}(E, C)/2`.
    * ``rows[ell][v]``: sorted out-neighbours with repetition: one for each of the
      ell+1 subgroups K of order ell of E, namely the class of (E/K, C mod K).
    * ``info``: ``prime_powers``, ``label_degrees`` (degree of each kernel polynomial).

    With ``check=True`` the image subgroup is verified to be unique (slower).
    """
    if p < 5:
        raise ValueError("Gamma0 graphs need p >= 5 (short Weierstrass models)")
    if N < 1 or N % p == 0:
        raise ValueError("N must be positive and coprime to p")
    ells = sorted(set(ells))
    for ell in ells:
        if ell == p or N % ell == 0 or not flint.fmpz(ell).is_prime():
            raise ValueError(f"ell = {ell} must be a prime not dividing pN")
    F = Fp2(p)
    R = flint.fq_default_poly_ctx(F)
    js = supersingular_js(p)
    jindex = {encode(j): i for i, j in enumerate(js)}
    pps = sorted(q ** e for q, e in factorint(N).items())
    nodes = [_Node(F, R, j, pps, ells) for j in js]

    # ---- vertices: Aut-orbits of tuples (C_q)_q ----------------------------
    labels, weights, vid = [], [], []
    for i, nd in enumerate(nodes):
        def label(tup):
            out = list(encode(nd.j))
            for n, c in zip(pps, tup):
                for ab in poly_key(nd.subs[n][c]):
                    out.extend(ab)
            return out
        reps, where = [], {}
        for tup in itertools.product(*[range(len(nd.subs[n])) for n in pps]):
            if tup in where:
                continue
            orbit = {tuple(perm[n][c] for n, c in zip(pps, tup)) for perm in nd.aut_perms}
            rep = min(orbit, key=label)
            for t in orbit:
                where[t] = rep
            reps.append((label(rep), rep, len(nd.scalings) // len(orbit)))
        reps.sort()
        base = len(labels)
        num = {rep: base + k for k, (_, rep, _) in enumerate(reps)}
        for lab, _, w in reps:
            labels.append(lab)
            weights.append(w)
        vid.append(({t: num[r] for t, r in where.items()}, [rep for _, rep, _ in reps]))

    # ---- edges ----------------------------------------------------------------
    rows = {ell: [[] for _ in labels] for ell in ells}
    for i, nd in enumerate(nodes):
        E = nd.E
        reps = vid[i][1]
        own = vid[i][0]
        for ell in ells:
            for hK in nd.kernels[ell]:
                a2, b2, num, den = E.velu(hK, ell)
                j2 = j_invariant(F, a2, b2)
                i2 = jindex[encode(j2)]
                tgt = nodes[i2]
                s = _x_scaling(F, R, a2, b2, tgt.E.a, tgt.E.b)
                # image of every subgroup C_q of E in the list of the target curve
                img = {}
                for n in pps:
                    lst = []
                    for c, h in enumerate(nd.subs[n]):
                        if h.degree() == 1:
                            x0 = -h[0]
                            r = R([s * num(x0) / den(x0)])
                        else:
                            r = (s * num % h).mul_mod(den.inverse_mod(h), h)
                        tr = encode(_trace_mod(r, nd.psums[n][c]))
                        hits = [k for k in tgt.by_trace[n].get(tr, [])
                                if tgt.subs[n][k].compose_mod(r, h).is_zero()]
                        if check:
                            hits = [k for k, h2 in enumerate(tgt.subs[n])
                                    if h2.compose_mod(r, h).is_zero()]
                        if len(hits) != 1:
                            raise ArithmeticError(
                                f"p={p} N={N} ell={ell}: image subgroup not unique ({len(hits)})")
                        lst.append(hits[0])
                    img[n] = lst
                target_ids = vid[i2][0]
                for rep in reps:
                    t = tuple(img[n][c] for n, c in zip(pps, rep))
                    rows[ell][own[rep]].append(target_ids[t])
    for ell in ells:
        rows[ell] = [sorted(r) for r in rows[ell]]
    info = {"prime_powers": pps, "label_degrees": [n // 2 for n in pps],
            "model": "y^2 = x^3 + 1 (j = 0); y^2 = x^3 + x (j = 1728); "
                     "y^2 = x^3 + 3j(1728-j)x + 2j(1728-j)^2 otherwise"}
    return labels, weights, rows, info


def _x_scaling(F, R, a2, b2, A, B):
    r"""s with (x, y) -> (s x, ...) an isomorphism from y^2 = x^3 + a2 x + b2 to
    y^2 = x^3 + A x + B, i.e. :math:`A = s^2 a_2,\ B = s^3 b_2` (s = u^2 in Silverman,
    *AEC*, §III.1). For j = 0, 1728 any solution in F_{p^2} is taken: two solutions
    differ by an automorphism of the target, which does not change the vertex."""
    if a2 == F(0):
        roots = R([-B / b2, 0, 0, 1]).roots(multiplicities=False)
    elif b2 == F(0):
        roots = R([-A / a2, 0, 1]).roots(multiplicities=False)
    else:
        s = B * a2 / (A * b2)
        if s * s * a2 != A:
            raise ArithmeticError("curves are not isomorphic")
        return s
    if not roots:
        raise ArithmeticError("codomain is not F_{p^2}-isomorphic to the fixed model up to a "
                              "quadratic twist")
    return min(roots, key=encode)

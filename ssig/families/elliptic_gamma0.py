r"""Family ``elliptic_gamma0``: supersingular L-isogeny graphs of elliptic curves with
:math:`\Gamma_0(N)` level structure, N > 1. Mathematics in docs/MATH.md ("Level
structure"), computation in :mod:`ssig.gamma0`.

Vertices are pairs (E, C), C a cyclic subgroup of order N; an ell-isogeny phi maps
(E, C) to (E/ker phi, phi(C)). Graph ids are ``d1.N{N}.p{p}.L{...}`` with
``level_structure = "Gamma0"``.

One task = one pair (p, N) with gcd(N, p) = 1. It builds one base graph per degree
ell not dividing N (the matrix is stored) and one composite per requested set L
with |L| >= 2 whose elements are all coprime to N. Tasks are ordered by p, then N.

Options
-------
levels     list of levels N >= 2, e.g. [2, 3, ..., 12]
ells       list of prime degrees for base graphs
sets       list of degree sets for composites
pmin, pmax primes p with max(pmin, 5) <= p <= pmax; pmax = None means "forever"
           (p = 2, 3 are excluded: the computation uses short Weierstrass models)
sets_pmax  composites only for p <= sets_pmax (default: pmax)
ell_pmax   per-degree caps {ell: pmax}, as for the family ``elliptic``
"""
from __future__ import annotations

from math import gcd

from ..gamma0 import gamma0_graphs
from ..sparse import SparseGraph
from .base import Composite, Family, Task, TaskResult, register
from .elliptic import primes_from

LABEL_KIND = "Fp2+Gamma0"
DEFAULT_LEVELS = tuple(range(2, 13))


def graph_id(p: int, N: int, L) -> str:
    return f"d1.N{N}.p{p}.L{'-'.join(str(x) for x in sorted(L))}"


def params_for(p: int, N: int, L) -> dict:
    return {"dimension": 1, "p": p, "L": sorted(L), "N": N, "level_structure": "Gamma0",
            "polarization": "principal", "mu": None, "rm_disc": None, "mu_norm": None}


@register
class EllipticGamma0(Family):
    name = "elliptic_gamma0"
    dimension = 1

    def __init__(self, levels=DEFAULT_LEVELS, ells=(2, 3, 5, 7, 11, 13), sets=(), pmin=5,
                 pmax=None, sets_pmax=None, ell_pmax=None):
        levels = sorted({int(N) for N in levels})
        if any(N < 2 for N in levels):
            raise ValueError("levels must be >= 2 (N = 1 is the family 'elliptic')")
        super().__init__(levels=levels, ells=sorted(set(ells)),
                         sets=[sorted(set(s)) for s in sets], pmin=max(int(pmin), 5), pmax=pmax,
                         sets_pmax=sets_pmax,
                         ell_pmax={int(k): int(v) for k, v in (ell_pmax or {}).items()})

    def tasks(self):
        o = self.options
        cap = o["ell_pmax"]
        sp = o["sets_pmax"] if o["sets_pmax"] is not None else o["pmax"]
        for p in primes_from(o["pmin"], o["pmax"]):
            ok = lambda l: p <= cap.get(l, p)  # noqa: E731
            ells = [l for l in o["ells"] if ok(l)]
            sets = [s for s in o["sets"] if all(ok(l) for l in s)] if (sp is None or p <= sp) else []
            if not ells and not sets:
                if o["ells"] and all(l in cap and p > cap[l] for l in o["ells"]):
                    return  # every degree is capped below p: nothing more to do
                continue
            for N in o["levels"]:
                if gcd(N, p) != 1:
                    continue
                payload = {"p": p, "N": N, "ells": ells, "sets": sets}
                ids = tuple(self.expected_ids(payload))
                if ids:
                    yield Task(self.name, f"{self.name}:N={N}:p={p}", payload, ids, (p, N))

    @staticmethod
    def _plan(payload):
        p, N = payload["p"], payload["N"]
        good = lambda l: l != p and N % l != 0  # noqa: E731
        sets = [s for s in payload["sets"] if len(s) >= 2 and all(good(l) for l in s)]
        bases = sorted({l for l in payload["ells"] if good(l)} | {x for s in sets for x in s})
        return p, N, bases, sets

    def expected_ids(self, payload):
        p, N, bases, sets = self._plan(payload)
        return [graph_id(p, N, [l]) for l in bases] + [graph_id(p, N, s) for s in sets]

    def run(self, payload, have=frozenset(), load=None) -> TaskResult:
        p, N, bases, sets = self._plan(payload)
        res = TaskResult()
        todo = [ell for ell in bases if graph_id(p, N, [ell]) not in have]
        if todo:
            # The vertex list depends only on (p, N), so graphs added later to the same
            # pack share labels and weights with the ones already there.
            labels, weights, rows, info = gamma0_graphs(p, N, todo)
            for ell in todo:
                res.base.append(SparseGraph.from_neighbour_lists(
                    graph_id(p, N, [ell]), self.name, params_for(p, N, [ell]), rows[ell],
                    labels, weights, label_kind=LABEL_KIND, extra=info))
        for s in sets:
            gid = graph_id(p, N, s)
            if gid not in have:
                res.composites.append(
                    Composite(gid, params_for(p, N, s), [graph_id(p, N, [l]) for l in s]))
        return res

    def pack_path(self, payload):
        p, N = payload["p"], payload["N"]
        return f"packs/d1/N{N}/{p // 10000:03d}/p{p}.ssgpack"

r"""Family ``elliptic``: supersingular L-isogeny graphs of elliptic curves over
:math:`\mathbb{F}_{p^2}` with no level structure (N = 1). Mathematics in docs/MATH.md.

One task = one prime p. It enumerates the supersingular j-invariants once,
builds one base graph per degree ell (the matrix A_ell is stored), and one
composite per requested set L with |L| >= 2 (A_L = sum A_ell, not stored).

Options
-------
ells       list of prime degrees for base graphs, e.g. [2, 3, 5, 7, 11, 13]
sets       list of degree sets for composites, e.g. [[2, 3], [3, 5]]
pmin, pmax primes p with pmin <= p <= pmax; pmax = None means "forever"
sets_pmax  composites only for p <= sets_pmax (default: pmax)
ell_pmax   per-degree caps {ell: pmax}: the single-degree graph for ell is built
           only for p <= pmax (and sets containing ell only below it too)
"""
from __future__ import annotations

import itertools

import flint

from ..field import encode
from ..graph import aut_weight, ell_adjacency
from ..sparse import SparseGraph
from ..supersingular import supersingular_js
from .base import Composite, Family, Task, TaskResult, register


def graph_id(p: int, L) -> str:
    return f"d1.N1.p{p}.L{'-'.join(str(x) for x in sorted(L))}"


def params_for(p: int, L) -> dict:
    return {"dimension": 1, "p": p, "L": sorted(L), "N": 1, "level_structure": "none",
            "polarization": "principal", "mu": None, "rm_disc": None, "mu_norm": None}


def primes_from(lo: int, hi: int | None):
    n = max(2, lo)
    while hi is None or n <= hi:
        if flint.fmpz(n).is_prime():
            yield n
        n += 1


@register
class Elliptic(Family):
    name = "elliptic"
    dimension = 1

    def __init__(self, ells=(2, 3, 5, 7, 11, 13), sets=(), pmin=2, pmax=None, sets_pmax=None,
                 ell_pmax=None):
        super().__init__(ells=sorted(set(ells)), sets=[sorted(set(s)) for s in sets],
                         pmin=pmin, pmax=pmax, sets_pmax=sets_pmax,
                         ell_pmax={int(k): int(v) for k, v in (ell_pmax or {}).items()})

    def tasks(self):
        o = self.options
        sp = o["sets_pmax"] if o["sets_pmax"] is not None else o["pmax"]
        for p in primes_from(o["pmin"], o["pmax"]):
            cap = o["ell_pmax"]
            ok = lambda l: p <= cap.get(l, p)  # noqa: E731
            ells = [l for l in o["ells"] if ok(l)]
            sets = [s for s in o["sets"] if all(ok(l) for l in s)] if (sp is None or p <= sp) else []
            if not ells and not sets:
                if o["ells"] and all(l in cap and p > cap[l] for l in o["ells"]):
                    return  # every degree is capped below p: nothing more to do
                continue
            payload = {"p": p, "ells": ells, "sets": sets}
            yield Task(self.name, f"{self.name}:p={p}", payload,
                       tuple(self.expected_ids(payload)), (p,))

    @staticmethod
    def _plan(payload):
        p = payload["p"]
        sets = [s for s in payload["sets"] if p not in s and len(s) >= 2]
        bases = sorted({l for l in payload["ells"] if l != p} | {x for s in sets for x in s})
        return p, bases, sets

    def expected_ids(self, payload):
        p, bases, sets = self._plan(payload)
        return [graph_id(p, [l]) for l in bases] + [graph_id(p, s) for s in sets]

    def run(self, payload, have=frozenset(), load=None) -> TaskResult:
        p, bases, sets = self._plan(payload)
        res = TaskResult()
        js = labels = weights = None
        for ell in bases:
            gid = graph_id(p, [ell])
            if gid in have:
                continue
            if js is None:
                js = supersingular_js(p)
                labels = [encode(j) for j in js]
                weights = [aut_weight(p, k) for k in labels]
            rows = ell_adjacency(p, ell, js)
            res.base.append(SparseGraph.from_neighbour_lists(
                gid, self.name, params_for(p, [ell]), rows, labels, weights))
        for s in sets:
            gid = graph_id(p, s)
            if gid not in have:
                res.composites.append(Composite(gid, params_for(p, s), [graph_id(p, [l]) for l in s]))
        return res

    def pack_path(self, payload):
        p = payload["p"]
        return f"packs/d1/N1/{p // 10000:03d}/p{p}.ssgpack"


def all_subsets(base, min_size=2):
    base = sorted(set(base))
    return [list(c) for k in range(min_size, len(base) + 1) for c in itertools.combinations(base, k)]

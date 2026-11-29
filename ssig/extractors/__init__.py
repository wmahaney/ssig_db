"""Metadata extractors: pure functions SparseGraph -> dict of invariants.

Each extractor has a ``name``, an integer ``version`` (bump it when its output
changes; the harvester then recomputes it) and a ``max_vertices`` limit above
which it is skipped (recorded as ``{"skipped": "n > max_vertices"}`` so a later
run with a higher limit, or a faster algorithm, fills it in).

Adding an invariant = writing one function in a module here and decorating it
with ``@extractor(...)``.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from ..sparse import SparseGraph

EXTRACTORS: dict[str, "Extractor"] = {}


@dataclass
class Extractor:
    name: str
    version: int
    fn: Callable[[SparseGraph], dict]
    max_vertices: int | None = None
    description: str = ""

    def __call__(self, g: SparseGraph) -> dict:
        if self.max_vertices is not None and g.n > self.max_vertices:
            return {"skipped": f"n={g.n} > max_vertices={self.max_vertices}"}
        return self.fn(g)


def extractor(name: str, version: int, max_vertices: int | None = None, description: str = ""):
    def deco(fn):
        EXTRACTORS[name] = Extractor(name, version, fn, max_vertices, description or fn.__doc__ or "")
        return fn
    return deco


def run_extractors(g: SparseGraph, names: list[str] | None = None, limits: dict | None = None):
    """Return metadata rows for graph g."""
    rows = []
    for name in (names or list(EXTRACTORS)):
        ex = EXTRACTORS[name]
        if limits and name in limits:
            ex = Extractor(ex.name, ex.version, ex.fn, limits[name], ex.description)
        t = time.perf_counter()
        data = ex(g)
        rows.append({"graph_id": g.id, "extractor": name, "version": ex.version, "data": data,
                     "seconds": round(time.perf_counter() - t, 4)})
    return rows


from . import basic, distance, hecke, spectral  # noqa: E402,F401

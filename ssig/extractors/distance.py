"""Distance invariants of the underlying undirected simple graph."""
from __future__ import annotations

import numpy as np
from scipy.sparse.csgraph import connected_components, shortest_path

from collections import deque
from . import extractor


def _undirected(g):
    A = g.A.copy().tolil()
    A.setdiag(0)
    A = A.tocsr()
    A.eliminate_zeros()
    U = ((A + A.T) > 0).astype(np.int8)
    return U.tocsr()


@extractor("distance", 1, max_vertices=6000, description="connectivity, diameter")
def distance(g):
    U = _undirected(g)
    ncomp, _ = connected_components(U, directed=False)
    if ncomp > 1:
        return {"num_components": int(ncomp), "diameter": None}
    D = shortest_path(U, method="D", directed=False, unweighted=True)
    return {"num_components": 1, "diameter": int(D.max())}


@extractor("girth", 1, max_vertices=20000, description="girth of the underlying simple graph")
def girth(g):
    U = _undirected(g)
    nb = [U.indices[U.indptr[i]:U.indptr[i + 1]].tolist() for i in range(g.n)]
    return {"girth": girth_bfs(nb)}


def girth_bfs(nb: list[list[int]]) -> int | None:
    """Shortest cycle length (simple graph) by BFS from every vertex, pruned:
    once a cycle of length c is known, a BFS only needs depth < c/2."""
    n, best = len(nb), None
    for s in range(n):
        dist = {s: 0}
        par = {s: -1}
        q = deque([s])
        while q:
            u = q.popleft()
            du = dist[u]
            if best is not None and 2 * du + 1 >= best:
                break
            for v in nb[u]:
                if v not in dist:
                    dist[v], par[v] = du + 1, u
                    q.append(v)
                elif par[u] != v:
                    c = du + dist[v] + 1
                    if best is None or c < best:
                        best = c
        if best == 3:
            return 3
    return best

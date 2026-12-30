"""Counting invariants (cheap; no size limit)."""
from __future__ import annotations

import numpy as np

from . import extractor


@extractor("basic", 1, description="vertex/edge/loop counts, F_p-vertices, mass")
def basic(g):
    A = g.A.tocoo()
    n = g.n
    off = A.row != A.col
    loops = int(A.data[~off].sum())
    loop_vertices = int(np.count_nonzero(A.data[~off]))
    pairs = set(zip(np.minimum(A.row[off], A.col[off]).tolist(),
                    np.maximum(A.row[off], A.col[off]).tolist()))
    multi = {(min(r, c), max(r, c)) for r, c, v in zip(A.row[off], A.col[off], A.data[off]) if v >= 2}
    out = {
        "num_vertices": n,
        "degree": g.degree,
        "num_directed_edges": int(A.data.sum()),
        "num_edges": len(pairs),
        "num_loops": loops,
        "num_loop_vertices": loop_vertices,
        "num_multi_edges": len(multi),
        "is_simple": loops == 0 and not multi,
        "mass": float(np.sum(1.0 / g.weights)),
    }
    if g.label_kind.startswith("Fp2"):  # the first two label columns are j = a + b t
        p = g.params["p"]
        lab = g.labels
        out["num_fp_vertices"] = int(np.count_nonzero(lab[:, 1] == 0))
        out["has_j0"] = bool(np.any((lab[:, 0] == 0) & (lab[:, 1] == 0)))
        out["has_j1728"] = bool(np.any((lab[:, 0] == 1728 % p) & (lab[:, 1] == 0)))
        out["p_mod_12"] = p % 12
    return out

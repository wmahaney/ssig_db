"""Sparse graph container and its on-disk format.

A :class:`SparseGraph` is the primary datum of the store: a square sparse
matrix ``A`` (CSR, int32 multiplicities) on ``n`` vertices, plus vertex labels
and vertex weights. Everything else (spectra, diameters, ...) is metadata
computed *from* this object by extractors and stored separately.

On disk one graph is one ``.npz`` file (NumPy zip archive, compressed) with:

=================  ========  ==============================================
key                dtype     content
=================  ========  ==============================================
``indptr``         int64     CSR row pointer, length n+1
``indices``        int32     CSR column indices, length nnz
``data``           int32     CSR values (edge multiplicities), length nnz
``labels``         int64     vertex labels, shape (n, k); for g = 1, k = 2 and
                             row i = (a, b) meaning j = a + b t in F_{p^2}
``weights``        int64     vertex weights w_v = #Aut(v)/2, length n
``meta``           str       JSON: id, family, params, label_kind, format version
=================  ========  ==============================================

Files are written atomically (temporary file in the same directory, then
``os.replace``), so a killed process never leaves a half-written graph.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
from dataclasses import dataclass, field

import numpy as np
import scipy.sparse as sp

FORMAT_VERSION = 1


@dataclass
class SparseGraph:
    id: str
    family: str
    params: dict
    A: sp.csr_matrix
    labels: np.ndarray
    weights: np.ndarray
    label_kind: str = "Fp2"
    extra: dict = field(default_factory=dict)

    @property
    def n(self) -> int:
        return self.A.shape[0]

    @property
    def nnz(self) -> int:
        return int(self.A.nnz)

    @property
    def degree(self) -> int | None:
        """Common row sum if the graph is out-regular, else None."""
        rs = np.asarray(self.A.sum(axis=1)).ravel()
        return int(rs[0]) if len(rs) and np.all(rs == rs[0]) else None

    @staticmethod
    def from_neighbour_lists(id, family, params, rows, labels, weights, **kw) -> "SparseGraph":
        n = len(rows)
        r = np.repeat(np.arange(n), [len(x) for x in rows])
        c = np.fromiter((k for row in rows for k in row), dtype=np.int64, count=len(r))
        A = sp.csr_matrix((np.ones(len(r), dtype=np.int32), (r, c)), shape=(n, n))
        A.sum_duplicates()
        A.sort_indices()
        return SparseGraph(id, family, params, A.astype(np.int32),
                           np.asarray(labels, dtype=np.int64).reshape(n, -1),
                           np.asarray(weights, dtype=np.int64), **kw)

    def neighbour_lists(self) -> list[list[int]]:
        A = self.A
        return [np.repeat(A.indices[A.indptr[i]:A.indptr[i + 1]],
                          A.data[A.indptr[i]:A.indptr[i + 1]]).tolist() for i in range(self.n)]

    # ---------------------------------------------------------------- io
    def to_bytes(self) -> bytes:
        meta = {"format_version": FORMAT_VERSION, "id": self.id, "family": self.family,
                "params": self.params, "label_kind": self.label_kind, "extra": self.extra}
        buf = io.BytesIO()
        np.savez_compressed(buf, indptr=self.A.indptr.astype(np.int64),
                            indices=self.A.indices.astype(np.int32),
                            data=self.A.data.astype(np.int32), labels=self.labels,
                            weights=self.weights, meta=np.array(json.dumps(meta)))
        return buf.getvalue()

    @staticmethod
    def from_bytes(b: bytes) -> "SparseGraph":
        z = np.load(io.BytesIO(b), allow_pickle=False)
        meta = json.loads(str(z["meta"]))
        n = len(z["indptr"]) - 1
        A = sp.csr_matrix((z["data"], z["indices"], z["indptr"]), shape=(n, n))
        return SparseGraph(meta["id"], meta["family"], meta["params"], A, z["labels"],
                           z["weights"], meta.get("label_kind", "Fp2"), meta.get("extra", {}))

    def save(self, path: str) -> str:
        """Atomically write to ``path``; return the sha256 of the bytes written."""
        b = self.to_bytes()
        atomic_write_bytes(path, b)
        return hashlib.sha256(b).hexdigest()

    @staticmethod
    def load(path: str) -> "SparseGraph":
        with open(path, "rb") as f:
            return SparseGraph.from_bytes(f.read())


def combine(graphs: list[SparseGraph], id: str, params: dict) -> SparseGraph:
    """Union graph on a common vertex set: A = sum of the A's (e.g. A_L = sum A_ell)."""
    g0 = graphs[0]
    for g in graphs[1:]:
        if g.n != g0.n or not np.array_equal(g.labels, g0.labels):
            raise ValueError("graphs must share the same vertex list")
    A = g0.A.copy()
    for g in graphs[1:]:
        A = A + g.A
    return SparseGraph(id, g0.family, params, A.tocsr().astype(np.int32), g0.labels,
                       g0.weights, g0.label_kind)


def atomic_write_bytes(path: str, data: bytes) -> None:
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, f".{os.path.basename(path)}.tmp-{os.getpid()}")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def atomic_write_text(path: str, text: str) -> None:
    atomic_write_bytes(path, text.encode("utf-8"))

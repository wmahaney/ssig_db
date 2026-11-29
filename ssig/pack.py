r"""Compact on-disk format: one *pack* file per task (e.g. per prime p).

Why: the first store kept one ``.npz`` per graph with full CSR arrays and its own
copy of the vertex labels. A pack instead stores the vertex labels and weights
once, and each graph as its **upper triangle** only, LZMA-compressed. That is
4-5x smaller per matrix and close to the information-theoretic size
(about :math:`\tfrac12 n d \log_2 n` bits for an n-vertex out-degree-d graph).

Upper triangle suffices for Brandt-type graphs: they satisfy
:math:`w_{j'} A_{jj'} = w_j A_{j'j}` (docs/MATH.md), so for j < j',
:math:`A_{j'j} = A_{jj'} w_{j'} / w_j`. The encoder checks that the
reconstruction is exact and otherwise stores the full matrix (``"full"``), so
the format is safe for future families without that symmetry.

File layout: an uncompressed NumPy ``.npz`` (a zip) whose members are uint8
arrays holding LZMA streams, plus ``meta`` (JSON):

``meta``          {"format": "ssig-pack", "version": 1, "graphs": {id: {...}}, ...}
``labels``        LZMA(labels as little-endian ``label_dtype``, shape (n, k))
``weights``       LZMA(weights as little-endian ``weight_dtype``)
``g/<id>``        LZMA(row_counts || columns) of the stored entries, entries of a row
                  repeated by multiplicity, columns ascending

All graphs in one pack share the vertex list. Writes are atomic.
"""
from __future__ import annotations

import hashlib
import io
import json
import lzma
import os

import numpy as np
import scipy.sparse as sp

from .sparse import SparseGraph, atomic_write_bytes

PACK_VERSION = 1
SUFFIX = ".ssgpack"


def _uint_dtype(maxval: int) -> str:
    for dt in ("<u1", "<u2", "<u4", "<u8"):
        if maxval <= np.iinfo(np.dtype(dt)).max:
            return dt
    raise OverflowError


def _z(a: np.ndarray) -> np.ndarray:
    return np.frombuffer(lzma.compress(np.ascontiguousarray(a).tobytes(), preset=9), dtype=np.uint8)


def _unz(b: np.ndarray, dtype: str) -> np.ndarray:
    return np.frombuffer(lzma.decompress(b.tobytes()), dtype=np.dtype(dtype))


def _encode_matrix(A: sp.csr_matrix, w: np.ndarray):
    """Return (encoding, counts, cols)."""
    C = A.tocoo()
    for enc in ("ut", "full"):
        m = C.row <= C.col if enc == "ut" else np.ones(C.nnz, bool)
        rows = np.repeat(C.row[m], C.data[m])
        cols = np.repeat(C.col[m], C.data[m])
        order = np.lexsort((cols, rows))
        rows, cols = rows[order], cols[order]
        counts = np.bincount(rows, minlength=A.shape[0])
        if enc == "full" or (_decode_matrix(enc, counts, cols, w, A.shape[0]) != A).nnz == 0:
            return enc, counts, cols
    raise AssertionError("unreachable")


def _decode_matrix(enc, counts, cols, w, n) -> sp.csr_matrix:
    rows = np.repeat(np.arange(n), counts)
    U = sp.csr_matrix((np.ones(len(cols), dtype=np.int64), (rows, cols.astype(np.int64))),
                      shape=(n, n))
    U.sum_duplicates()
    if enc == "full":
        return U.astype(np.int32)
    S = sp.triu(U, k=1).tocoo()
    wf = w.astype(np.int64)
    num = S.data * wf[S.col]
    if np.any(num % wf[S.row]):
        raise ValueError("non-integral reconstruction")
    L = sp.csr_matrix((num // wf[S.row], (S.col, S.row)), shape=(n, n))
    return (U + L).tocsr().astype(np.int32)


def write_pack(path: str, graphs: list[SparseGraph], extra_meta: dict | None = None) -> tuple[str, int]:
    """Atomically write graphs (sharing one vertex list) to path. Returns (sha256, bytes)."""
    g0 = graphs[0]
    labels, w = np.asarray(g0.labels), np.asarray(g0.weights)
    for g in graphs[1:]:
        if not (np.array_equal(g.labels, labels) and np.array_equal(g.weights, w)):
            raise ValueError("graphs in one pack must share labels and weights")
    ldt = _uint_dtype(int(labels.max()) if labels.size else 0)
    wdt = _uint_dtype(int(w.max()) if w.size else 0)
    arrays = {"labels": _z(labels.astype(ldt)), "weights": _z(w.astype(wdt))}
    meta = {"format": "ssig-pack", "version": PACK_VERSION, "n": int(g0.n),
            "label_shape": list(labels.shape), "label_dtype": ldt, "weight_dtype": wdt,
            "label_kind": g0.label_kind, "graphs": {}, **(extra_meta or {})}
    for g in graphs:
        enc, counts, cols = _encode_matrix(g.A, w)
        cdt, kdt = _uint_dtype(int(counts.max()) if counts.size else 0), _uint_dtype(max(g.n - 1, 0))
        arrays[f"g/{g.id}"] = _z(np.concatenate([counts.astype(cdt).view(np.uint8),
                                                 cols.astype(kdt).view(np.uint8)]))
        meta["graphs"][g.id] = {"family": g.family, "params": g.params, "encoding": enc,
                                "count_dtype": cdt, "col_dtype": kdt, "entries": int(len(cols)),
                                "extra": g.extra}
    arrays["meta"] = np.frombuffer(json.dumps(meta).encode(), dtype=np.uint8)
    buf = io.BytesIO()
    np.savez(buf, **arrays)
    b = buf.getvalue()
    atomic_write_bytes(path, b)
    return hashlib.sha256(b).hexdigest(), len(b)


def read_meta(path: str) -> dict:
    with np.load(path, allow_pickle=False) as z:
        return json.loads(z["meta"].tobytes().decode())


def read_pack(path: str, ids: list[str] | None = None) -> dict[str, SparseGraph]:
    with np.load(path, allow_pickle=False) as z:
        meta = json.loads(z["meta"].tobytes().decode())
        n = meta["n"]
        labels = _unz(z["labels"], meta["label_dtype"]).astype(np.int64).reshape(meta["label_shape"])
        w = _unz(z["weights"], meta["weight_dtype"]).astype(np.int64)
        out = {}
        for gid in (ids or list(meta["graphs"])):
            gm = meta["graphs"][gid]
            raw = lzma.decompress(z[f"g/{gid}"].tobytes())
            cs = np.dtype(gm["count_dtype"]).itemsize * n
            counts = np.frombuffer(raw[:cs], dtype=np.dtype(gm["count_dtype"])).astype(np.int64)
            cols = np.frombuffer(raw[cs:], dtype=np.dtype(gm["col_dtype"])).astype(np.int64)
            A = _decode_matrix(gm["encoding"], counts, cols, w, n)
            out[gid] = SparseGraph(gid, gm["family"], gm["params"], A, labels, w,
                                   meta.get("label_kind", "Fp2"), gm.get("extra", {}))
    return out


def add_to_pack(path: str, graphs: list[SparseGraph], extra_meta=None) -> tuple[str, int]:
    """Write graphs into the pack at path, keeping graphs already there (rewrites atomically)."""
    existing = read_pack(path) if os.path.exists(path) else {}
    for g in graphs:
        existing[g.id] = g
    return write_pack(path, list(existing.values()), extra_meta)

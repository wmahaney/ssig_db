"""On-disk layout.

data/index.json                      metadata for every graph (small, web-facing)
data/graphs/d{g}/N{N}/p{p}/L{l1-l2-...}.json  one full graph per file

See docs/SCHEMA.md for field definitions.
"""
from __future__ import annotations

import datetime as _dt
import json
import os

from . import SCHEMA_VERSION
from .field import modulus_coeffs, modulus_string

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def L_label(L) -> str:
    return "-".join(str(x) for x in sorted(L))


def graph_id(dimension: int, N: int, p: int, L) -> str:
    return f"d{dimension}.N{N}.p{p}.L{L_label(L)}"


def graph_path(dimension: int, N: int, p: int, L) -> str:
    return f"data/graphs/d{dimension}/N{N}/p{p}/L{L_label(L)}.json"


def _params(G) -> dict:
    return {
        "dimension": G.dimension,
        "p": G.p,
        "L": list(G.L),
        "L_label": ",".join(str(x) for x in G.L),
        "num_degrees": len(G.L),
        "N": G.N,
        "level_structure": G.level_structure,
        "polarization": G.polarization,
        "mu": G.mu,
        "rm_disc": G.rm_disc,
        "mu_norm": G.mu_norm,
    }


def make_records(G, inv: dict, extra: dict, charpoly_max_vertices: int):
    gid = graph_id(G.dimension, G.N, G.p, G.L)
    path = graph_path(G.dimension, G.N, G.p, G.L)
    entry = {"id": gid, **_params(G), **inv, "graph_file": path}
    full = {
        "schema_version": SCHEMA_VERSION,
        "id": gid,
        **_params(G),
        "field": {
            "p": G.p,
            "degree": 2,
            "generator": "t",
            "modulus": modulus_coeffs(G.p),
            "modulus_str": modulus_string(G.p),
        },
        "vertex_encoding": "j = a + b*t, stored as [a, b]",
        "vertices": [list(v) for v in G.vertices],
        "weights": G.weights,
        "adjacency": G.adjacency,
        "adjacency_by_ell": {str(ell): G.adjacency_by_ell[ell] for ell in G.L},
        "eigenvalues": extra["eigenvalues"],
        "charpoly_factors": None,
    }
    if "charpoly_factors" in extra and G.n <= charpoly_max_vertices:
        full["charpoly_factors"] = [
            {"coeffs": [str(c) for c in cs], "multiplicity": m}
            for cs, m in extra["charpoly_factors"]
        ]
    return entry, full


def write_graph(full: dict, root: str = ROOT) -> None:
    path = os.path.join(root, graph_path(full["dimension"], full["N"], full["p"], full["L"]))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(full, f, separators=(",", ":"))


def load_index(root: str = ROOT) -> dict:
    path = os.path.join(root, "data", "index.json")
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return {"schema_version": SCHEMA_VERSION, "generated": None, "entries": []}


def save_index(entries: list[dict], root: str = ROOT) -> None:
    entries = sorted(entries, key=lambda e: (e["dimension"], e["N"], e["p"], len(e["L"]), e["L"]))
    doc = {
        "schema_version": SCHEMA_VERSION,
        "generated": _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat(),
        "count": len(entries),
        "entries": entries,
    }
    path = os.path.join(root, "data", "index.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("{")
        head = {k: v for k, v in doc.items() if k != "entries"}
        f.write(",".join(f"{json.dumps(k)}:{json.dumps(v)}" for k, v in head.items()))
        f.write(',"entries":[\n')
        f.write(",\n".join(json.dumps(e, separators=(",", ":")) for e in entries))
        f.write("\n]}\n")

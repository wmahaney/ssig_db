"""On-disk layout.

data/index.json                      metadata for every graph (small, web-facing)
data/graphs/d{g}/N{L}/p{p}/l{ell}.json  one full graph per file

See docs/SCHEMA.md for field definitions.
"""
from __future__ import annotations

import datetime as _dt
import json
import os

from . import SCHEMA_VERSION
from .field import modulus_coeffs, modulus_string

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def graph_id(dimension: int, level: int, p: int, ell: int) -> str:
    return f"d{dimension}.N{level}.p{p}.l{ell}"


def graph_path(dimension: int, level: int, p: int, ell: int) -> str:
    return f"data/graphs/d{dimension}/N{level}/p{p}/l{ell}.json"


def make_records(G, inv: dict, extra: dict, charpoly_max_vertices: int):
    gid = graph_id(G.dimension, G.level, G.p, G.ell)
    path = graph_path(G.dimension, G.level, G.p, G.ell)
    entry = {
        "id": gid,
        "dimension": G.dimension,
        "p": G.p,
        "ell": G.ell,
        "L": G.level,
        "level_structure": G.level_structure,
        **inv,
        "graph_file": path,
    }
    full = {
        "schema_version": SCHEMA_VERSION,
        "id": gid,
        "dimension": G.dimension,
        "p": G.p,
        "ell": G.ell,
        "L": G.level,
        "level_structure": G.level_structure,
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
    path = os.path.join(root, graph_path(full["dimension"], full["L"], full["p"], full["ell"]))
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
    entries = sorted(entries, key=lambda e: (e["dimension"], e["L"], e["p"], e["ell"]))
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

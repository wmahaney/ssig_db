"""Export (part of) a store to the website format of docs/SCHEMA.md (schema v2):
``<out>/index.json`` and ``<out>/graphs/d{g}/N{N}/p{p}/L{...}.json``.

The store is the source of truth; this is a derived, size-limited view.
"""
from __future__ import annotations

import datetime as _dt
import json
import logging
import os

from . import SCHEMA_VERSION
from .field import modulus_coeffs, modulus_string
from .sparse import atomic_write_text

log = logging.getLogger("ssig.harvest")

PARAM_KEYS = ["dimension", "p", "L", "N", "level_structure", "polarization", "mu",
              "rm_disc", "mu_norm"]
HEAVY = {"eigenvalues", "charpoly_factors", "skipped", "spectrum_method", "num_components"}
NULLABLE = ["girth", "diameter", "charpoly_factor_degrees", "lambda2", "lambda_second",
            "lambda_min", "spectral_gap", "one_sided_gap"]


def _label(L):
    return "-".join(str(x) for x in L)


def graph_file(params) -> str:
    return (f"graphs/d{params['dimension']}/N{params['N']}/p{params['p']}/"
            f"L{_label(params['L'])}.json")


def entry_for(row: dict, meta: dict, out_prefix: str) -> dict:
    P = row["params"]
    e = {"id": row["id"], **{k: P.get(k) for k in PARAM_KEYS}}
    e["L_label"] = ",".join(str(x) for x in P["L"])
    e["num_degrees"] = len(P["L"])
    for k in NULLABLE:
        e[k] = None
    for m in meta.values():
        e.update({k: v for k, v in m["data"].items() if k not in HEAVY})
    e["graph_file"] = f"{out_prefix}/{graph_file(P)}"
    return e


def graph_json(store, row: dict, meta: dict) -> dict:
    g = store.load_graph(row)
    P = row["params"]
    if row["kind"] == "composite":
        comps = {str(store.catalog.graph(c)["params"]["L"][0]): store.load_graph(store.catalog.graph(c))
                 for c in row["components"]}
    else:
        comps = {str(P["L"][0]): g}
    p = P["p"]
    level = {}
    if P.get("level_structure") == "Gamma0":
        # the kernel-polynomial layout is in the extra of a base graph
        info = next(iter(comps.values())).extra
        level = {"level": {"N": P["N"], "structure": "Gamma0", **info},
                 "vertex_encoding": "[a, b, c...]: j = a + b*t, then the non-leading coefficients "
                                    "(low degree first, each as a pair u, v meaning u + v*t) of the "
                                    "kernel polynomials of the q-primary parts of C on level.model, "
                                    "for the prime powers in level.prime_powers, of degrees "
                                    "level.label_degrees"}
    return {
        "schema_version": SCHEMA_VERSION, "id": row["id"],
        **{k: P.get(k) for k in PARAM_KEYS},
        "L_label": ",".join(str(x) for x in P["L"]), "num_degrees": len(P["L"]),
        "field": {"p": p, "degree": 2, "generator": "t", "modulus": modulus_coeffs(p),
                  "modulus_str": modulus_string(p)},
        "vertex_encoding": "j = a + b*t, stored as [a, b]",
        "vertices": g.labels.tolist(),
        "weights": g.weights.tolist(),
        "adjacency": g.neighbour_lists(),
        "adjacency_by_ell": {k: v.neighbour_lists() for k, v in comps.items()},
        "eigenvalues": meta.get("spectral", {}).get("data", {}).get("eigenvalues"),
        "charpoly_factors": meta.get("hecke", {}).get("data", {}).get("charpoly_factors"),
        **level,
    }


def export(store, out: str, pmax: int | None = 2000, max_vertices: int = 400):
    cat = store.catalog
    rows = cat.graphs("p <= ?", (pmax,)) if pmax else cat.graphs()
    prefix = os.path.basename(os.path.normpath(out))
    entries = []
    for row in rows:
        meta = cat.metadata(row["id"])
        e = entry_for(row, meta, prefix)
        if row["n"] <= max_vertices:
            atomic_write_text(os.path.join(out, graph_file(row["params"])),
                              json.dumps(graph_json(store, row, meta), separators=(",", ":")))
        else:
            e["graph_file"] = None
        entries.append(e)
    entries.sort(key=lambda e: (e["dimension"], e["N"], e["p"], len(e["L"]), e["L"]))
    head = {"schema_version": SCHEMA_VERSION,
            "generated": _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat(),
            "count": len(entries)}
    body = ",\n".join(json.dumps(e, separators=(",", ":")) for e in entries)
    text = "{" + ",".join(f"{json.dumps(k)}:{json.dumps(v)}" for k, v in head.items())
    text += ',"entries":[\n' + body + "\n]}\n"
    atomic_write_text(os.path.join(out, "index.json"), text)
    log.info("export: %d entries to %s", len(entries), out)
    return len(entries)

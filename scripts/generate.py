#!/usr/bin/env python3
"""Generate supersingular ell-isogeny graphs and (re)build data/index.json.

Example:
    python scripts/generate.py --pmax 2000 --ells 2,3,5,7,11,13 --jobs 4
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import flint  # noqa: E402

from ssig.graph import build_graph, invariants  # noqa: E402
from ssig.store import load_index, make_records, save_index, write_graph  # noqa: E402
from ssig.supersingular import supersingular_js  # noqa: E402


def primes_in(lo: int, hi: int) -> list[int]:
    return [n for n in range(max(2, lo), hi + 1) if flint.fmpz(n).is_prime()]


def work(args):
    p, ells, cp_max = args
    js = supersingular_js(p)
    out = []
    for ell in ells:
        if ell == p:
            continue
        G = build_graph(p, ell, vertices=js)
        inv, extra = invariants(G, charpoly=True)
        entry, full = make_records(G, inv, extra, cp_max)
        write_graph(full)
        out.append(entry)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pmin", type=int, default=2)
    ap.add_argument("--pmax", type=int, required=True)
    ap.add_argument("--ells", default="2,3,5,7,11,13")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--charpoly-max-vertices", type=int, default=60,
                    help="store the exact charpoly factorisation only up to this many vertices")
    a = ap.parse_args()
    ells = [int(x) for x in a.ells.split(",")]
    ps = primes_in(a.pmin, a.pmax)
    idx = load_index()
    by_id = {e["id"]: e for e in idx["entries"]}
    t0 = time.time()
    with ProcessPoolExecutor(a.jobs) as ex:
        for entries in ex.map(work, [(p, ells, a.charpoly_max_vertices) for p in ps], chunksize=1):
            for e in entries:
                by_id[e["id"]] = e
    save_index(list(by_id.values()))
    print(f"{len(ps)} primes, {len(by_id)} index entries, {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()

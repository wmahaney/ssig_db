#!/usr/bin/env python3
"""Generate supersingular L-isogeny graphs and (re)build data/index.json.

Example (the shipped data set):
    python scripts/generate.py --pmax 2000 --ells 2,3,5,7,11,13 \
        --combos-from 2,3,5,7 --combos-pmax 1000 --jobs 4

--ells          single degrees: L = {ell} for each ell listed
--combos-from   additionally every subset L of these primes with |L| >= 2,
                for p <= --combos-pmax
--sets          extra explicit sets, e.g. "2,3;3,5;2,3,5"
"""
from __future__ import annotations

import argparse
import itertools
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
    p, sets, cp_max = args
    js = supersingular_js(p)
    cache: dict = {}
    out = []
    for L in sets:
        if p in L:
            continue
        G = build_graph(p, L, vertices=js, cache=cache)
        inv, extra = invariants(G, charpoly=True)
        entry, full = make_records(G, inv, extra, cp_max)
        write_graph(full)
        out.append(entry)
    return out


def parse_sets(s: str) -> list[tuple]:
    return [tuple(sorted({int(x) for x in part.split(",")})) for part in s.split(";") if part.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pmin", type=int, default=2)
    ap.add_argument("--pmax", type=int, required=True)
    ap.add_argument("--ells", default="2,3,5,7,11,13")
    ap.add_argument("--combos-from", default="")
    ap.add_argument("--combos-pmax", type=int, default=1000)
    ap.add_argument("--sets", default="")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--charpoly-max-vertices", type=int, default=60,
                    help="store the exact charpoly factorisation only up to this many vertices")
    a = ap.parse_args()
    singles = [(int(x),) for x in a.ells.split(",") if x]
    combos = []
    if a.combos_from:
        base = sorted({int(x) for x in a.combos_from.split(",")})
        combos = [c for k in range(2, len(base) + 1) for c in itertools.combinations(base, k)]
    explicit = parse_sets(a.sets)
    tasks = []
    for p in primes_in(a.pmin, a.pmax):
        sets = singles + explicit + (combos if p <= a.combos_pmax else [])
        tasks.append((p, list(dict.fromkeys(sets)), a.charpoly_max_vertices))
    idx = load_index()
    by_id = {e["id"]: e for e in idx["entries"] if "L_label" in e}  # drop schema-1 entries
    t0 = time.time()
    with ProcessPoolExecutor(a.jobs) as ex:
        for entries in ex.map(work, tasks, chunksize=1):
            for e in entries:
                by_id[e["id"]] = e
    save_index(list(by_id.values()))
    print(f"{len(tasks)} primes, {len(by_id)} index entries, {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()

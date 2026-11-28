# ssig_db

A database of supersingular isogeny graphs, with per-graph metadata, built to be
browsed and filtered by

* the characteristic **p**,
* the set **L** of isogeny degrees (L = {2}, {2,3}, {3,5}, ...),
* the level-structure modulus **N** and the subgroup of GL₂(Z/NZ) (none, Γ₀(N), Γ₁(N), full),
* the **dimension** g (1 = elliptic curves; surfaces, threefolds, ... planned), with the
  polarization type and the choice of μ for μ-isogeny graphs,

and by invariants such as the spectral gap, the Ramanujan property, diameter,
girth, loops and multi-edges, F_p-vertices, and the factorisation of the
characteristic polynomial (Hecke data).

## Current contents

Supersingular L-isogeny graphs G(p, L) of elliptic curves over F_{p²}, 3632 graphs:

* L = {ℓ} for ℓ ∈ {2, 3, 5, 7, 11, 13} and every prime p < 2000;
* every L ⊆ {2, 3, 5, 7} with |L| ≥ 2 and every prime p < 1000.

* `data/index.json`: one metadata record per graph.
* `data/graphs/d{g}/N{N}/p{p}/L{ℓ1-ℓ2-…}.json`: vertices (j-invariants), adjacency with
  multiplicities, spectrum, exact characteristic polynomial factorisation.
* [`docs/SCHEMA.md`](docs/SCHEMA.md): every field, precisely defined.
  JSON Schema: [`schema/entry.schema.json`](schema/entry.schema.json).
* [`docs/MATH.md`](docs/MATH.md): the mathematics, algorithms, and the checks
  against published results, with references.

## Generating data

```
pip install -r requirements.txt
python scripts/generate.py --pmax 2000 --ells 2,3,5,7,11,13 \
    --combos-from 2,3,5,7 --combos-pmax 1000 --jobs 4
python -m pytest tests
```

Modular polynomials Φ_ℓ are computed from scratch from q-expansions (no
external tables); finite-field arithmetic uses FLINT via `python-flint`.
Generation is incremental: re-running merges new graphs into `data/index.json`.

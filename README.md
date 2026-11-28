# ssig_db

A database of supersingular isogeny graphs, with per-graph metadata, built to be
browsed and filtered by

* the characteristic **p**,
* the isogeny degree **ℓ**,
* the level **L** and level structure (none, Γ₀(N), Γ₁(N), full),
* the **dimension** g (1 = elliptic curves; surfaces, threefolds, ... planned),

and by invariants such as the spectral gap, the Ramanujan property, diameter,
girth, loops and multi-edges, F_p-vertices, and the factorisation of the
characteristic polynomial (Hecke data).

## Current contents

All supersingular ℓ-isogeny graphs G(p, ℓ) of elliptic curves over F_{p²} for
every prime p < 2000 and ℓ ∈ {2, 3, 5, 7, 11, 13}, ℓ ≠ p: 1812 graphs.

* `data/index.json`: one metadata record per graph.
* `data/graphs/d{g}/N{L}/p{p}/l{ℓ}.json`: vertices (j-invariants), adjacency with
  multiplicities, spectrum, exact characteristic polynomial factorisation.
* [`docs/SCHEMA.md`](docs/SCHEMA.md): every field, precisely defined.
  JSON Schema: [`schema/entry.schema.json`](schema/entry.schema.json).
* [`docs/MATH.md`](docs/MATH.md): the mathematics, algorithms, and the checks
  against published results, with references.

## Generating data

```
pip install -r requirements.txt
python scripts/generate.py --pmax 2000 --ells 2,3,5,7,11,13 --jobs 4
python -m pytest tests
```

Modular polynomials Φ_ℓ are computed from scratch from q-expansions (no
external tables); finite-field arithmetic uses FLINT via `python-flint`.
Generation is incremental: re-running merges new graphs into `data/index.json`.

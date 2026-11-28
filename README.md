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

## Browsing the database

`web/` is a static page for browsing and filtering the graphs by dimension, p, the set L of isogeny
degrees, level N, level structure, polarization and μ, and by any stored invariant (spectral gap, λ₂, diameter, ...). Click a row to see
the graph, its spectrum against the Ramanujan bound, and download the full graph.

**Random graph** opens a uniformly random graph among those matching the current filters. Its
**Local expansion** panel animates, from a chosen start vertex, either the random walk's
distribution (with total-variation distance to stationarity against the spectral bound
$\tfrac12\sqrt{(1-\pi(x))/\pi(x)}\,(\lambda_2/d)^t$) or growing BFS balls (with $|B_r|$ against the
$d$-regular tree and edge expansion against the Cheeger bound $(d-\lambda_2)/2$).

Run it locally from the repository root:

```sh
python3 -m http.server 8000
# open http://localhost:8000/web/
```

It reads `data/index.json` if present, otherwise the bundled sample in `web/sample/`
(regenerate with `python3 scripts/make_sample_data.py`). Filter state is kept in the URL, so a
filtered view can be shared as a link. The page needs no build step and can be hosted as-is on
GitHub Pages or any static host. Data format: [docs/DATA_FORMAT.md](docs/DATA_FORMAT.md).

Web tests: `node --test web/tests/*.test.mjs`.

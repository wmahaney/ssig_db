# What the web frontend reads

The browser page in `web/` is static: it fetches JSON files and does all filtering client-side.
The canonical schema for generated data is owned by the generation pipeline
(see `docs/SCHEMA.md` and `schema/entry.schema.json` once they land); this page documents only the
contract the frontend relies on. If the on-disk format changes, adapt `web/js/data.js`
(`normalizeEntry`, `loadIndex`, `graphUrl`) and the rest of the UI keeps working.

## Index: `data/index.json`

```json
{
  "schema_version": 1,
  "generated": "2026-11-28",
  "description": "optional text shown in the page header",
  "entries": [ { ...one flat record per graph... } ]
}
```

A bare array of entries is also accepted. For a large database the index may instead list shards,
`"shards": ["index-g1.json", "index-g2.json"]`, each a file of the same shape, resolved relative to the index.

The page tries `data/index.json` first and falls back to the bundled sample `web/sample/index.json`.
`web/?index=<url>` loads any other index.

## Entry fields (schema_version 2)

| field | type | meaning |
|---|---|---|
| `id` | string | unique id, e.g. `d1.N1.p103.L2-3` |
| `dimension` | int | g: 1 elliptic curves, 2 abelian surfaces, 3 threefolds, 4 fourfolds (default 1) |
| `p` | int | characteristic |
| `L` | list of int | **set** of isogeny degrees used for edges, sorted, e.g. `[2]`, `[2, 3]` |
| `N` | int | level-structure modulus (structure for a subgroup of GL₂(ℤ/Nℤ)); 1 = none |
| `level_structure` | string | `"none"`, `"Gamma0"`, `"Gamma1"`, `"full"` |
| `polarization` | string | e.g. `"principal"` (all g = 1 entries), later `"(1,2)"` |
| `mu` | string or null | μ for μ-isogeny graphs (e.g. `"2+sqrt5"`), with `rm_disc`, `mu_norm` |
| `num_vertices`, `num_directed_edges`, `degree` | int | sizes; `degree` = Σ_{ℓ∈L} (ℓ+1) |
| `lambda2` | float | largest non-trivial \|eigenvalue\| |
| `spectral_gap` | float | `degree − lambda2` (computed if absent) |
| `hecke_bound` | float | Σ_{ℓ∈L} 2√ℓ, shaded in the spectrum plot |
| `ramanujan_bound`, `is_ramanujan` | float, bool | graph-theoretic 2√(degree − 1); for \|L\| > 1 this is smaller than `hecke_bound`, so such graphs can fail it |
| `diameter`, `girth`, `num_loops`, `num_multi_edges` | int | structure |
| `graph_file` | string | path to the full graph, **relative to the repository root** (the parent of the index's directory) |

The filter page has a set filter for `L` with four modes: *exactly* (L = S), *contains* (L ⊇ S),
*within* (L ⊆ S) and *any of* (L ∩ S ≠ ∅). `N` takes numeric ranges; `polarization` and `mu` are
chip filters, so switching polarization or μ is one click.

Schema-1 entries (single `ell` plus numeric `L` meaning the level) are converted on load:
`L ← [ell]`, `N ← L`.

Any other numeric, boolean, short-categorical or list-of-numbers field is picked up automatically:
it appears as a column and as a filter under "More filters". Nested objects are kept in the record
but not shown as columns.

## Graph file

```json
{
  "vertices": [[17, 0], [24, 15], ...],
  "adjacency": [[1, 2, 7, 8], [0, 2, 4, 5], ...],
  "eigenvalues": [4.0, 2.8486, ...],
  "field": { "p": 109, "modulus_str": "t^2 - 2" }
}
```

- `vertices[i] = [a, b]` means $j = a + b t$ in $\mathbb{F}_p[t]/(\text{modulus})$.
- `adjacency[i]` is the list of out-neighbours of vertex i with repetition, so the adjacency
  matrix is $A_{ik} = $ number of times k occurs in `adjacency[i]`. It is not symmetric at
  $j = 0, 1728$.
- `adjacency_by_ell` (optional): `{"2": lists, "3": lists}`, the same per degree in L; the drawing
  colours edges by degree when it is present.
- `eigenvalues` is real (the Brandt matrix is self-adjoint for the inner product weighted by
  $1/|\mathrm{Aut}(E)|$), listed in descending order.

All keys are optional; the detail panel shows whatever is present. `normalizeGraph` in
`web/js/data.js` converts this into what the drawing code uses.

## Higher dimension: (A, λ) vertices

For g ≥ 2 each entry of `vertices` is an object describing the pair (A, λ), following
`docs/SCHEMA.md` item 2a: `A`, `kind` (`"jacobian"` or `"product"`), `hermitian` (g×g strings),
`type` (polarization type), `invariants.igusa_clebsch`, `factors` (two j-invariants for
products), `aut_order`, `polarization_class`. Optional `adjacency_by_kind.swap` holds
polarization-swap edges in the same out-neighbour format.

How the page shows them:

| visual | meaning | when |
|---|---|---|
| shape: circle / square | Jacobian / product E₁ × E₂ | any product vertex present |
| colour | polarization type, e.g. (1,1) vs (1,2) | more than one type in the graph |
| shaded halo | vertices on the same A | more than one A, and not all on one A |
| dashed red edge (toggle) | polarization swap | `adjacency_by_kind.swap` present |

Clicking a vertex opens an inspector with A, kind, type, λ class, the Hermitian form H as a
matrix, the invariants, #Aut, the out-neighbours by degree, and the other polarizations on the same
A, each clickable. For principal polarizations every vertex has A = E^g, so no halo is drawn.

`web/tests/fixtures/synthetic-g2/` is a **synthetic** graph (random structure, not real data)
used only to exercise this view: open `web/?index=tests/fixtures/synthetic-g2/index.json`.

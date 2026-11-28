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

## Entry fields

| field | type | meaning |
|---|---|---|
| `id` | string | unique id (generated from the fields below if absent) |
| `dimension` | int | g: 1 elliptic curves, 2 abelian surfaces, 3 threefolds, 4 fourfolds (default 1) |
| `p` | int | characteristic |
| `ell` | int | isogeny degree ℓ (aliases `l`, `ℓ`) |
| `L` | int | level N; 1 when `level_structure` is `"none"` |
| `level_structure` | string | `"none"`, `"Gamma0"`, `"Gamma1"`, `"full"`, ... (default `"none"`) |
| `num_vertices`, `num_arcs`, `num_edges`, `degree` | int | sizes |
| `lambda2` | float | largest non-trivial \|eigenvalue\| |
| `spectral_gap` | float | `degree − lambda2` (computed if absent) |
| `ramanujan_bound`, `is_ramanujan` | float, bool | 2√ℓ for g = 1, and whether `lambda2` ≤ it |
| `diameter`, `girth`, `num_loops`, `num_multi_edges` | int | structure |
| `graph_file` | string | path to the full graph, **relative to the repository root** (the parent of the index's directory) |

Any other numeric, boolean or short-categorical field is picked up automatically: it appears as a
column and as a filter under "More filters". Lists and objects are kept in the record but not shown
as columns.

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
- `eigenvalues` is real (the Brandt matrix is self-adjoint for the inner product weighted by
  $1/|\mathrm{Aut}(E)|$), listed in descending order.

All keys are optional; the detail panel shows whatever is present. `normalizeGraph` in
`web/js/data.js` converts this into what the drawing code uses.

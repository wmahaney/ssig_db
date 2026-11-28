# The harvest store

The *store* is the long-term, growing copy of the database. It lives outside
the git repository (default `~/ssig_store`, or `$SSIG_STORE`), is written by the
harvester, and can be exported to the website format (`data/`) at any time.

Design goals: every graph is kept as a **sparse matrix**, so any invariant can be
computed later; metadata is kept **separately** from matrices and is versioned;
the harvester can be **killed at any moment** and restarted without losing or
corrupting anything; adding a new kind of graph or invariant is **one module**.

## Layout

```
<store>/
  STORE.json                     store format version
  catalog.sqlite                 the catalog (graphs, metadata, tasks)
  graphs/d1/N1/000/p1009/d1.N1.p1009.L2.npz   one sparse matrix per base graph
  logs/harvest.log               rotating log (20 MB x 5)
  harvest.lock                   present while a harvester runs
```

Matrix files are bucketed by `p // 10000` so no directory gets huge.

## Base and composite graphs

* A **base graph** owns a matrix file: for elliptic curves, the ℓ-isogeny graph
  G(p, {ℓ}) for one prime ℓ.
* A **composite graph** is a sum of base graphs on the same vertex set, e.g.
  A_{2,3} = A_2 + A_3. It is a catalog row listing its `components`; its matrix
  is built on demand (`Store.load_graph`). This keeps the store small while every
  L-set is still a first-class, filterable graph with its own metadata.

## Matrix files (`.npz`)

See `ssig/sparse.py`. CSR arrays `indptr` (int64), `indices` (int32), `data`
(int32 multiplicities), vertex `labels` (int64, shape n × k; for g = 1 the pair
(a, b) with j = a + b t, field model in `docs/SCHEMA.md`), vertex `weights`
(#Aut/2) and a JSON `meta` string. Load with `SparseGraph.load(path)` or directly:

```python
import numpy as np, scipy.sparse as sp
z = np.load(path)
A = sp.csr_matrix((z["data"], z["indices"], z["indptr"]))
```

## Catalog (`catalog.sqlite`)

| table | one row per | columns |
|---|---|---|
| `graphs` | graph | id, family, kind (`base`/`composite`), dimension, p, L (JSON), N, level_structure, polarization, mu, params (JSON), n_vertices, nnz, path, sha256, components (JSON), created |
| `metadata` | (graph, extractor) | graph_id, extractor, version, data (JSON), seconds, computed |
| `tasks` | task (one p of one family) | key, status (`done`/`failed`), detail (traceback), updated |

Example query:

```sql
SELECT g.id, json_extract(m.data, '$.spectral_gap')
FROM graphs g JOIN metadata m ON m.graph_id = g.id AND m.extractor = 'spectral'
WHERE g.p > 10000 AND g.L = '[2]' ORDER BY 2 LIMIT 10;
```

## Extractors (metadata)

`ssig/extractors/`: each is a function `SparseGraph -> dict` with a name, a
version and a size limit `max_vertices` (beyond it the row says `skipped`).

| name | output | default limit |
|---|---|---|
| `basic` | counts, loops, multi-edges, F_p-vertices, j = 0 / 1728, mass | none |
| `spectral` | λ₂, gaps, Ramanujan / Hecke bounds; full spectrum if n ≤ 3000 (dense), else extreme eigenvalues by ARPACK | 200000 |
| `distance` | connectivity, diameter | 6000 |
| `girth` | girth of the underlying simple graph (pruned BFS) | 20000 |
| `hecke` | factor degrees of det(x − A) over Z; factors if n ≤ 60 | 400 |

`python -m ssig.harvest extract` computes every missing, outdated (lower
version) or skipped row, e.g. after raising a limit (`--limit hecke=1000`) or
adding a new extractor.

## Families

`ssig/families/`: a family enumerates tasks in a fixed order (`tasks()`) and
builds the graphs of one task (`run()`); see `ssig/families/base.py`.
Currently: `elliptic` (g = 1, N = 1). Planned: `elliptic_gamma0` (level Γ₀(N)),
`superspecial_g2` ((ℓ,ℓ)-isogenies of principally polarized surfaces). Each is
one new module registering itself with `@register`; the harvester, catalog,
extractors and export need no change.

## Crash safety

* Matrix files: written to a temp file in the same directory, `fsync`ed, then
  `os.replace`d (atomic on Linux, macOS and Windows).
* Catalog: SQLite WAL; all rows of one task are inserted in one transaction.
  A matrix file whose task did not commit is simply rewritten on restart.
* Ctrl-C (or SIGTERM) once: stop submitting, finish in-flight tasks, exit.
  Twice: abort immediately; in-flight tasks are redone next time.

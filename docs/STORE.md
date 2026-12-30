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
  packs/d1/N1/000/p1009.ssgpack  all base matrices of one task (one prime p)
  logs/harvest.log               rotating log (20 MB x 5)
  harvest.lock                   present while a harvester runs
```

Packs are bucketed by `p // 10000` so no directory gets huge. Stores written by
the first harvester (format 1: one `graphs/.../*.npz` per graph) are still
readable; `python -m ssig.harvest compact` converts them.

## Base and composite graphs

* A **base graph** owns a matrix file: for elliptic curves, the ℓ-isogeny graph
  G(p, {ℓ}) for one prime ℓ.
* A **composite graph** is a sum of base graphs on the same vertex set, e.g.
  A_{2,3} = A_2 + A_3. It is a catalog row listing its `components`; its matrix
  is built on demand (`Store.load_graph`). This keeps the store small while every
  L-set is still a first-class, filterable graph with its own metadata.

## Matrix packs (`.ssgpack`)

See `ssig/pack.py`. One pack holds every base matrix of one task, the vertex
labels (for g = 1 the pairs (a, b) with j = a + b t, field model in
`docs/SCHEMA.md`) and the vertex weights w = #Aut/2, each stored once.

Each matrix is stored as its **upper triangle** (with multiplicities), LZMA
compressed. The lower triangle is recovered exactly from the Brandt relation
w_{j'} A_{jj'} = w_j A_{j'j}; the writer checks this and falls back to storing
the full matrix when it fails, so other families are safe. Size is about
1.15 · (n d / 2) · log₂ n / 8 bytes per matrix, i.e. close to the
information-theoretic minimum, and 3–5× smaller than the format-1 `.npz` files.

```python
from ssig.pack import read_pack
graphs = read_pack(path)            # {id: SparseGraph}; .A is a scipy CSR matrix
```

Catalog rows point into packs as `packs/.../p1009.ssgpack#d1.N1.p1009.L2`.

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
| `spectral` | λ₂, gaps, Ramanujan / Hecke bounds (dense if n ≤ 3000, else ARPACK). The full spectrum is stored only if n ≤ `--keep-spectra` (default 200): it is recomputable from the matrix and was 60% of the first store. | 200000 |
| `distance` | connectivity, diameter | 6000 |
| `girth` | girth of the underlying simple graph (pruned BFS) | 20000 |
| `hecke` | factor degrees of det(x − A) over Z; factors if n ≤ 60 | 400 |

`python -m ssig.harvest extract` computes every missing, outdated (lower
version) or skipped row, e.g. after raising a limit (`--limit hecke=1000`) or
adding a new extractor.

## Families

`ssig/families/`: a family enumerates tasks in a fixed order (`tasks()`) and
builds the graphs of one task (`run()`); see `ssig/families/base.py`.
Currently: `elliptic` (g = 1, N = 1) and `elliptic_gamma0` (g = 1, level Γ₀(N);
below). Planned: `superspecial_g2` ((ℓ,ℓ)-isogenies of principally polarized surfaces). Each is
one new module registering itself with `@register`; the harvester, catalog,
extractors and export need no change.

### `elliptic_gamma0`

```
python -m ssig.harvest run --family elliptic_gamma0 --levels 2-12 --pmax 2000
```

One task is one pair (p, N), p ≥ 5, gcd(N, p) = 1; tasks run in increasing p,
then N. Degrees ℓ dividing N (and sets containing one) are skipped for that N.
Packs are `packs/d1/N{N}/…/p{p}.ssgpack`; labels are described in
`docs/SCHEMA.md` ("Level structure Γ₀(N)"), and each graph's `extra` records the
layout. A level-N graph has about ψ(N)·p/12 vertices (ψ(12) = 24), so a pack is
about ψ(N) times the N = 1 pack of the same p and `estimate` (fitted to N = 1)
does not apply. `--ells`, `--sets`, `--sets-pmax`, `--ell-pmax` work as for
`elliptic`. The same store holds both families.

## Crash safety

* Matrix files: written to a temp file in the same directory, `fsync`ed, then
  `os.replace`d (atomic on Linux, macOS and Windows).
* Catalog: SQLite WAL; all rows of one task are inserted in one transaction.
  A matrix file whose task did not commit is simply rewritten on restart.
* Ctrl-C (or SIGTERM) once: stop submitting, finish in-flight tasks, exit.
  Twice: abort immediately; in-flight tasks are redone next time.

## Disk budget

`run` takes two limits, checked before every task is started:

* `--max-store-gb G` (default 8): stop when the store would exceed G GB;
* `--min-free-gb F` (default 5): stop when free space on the disk would drop below F GB.

The check adds a margin of twice the largest recent task per task in flight, so
the limits are not overshot. Reaching a limit is a clean stop, exactly like one
Ctrl-C: in-flight tasks finish and are recorded, and a later run with a higher
limit continues where it stopped. `0` disables a limit.

**Priority.** Tasks run in increasing p, and one task builds every requested
degree and set for its p, so the store always holds *complete* data for all
p up to some bound. To go further in p for small ℓ only, cap the large degrees:
`--ell-pmax "11:50000,13:50000"` (sets containing a capped ℓ stop there too),
and `--sets-pmax` caps the multi-degree sets.

**Projection.** `python -m ssig.harvest estimate` fits the size of packs and the
catalog, and the time per task, to what is already in the store and projects
total size and wall-clock hours for several bounds on p (with the same options
as `run`). The matrices grow like Σ_{p ≤ P} (p/12) log p ≈ P² / 24; the
catalog like the number of graphs.

**Reclaiming space.** `python -m ssig.harvest compact` moves format-1 `.npz`
matrices into packs, removes stored spectra of graphs above `--keep-spectra`
vertices, and VACUUMs the catalog (only if there is twice its size free). It
commits per pack and can be interrupted and re-run.

## Location (external drives)

The store directory is chosen by `--store`, else `$SSIG_STORE`, else the
default saved by `init` / `move` in `~/.config/ssig/config.json`
(`%APPDATA%\ssig\config.json` on Windows), else `~/ssig_store`.

* `init --store PATH` creates a store (the directory must be new or empty) and
  saves it as the default. `STORE.json` records a `store_id` and the mount point.
* Commands that write (`run`, `compact`, `extract`, `move`, `init`) print a
  warning and ask y/n when the store is on the system/home disk instead of a
  separate drive, when there is no store at the path yet (offering to create
  one), or when the path is now on a different filesystem than the one recorded
  (typically an unmounted drive). `--yes` answers yes; with no terminal and no
  `--yes` the answer is no, so a cron/nohup job never silently fills the
  internal disk. Read-only commands (`status`, `estimate`, `export`, `where`)
  do not ask but still require an existing store.
* `move --to PATH` checkpoints the catalog, copies the store to `PATH.partial`,
  verifies file count, total size and SQLite integrity, renames it to `PATH` and
  makes it the default. The source is kept unless `--delete-source` is given.
* Logs (`<store>/logs`) live on the store's own disk. Temporary files (SQLite
  VACUUM, Python temp files, shards being merged) go to `<store>/tmp`, or to the
  work directory set with `workdir PATH` / `--work-dir` / `$SSIG_WORK`, e.g. a
  flash drive; see [`../harvest/README.md`](../harvest/README.md).

## Shards

`plan`, `snapshot` and `merge` split a harvest over several machines and put
the pieces back together; see [`../harvest/arc/README.md`](../harvest/arc/README.md)
and `ssig/shards.py`.

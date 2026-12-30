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

## Running the harvester overnight

The harvester keeps a growing store of sparse matrices plus metadata on your
machine, saves its progress after every prime, and can be stopped (Ctrl-C) and
restarted at any time. Create the store once, then run:

```sh
pip install -r requirements.txt
python -m ssig.harvest init --store /path/to/ssig_store   # e.g. on an external drive
python -m ssig.harvest run                                # uses that store from now on
```

`init` remembers the location (in `~/.config/ssig/config.json`), so later
commands need no `--store`; `python -m ssig.harvest where` shows which store is
in use. Before writing, the harvester prints a warning and asks **y/n** if the
store is on the system disk rather than a separate drive, if there is no store
at the path yet, or if the path is no longer on the drive the store was created
on (e.g. the drive is unmounted). Add `--yes` to answer yes automatically for
unattended runs; without a terminal and without `--yes` it answers no.

With no `--pmax` it runs through p = 2, 3, 5, … until stopped, building
L = {2}, {3}, {5}, {7}, {11}, {13} for every p and all multi-degree sets
L ⊆ {2, 3, 5, 7} for p ≤ 20000, using all but one CPU core.

**Disk budget.** By default it stops cleanly before the store passes 8 GB or the
disk's free space drops below 5 GB (`--max-store-gb`, `--min-free-gb`; 0 turns a
limit off). Matrices are stored compactly (upper triangle, LZMA), and full spectra
only for graphs with at most 200 vertices (`--keep-spectra`). Projected size:

| p ≤ | default | with `--ell-pmax "11:100000,13:100000"` |
|---|---|---|
| 50 000 | 0.5 GB | 0.5 GB |
| 100 000 | 1.8 GB | 1.8 GB |
| 200 000 | 6.8 GB | 4.6 GB |
| 300 000 | 15 GB | 9 GB |
| 500 000 | 41 GB | 23 GB |

`python -m ssig.harvest estimate` recomputes this table from your own store.

Other commands:

```sh
python -m ssig.harvest status                 # counts, largest p
python -m ssig.harvest compact                # shrink a store made by the first harvester
python -m ssig.harvest move --to /media/drive/ssig_store   # copy, verify, switch default
python -m ssig.harvest extract                # fill in new/skipped invariants
python -m ssig.harvest export --out data --pmax 5000       # for the website
```

**Scripts.** `scripts/local/harvest.sh start|stop|status|log` runs the harvester in the
background at low priority, and `scripts/arc/` splits a range of p over a Slurm job array on
Virginia Tech ARC; `scripts/local/pull_arc.sh` downloads the results and merges them into your
store. Intermediate files can be sent to a flash drive or another mount with
`python -m ssig.harvest workdir PATH`. See [docs/HARVESTING.md](docs/HARVESTING.md).

Stop with Ctrl-C, not Ctrl-Z: Ctrl-Z only suspends the process (it keeps its
lock and memory); if that happened, type `fg` and then Ctrl-C. To keep it running
after closing the terminal: `nohup python -m ssig.harvest run --yes &`. Progress is
logged to `<store>/logs/harvest.log`. Layout and guarantees: [docs/STORE.md](docs/STORE.md).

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

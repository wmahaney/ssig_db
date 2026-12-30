# Harvesting: filling the store, on your own machine and on ARC

The database is built by the harvester, `python -m ssig.harvest` ([`../docs/STORE.md`](../docs/STORE.md)): for
every prime `p` it builds the supersingular `l`-isogeny graphs, stores each as a sparse matrix, and records
the invariants in a catalog. This folder holds the scripts that drive it:

- `harvest_local.py`: an overnight run on your own machine, with a time budget and low priority;
- [`arc/`](arc/README.md): the same harvest split over many jobs on Virginia Tech's ARC clusters, and
  `arc/merge.py` to bring the results into your store.

**What has and has not been run.** Nothing in this folder has been run: not on your machine, not on ARC, and
not in the sandbox where it was written. The scripts were only checked for syntax. The harvester commands they
call (`run`, `snapshot`, `merge`, `workdir`) do have tests in `tests/`, which passed in that sandbox before
this folder took its present form. Treat the first use of each script as its test, starting with `--dry-run`.

## Run

```
pip install -r requirements.txt
python -m ssig.harvest init --store /path/to/ssig_store      # once; e.g. on an external drive
python3 harvest/harvest_local.py --dry-run                   # where it would start, and the time estimate
python3 harvest/harvest_local.py --hours 9
```

It continues from the largest `p` in the store. Ctrl-C once lets the primes in progress finish and then stops;
the same command starts it again. `harvest_local.py` documents its options and the time model.

## Level structure Γ₀(N)

Both scripts pass extra options to `python -m ssig.harvest run`, so the level graphs (family
`elliptic_gamma0`, see [`../docs/STORE.md`](../docs/STORE.md)) need no script of their own:

```
python3 harvest/harvest_local.py --hours 9 --pmax 2000 --family elliptic_gamma0 --levels 2-12
```

and on ARC `export ARC_RUN_ARGS="--family elliptic_gamma0 --levels 2-12"` before submitting. The harvester
skips graphs already in the store, so this can share a store with the N = 1 harvest. The "largest p so far"
line and the time estimates of `--dry-run` are for N = 1; a level-N task costs roughly ψ(N) times more
(ψ(12) = 24). This too has not been run outside the tests.

## Intermediate files on a flash drive

```
python3 harvest/harvest_local.py --hours 9 --work /run/media/wem/WEM_FLASH
```

or save it once with `python -m ssig.harvest workdir /run/media/wem/WEM_FLASH` (`workdir --clear` undoes it,
`python -m ssig.harvest where` shows what is in use). The files go to `<work>/ssig_work/`:

- SQLite temporary files (`compact` needs up to the size of the catalog);
- Python temporary files;
- ARC shards while `arc/merge.py` unpacks them (about the size of the shard).

If the path is on the system disk, which is what an unplugged drive looks like, the harvester prints a warning
with the free space and asks y/n before it writes there; `--yes` answers yes, and without a terminal the
answer is no. One kind of intermediate file cannot move: each pack is written to a temporary file next to
itself and then renamed, and a rename is atomic only inside one filesystem. Those files are at most one pack
in size. Everything in `ssig_work/` can be deleted when no harvester or merge is running.

## What ARC adds

The cost of one prime is about `3.5e-4 * p` core-seconds (see `harvest_local.py`), so reaching `P` costs about
`1.75e-4 * P^2 / ln P` core-seconds and about `1.67e-10 * P^2` GB:

| `p <=` | core-hours | store |
|---|---|---|
| 200 000 | about 160 | 7 GB |
| 300 000 | about 350 | 15 GB |
| 500 000 | about 930 | 41 GB |
| 1 000 000 | about 3500 | about 170 GB (extrapolated) |

On seven workers the second row is about three days; on ARC it is eight 16-core jobs of a few hours each. To
keep the two from computing the same primes, give them different ranges: `--pmax 100000` here and
`submit_harvest.sh 100001 300000` there. An overlap is harmless (duplicates are skipped when merging) but
wasted time.

## Files

| File | Purpose |
|---|---|
| `harvest_local.py` | overnight run on your own machine |
| `arc/` | job scripts and step-by-step instructions for ARC |
| `../ssig/shards.py` | `snapshot` and `merge`, the two operations that make shards possible |
| `../ssig/location.py` | where the store and the work directory are, and the y/n safety questions |

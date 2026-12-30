# Harvesting: on your own machine and on Virginia Tech ARC

Two sets of scripts drive the harvester (`python -m ssig.harvest`, see
[STORE.md](STORE.md)):

| where | scripts | what they do |
|---|---|---|
| your PC | `scripts/local/harvest.sh` | run the harvester in the background at low priority; stop, status, log |
| your PC | `scripts/local/pull_arc.sh` | download finished shards from ARC and merge them into your store |
| ARC | `scripts/arc/setup.sh`, `submit.sh`, `status.sh`, `harvest.sbatch` | split a range of p over a Slurm job array and harvest it |

## Why shards

The catalog is a single SQLite file with exactly one writer, so two harvesters
must never share a store. Parallel jobs therefore each get their own store, a
**shard**, covering a disjoint range of primes p. This is safe because of how
the data is laid out:

1. one task is one prime p;
2. the pack file `packs/.../p<p>.ssgpack` and every catalog row of that task
   (graphs, metadata, task record) belong to that p alone;
3. so stores with disjoint ranges of p have no file and no row in common, and
   their union is exactly what one harvester would have produced.

`tests/test_shards.py::test_shards_merge_equals_single_run` checks point 3
literally: two shards merged give the same graphs, matrices, metadata versions
and task records as one run over the whole range.

Three harvester commands implement this (`ssig/shards.py`):

```sh
python -m ssig.harvest plan --pmin 24000 --pmax 200000 --shards 8   # ranges of about equal work
python -m ssig.harvest snapshot --store SHARD --to shard.tar        # consistent copy, safe while running
python -m ssig.harvest merge shard000.tar shard001.tar              # into your default store
python -m ssig.harvest status --coverage                            # which ranges of p are present
```

* `plan` balances CPU time, not the number of primes. The time for one prime
  grows like n^α with n ≈ p/12 vertices; α ≈ 1.1 was measured on single tasks
  (27.7 s at p = 80021, 56.6 s at p = 160001, one core, all six degrees). If
  the store you run `plan` against has timings, the fitted model of `estimate`
  is used instead. Balance only affects when shards finish, never correctness.
* `snapshot` copies the catalog with SQLite's backup API first and the pack
  files second. A pack is only ever replaced atomically by a superset of
  itself, so every pack that a copied catalog row points to is in the tar.
  Packs of primes still in progress may be in the tar without catalog rows;
  `merge` ignores them.
* `merge` skips graphs that the destination already has, takes metadata when
  the destination lacks it or has an older extractor version, and never turns a
  `done` task into `failed`. It commits one prime at a time (pack first, then
  rows), so it can be interrupted and re-run. If the destination already has
  *some* degrees for a prime (say only ℓ = 2), the missing ones are added to
  that prime's pack.

## On your own machine

```sh
pip install -r requirements.txt
python -m ssig.harvest init --store /media/$USER/DRIVE/ssig_store     # once; or keep ~/ssig_store
mkdir -p ~/.config/ssig && cp scripts/local/harvest.env.example ~/.config/ssig/harvest.env

scripts/local/harvest.sh start       # background, nice 15 + idle I/O priority
scripts/local/harvest.sh status      # running?  counts, largest p, last run
scripts/local/harvest.sh log         # follow the log
scripts/local/harvest.sh stop        # finish the primes in progress, then exit
scripts/local/harvest.sh night 8     # start now, stop submitting new primes after 8 hours
scripts/local/harvest.sh fg          # run in this terminal instead
```

`start` asks the storage questions (store on the system disk, drive not
mounted, no store yet) in your terminal *before* it goes to the background,
because a background process cannot ask. Settings such as the number of
workers, the bound on p and the disk budget live in
`~/.config/ssig/harvest.env`; anything after the command name is passed to
`python -m ssig.harvest run`.

### Intermediate files on a flash drive or another mount

By default intermediate files go to `<store>/tmp`. To put them elsewhere:

```sh
python -m ssig.harvest workdir /media/$USER/FLASH    # saved in ~/.config/ssig/config.json
python -m ssig.harvest workdir --clear               # back to <store>/tmp
python -m ssig.harvest where                         # shows the store and the work directory
```

or per run with `--work-dir PATH`, or `SSIG_WORK=PATH`, or `WORK_DIR=PATH` in
`harvest.env`. Files are written to `PATH/ssig_work/`. What goes there:

* SQLite temporary files (`compact`'s VACUUM needs up to the catalog's size);
* Python temporary files;
* shard snapshots while `merge` unpacks them (the size of the shard);
* downloaded shard tars (`pull_arc.sh`, in `PATH/ssig_work/incoming/`).

If `PATH` turns out to be on the system disk, which is what happens when the
flash drive is not plugged in and the mount point is an empty directory, the
harvester prints a warning with the free space and asks **y/n** before writing
there. `--yes` answers yes; with no terminal and no `--yes` the answer is no.

One kind of intermediate file cannot move: each pack is written to a temporary
file *next to itself* and then renamed, and a rename is only atomic within one
filesystem. These files are at most the size of one pack and exist for
milliseconds. Everything in `ssig_work/` may be deleted whenever no harvester
or merge is running.

## On Virginia Tech ARC

Facts below are from ARC's documentation as read on 2026-12-30; check
<https://www.docs.arc.vt.edu> if something does not match.

| | TinkerCliffs | Owl |
|---|---|---|
| general CPU partition | `normal_q` | `normal_q` |
| typical node | 128 cores, 256 GB, 480 GB local SSD | 96 cores, 768 GB, 2.9 TB local NVMe |
| base QoS time limit | 7 days | 7 days |
| short QoS | 1 day, higher priority, billed ×2 | same |

Sources: [TinkerCliffs](https://www.docs.arc.vt.edu/resources/compute/00tinkercliffs.html),
[Owl](https://www.docs.arc.vt.edu/resources/compute/01owl.html),
[storage](https://www.docs.arc.vt.edu/resources/storage.html),
[Slurm options](https://www.docs.arc.vt.edu/usage/job_scheduling/02_slurm_options.html),
[pip and venv](https://www.docs.arc.vt.edu/usage/virtual_environments/virtual_env_pip.html),
[data transfer](https://www.docs.arc.vt.edu/usage/data_transfer.html).

Storage, and how the scripts use it:

* `$HOME`: 640 GB, kept while your account is active. Shard snapshots go to
  `$HOME/ssig_out` by default (`SSIG_OUT`); `/projects/<group>` also works.
* `/scratch`: files are deleted automatically 90 days after they were written,
  and ARC asks for fewer than 10,000 files there. Not used.
* `$TMPDIR`: the node's local disk, erased when the job ends. Each shard's
  live store is here, because SQLite and one small file per prime are slow and
  unsafe on a network filesystem. The shared filesystem only ever sees **one
  tar per shard**.

### Once

```sh
ssh <pid>@owl1.arc.vt.edu             # or a TinkerCliffs login node; VT network or VPN
git clone https://github.com/wmahaney/ssig_db && cd ssig_db
mkdir -p ~/.config/ssig && cp scripts/arc/arc.env.example ~/.config/ssig/arc.env
nano ~/.config/ssig/arc.env           # SSIG_ACCOUNT, SSIG_PMIN, SSIG_PMAX, SSIG_SHARDS
scripts/arc/setup.sh                  # creates the Python environment, runs one test prime
```

`SSIG_ACCOUNT` is the only setting without a default. It is the Slurm account
(allocation) name shown in ColdFront or by the `quota` command, not your PID.
ARC asks that the environment be created on a login node of the cluster that
will run the jobs, with the same Python module loaded in the job; `setup.sh`
and `harvest.sbatch` both load `SSIG_PYTHON_MODULE`.

### Each campaign

```sh
scripts/arc/submit.sh --dry-run       # shows the plan and the sbatch command
scripts/arc/submit.sh                 # submits one array task per unfinished shard
scripts/arc/status.sh                 # queue + per-shard progress
```

Each array task (`scripts/arc/harvest.sbatch`):

1. reads its range of p from `$SSIG_OUT/plan.tsv`;
2. unpacks `$SSIG_OUT/shardNNN.tar` into `$TMPDIR` if it exists (resume);
3. runs the harvester there with one worker per core;
4. writes a snapshot to `$SSIG_OUT/shardNNN.tar` every `SSIG_SNAPSHOT_MIN`
   minutes (atomically: the previous snapshot stays until the new one is
   complete);
5. when Slurm signals that the time limit is `SSIG_GRACE_SEC` seconds away
   (`--signal=B:USR1@900`), asks the harvester to finish the primes in
   progress and writes a final snapshot;
6. writes `shardNNN.done` only if the harvester ran out of primes in its range
   and none failed.

A job that is killed without warning (node failure, `scancel`) loses at most
the work since its last snapshot. **Running `submit.sh` again continues
everything that is not done**; it refuses to submit while `ssig` jobs are still
queued, so that no shard runs twice. The plan is fixed once a shard has data:
to harvest another range, use a new `SSIG_OUT`.

How many jobs can run at once: as many as there are shards, since they share
nothing. The limits are your allocation and the QoS caps (thousands of cores
per user on `normal_q`), not the software. One shard on 16 cores uses the
harvester's parent process plus 16 workers; a worker needs well under 1 GB.

Rough size of a campaign, from the single-task timings above (about
3.5·10⁻⁴·p core-seconds per prime, so about 1.75·10⁻⁴·P²/ln P in total):

| p ≤ | core-hours | store |
|---|---|---|
| 200 000 | about 160 | 7 GB |
| 300 000 | about 350 | 15 GB |
| 500 000 | about 930 | 41 GB |
| 1 000 000 | about 3500 | about 160 GB (extrapolated) |

These are from one container core, not from ARC hardware, and should be read
as order-of-magnitude. Billing on ARC also counts memory (1 SU per 8 GB·hour
since January 2026), so do not request more memory than the default.

### Getting the data home

On your PC, with `ARC_USER` and `ARC_OUT` set in `~/.config/ssig/harvest.env`:

```sh
scripts/local/pull_arc.sh --dry-run   # what would be downloaded
scripts/local/pull_arc.sh             # rsync the shard tars, merge each into your store
```

It uses `datatransfer.arc.vt.edu`, the host ARC recommends for transfers. It
can be run while jobs are still going: the tars are consistent snapshots, and a
tar that changed since it was last merged is downloaded and merged again (only
the new primes are added). Downloads go to the work directory if one is set.
Stop the local harvester first (`harvest.sh stop`): `merge` needs the store's
lock.

So that the local harvester and ARC do not compute the same primes, give them
different ranges: for example `PMAX=100000` locally and `SSIG_PMIN=100001` on
ARC. Overlap is harmless (duplicates are skipped at merge) but wasted time.

# Running the harvest on ARC (Virginia Tech)

This folder holds what is needed to run the harvester on ARC's clusters.

| Job | What it produces | Limit on one desktop | What ARC adds |
|---|---|---|---|
| Harvest (`submit_harvest.sh`) | for every prime in a range of `p`: the sparse matrix of each `l`-isogeny graph, `l` in `{2,3,5,7,11,13}`, and its invariants, as one shard store per job | about `p = 3 * 10^5` in three days on seven workers (estimate) | the same range in a few hours, and `p` up to about `10^6` (about 3500 core-hours, 170 GB) |

The facts about ARC below were checked against its documentation on 30 December 2026 (links at the end). ARC
changes partition names and module versions from time to time, so if a command is refused, check the linked
page first.

**What has and has not been tested.** Nothing in this folder has been run, on ARC or anywhere else: the
scripts were written and checked for syntax only. The harvester commands they call (`run`, `snapshot`,
`merge`) have tests in `tests/`, including that two merged shards equal a single run and that a snapshot
taken during a run is consistent; those passed in the sandbox where this was written. An earlier version of
the job logic (resume from the tar, wind down on a signal) was exercised there with fake Slurm variables, but
`run_shard.py` is a rewrite of it and has not been. See "Known unknowns" before the large jobs.

## How it works

The catalog of a store is one SQLite file with one writer, so two jobs must never share a store. Each job
therefore harvests a **shard**: a store of its own covering a contiguous range of `p`.

1. One task of the harvester is one prime `p`.
2. The pack file `packs/.../p<p>.ssgpack` and every catalog row of that task belong to that `p` alone.
3. So stores over disjoint ranges have no file and no row in common, and merging them gives exactly what one
   harvester would have produced over the union.

While a job runs, its store is on the node's local disk (`$TMPDIR`), because SQLite and one small file per
prime are slow and unsafe on a network filesystem. Every 45 minutes, when Slurm warns that the time limit is
15 minutes away, and at the end, the job writes a consistent snapshot of the store as **one tar file** to
`ARC_OUT`. A job that is cut off and submitted again unpacks its tar and continues.

## 1. Get access

1. **Account.** Request an ARC account at <https://arc.vt.edu/account> (VT PID login).
2. **Allocation.** Jobs are charged to an allocation with a **Slurm account name**. It is not your PID:
   ColdFront, <https://coldfront.arc.vt.edu>, shows it, and so does the `quota` command on a login node. You
   need this name in step 4.
3. **Cost.** A core-hour and 8 GB of memory for an hour are each billed (the memory rate doubled in January
   2026), so the jobs ask for 2 GB per core and no more. `plan.py` prints the core-hours of a range before
   anything is submitted.

## 2. Log in

Off campus, connect to the VT VPN first. Then:

```
ssh <your PID>@owl1.arc.vt.edu
```

(`owl2`, `owl3` also work.) Either cluster is suitable: the harvest needs cores, not memory. Owl's standard
nodes have 96 cores and 2.9 TB of local disk, TinkerCliffs' have 128 cores and 480 GB. Each cluster has its
own `/scratch`.

## 3. Get the code

```
cd ~
git clone https://github.com/wmahaney/ssig_db.git
cd ssig_db
```

## 4. Edit the settings

Open `harvest/arc/config.sh` and set the first line to the Slurm account name from step 1:

```
export ARC_ACCOUNT="${ARC_ACCOUNT:-your_slurm_account_name}"
```

Replace only `your_slurm_account_name`. The other defaults are fine: snapshots go to
`/scratch/$USER/ssig_harvest`, the Python environment to `~/venvs/ssig_harvest`, and each job uses 16 cores.
Options for the harvester itself, the same for every shard, go in `ARC_RUN_ARGS`, for example
`--ell-pmax 11:100000,13:100000`.

## 5. Build the Python environment (once per cluster)

ARC asks that environments are built on the node type that will use them, and not inside a batch job:

```
interact -A <your Slurm account name> -p normal_q -t 1:00:00
bash harvest/arc/setup_env.sh
exit
```

The script loads ARC's Python module, makes a virtual environment, installs `python-flint`, `numpy` and `scipy`
from ready-made wheels, and then harvests a tiny shard (`p <= 400`) through the same code as the real jobs.
It must end with `Environment ready`.

If `module load` fails, run `module spider Python/3`, put an available 3.12 or 3.13 version in `ARC_PYMOD` in
`config.sh`, and run the script again.

## 6. Run the harvest

First look at the plan. This runs on the login node and submits nothing:

```
python3 harvest/arc/plan.py 100000 300000 --shards 8
```

It prints one line per shard: its range of `p`, the number of primes, the estimated core-hours and hours, the
time limit that would be requested (three times the estimate, at least one hour), and the size of the shard.
The ranges are chosen so that the shards cost about the same; later shards are narrower because large primes
cost more. The same arguments always give the same ranges.

Then go up in two rounds, and look at the log after the first before starting the second.

**Round 1: one small range, to check the setup and the timing.**

```
bash harvest/arc/submit_harvest.sh 100000 110000 1
squeue -u $USER
```

When it has finished, read the log:

```
tail /scratch/$USER/ssig_harvest/logs/shard_100000_110000_*.log
```

A good log ends with a line like `shard_100000_110000 complete=True graphs=... max_p=109987 failed=0 exit=0 ...s`.
Three things to check:

- `complete=True` and `failed=0`.
- The harvester's own lines `done elliptic:p=...: 6 graphs, max n=..., 31.2s` give the seconds per prime on
  one core. The plan assumes `3.5e-4 * p`, so about 37 s at `p = 105000`. If the real time is `k` times that,
  multiply every later estimate by `k`, or correct `SEC_PER_P` in `plan.py`.
- `seff <jobid>` shows the memory actually used.

**Round 2: the range you want.**

```
bash harvest/arc/submit_harvest.sh 110001 300000 8
```

`DRY=1 bash harvest/arc/submit_harvest.sh ...` prints the `sbatch` commands instead of submitting them.

How many jobs can run at once: all of them, since shards share nothing. The limits are the allocation and the
QoS caps of `normal_q` (thousands of cores per user), not the software.

## 7. Watch, and what to do when a job stops

| Command | Shows |
|---|---|
| `squeue -u $USER` | your waiting and running jobs; add `--start` for the expected start |
| `tail -f /scratch/$USER/ssig_harvest/logs/<file>.log` | progress of one job |
| `cat /scratch/$USER/ssig_harvest/shard_*.json` | the state of each shard at its last exit |
| `ls /scratch/$USER/ssig_harvest/*.done` | the finished shards |
| `seff <jobid>` | memory and CPU actually used, after the job ends |
| `scancel <jobid>` | cancels a job |

- **Pending with reason `Priority` or `Resources`:** normal, wait.
- **Pending with `AssocGrpBillingMinutes`:** the allocation's monthly units are used up.
- **Ended at the time limit, by `scancel`, or for any other reason:** submit the same command again. Finished
  shards are skipped (`already done`), shards still in the queue are left alone, and the others continue from
  their last snapshot. At most 45 minutes of work are lost, and none if the job got its warning signal.
- **`complete=False` with `failed` above 0:** some primes raised an error. Tell me the lines `task ... failed`
  from the log. After a fix, add `--retry-failed` to `ARC_RUN_ARGS` and submit again.

## 8. Bring the results back

`/scratch` deletes files older than 90 days, so do this soon after the jobs finish. On your own machine:

```
rsync -av --include='shard_*' --exclude='*' <PID>@datatransfer.arc.vt.edu:/scratch/<PID>/ssig_harvest/ /path/to/shards/
python harvest/arc/merge.py /path/to/shards
```

`merge.py` adds every shard to your store and then prints the ranges of `p` the store now covers. It can be
run while jobs are still going: the tars are consistent snapshots, and when a newer one arrives only the new
primes are added. Each tar is unpacked while it is merged; `--work /run/media/wem/WEM_FLASH` puts that on a
flash drive instead of the store's disk. Stop the local harvester first, because merging needs the store's lock.

## Known unknowns

1. **Nothing here has run.** See the note at the top. `setup_env.sh` and Round 1 are the tests.
2. **Run times.** `3.5e-4 * p` core-seconds per prime comes from two single tasks in a cloud container
   (27.7 s at `p = 80021`, 56.6 s at `p = 160001`). It was not measured on ARC's processors, nor above
   `p = 160001`, where the eigenvalue step (ARPACK) may grow faster than linearly. Time limits are three times
   the estimate, and a shard that hits its limit simply continues in the next job.
3. **The warning signal.** The job relies on `--signal=B:USR1@900` reaching `run_shard.py`, which is why
   `harvest.sbatch` starts it with `exec`. If the log of a job that hit its time limit has no line
   `signal 10: asking the harvester to finish`, the signal did not arrive; the periodic snapshot still bounds
   the loss at 45 minutes.
4. **Local disk.** The live store and, on a resumed job, the unpacked tar are in `$TMPDIR`. The largest shard
   of the plan must fit there with room to spare (480 GB on TinkerCliffs, 2.9 TB on Owl, shared with other jobs
   on the node). The harvester stops cleanly when less than 5 GB is free.
5. **Snapshot time.** Each snapshot rewrites the whole tar. For a shard of tens of GB on a busy `/scratch`
   this may take minutes; if it becomes a large share of the 45 minutes, use more, smaller shards.
6. **The Python module name** `Python/3.12.3-GCCcore-13.3.0` is the one in ARC's documentation, not one seen
   on the cluster.

## Files

| File | Purpose |
|---|---|
| `config.sh` | account name, output folder, environment path, cores per job |
| `setup_env.sh` | builds the Python environment and runs a self-test |
| `plan.py` | splits a range of `p` into shards; time and size estimates, and the `sbatch` flags derived from them |
| `submit_harvest.sh`, `harvest.sbatch`, `run_shard.py` | one shard per job |
| `merge.py` | adds the shards to your store |

## Sources (ARC documentation, read 30 December 2026)

- Owl (nodes, partitions, QoS, login nodes): <https://www.docs.arc.vt.edu/resources/compute/01owl.html>
- TinkerCliffs: <https://www.docs.arc.vt.edu/resources/compute/00tinkercliffs.html>
- Storage (`/scratch` 90-day purge, `$TMPDIR`): <https://www.docs.arc.vt.edu/resources/storage.html>
- Slurm options (account is not the PID): <https://www.docs.arc.vt.edu/usage/job_scheduling/02_slurm_options.html>
- Slurm overview (`quota`, example script): <https://www.docs.arc.vt.edu/usage/job_scheduling/01_slurm_overview.html>
- pip and venv environments: <https://www.docs.arc.vt.edu/usage/virtual_environments/virtual_env_pip.html>
- Data transfer (`datatransfer.arc.vt.edu`): <https://www.docs.arc.vt.edu/usage/data_transfer.html>
- January 2026 system changes (memory billing): <https://www.docs.arc.vt.edu/resources/systemchanges/2026_01.html>
- `interact`, VPN and Duo, and the pending reasons are taken from the ARC instructions of the L-isogeny graphs
  paper (`viz/arc/README.md`), which cites the FAQ: <https://docs.arc.vt.edu/usage/00faq.html>

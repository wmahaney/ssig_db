# Settings shared by every script in this folder. Edit the first line, then leave the file alone.
# A variable that is already set in the environment wins over the value here.
export ARC_ACCOUNT="${ARC_ACCOUNT:-your_slurm_account_name}"        # the Slurm account name of the allocation (ColdFront shows it)
export ARC_OUT="${ARC_OUT:-/scratch/$USER/ssig_harvest}"        # shard snapshots and logs; /scratch is purged after 90 days
export ARC_VENV="${ARC_VENV:-$HOME/venvs/ssig_harvest}"          # the Python environment made by setup_env.sh

export ARC_PARTITION="${ARC_PARTITION:-normal_q}"                     # CPU partition, same name on Owl and TinkerCliffs
export ARC_PYMOD="${ARC_PYMOD:-Python/3.12.3-GCCcore-13.3.0}"     # see `module spider Python/3` if this one is gone
export ARC_CPUS="${ARC_CPUS:-16}"                                  # cores per shard job (one worker process per core)
export ARC_RUN_ARGS="${ARC_RUN_ARGS:-}"                            # extra options for `python -m ssig.harvest run`, same for every shard
export ARC_REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"   # the repository checkout

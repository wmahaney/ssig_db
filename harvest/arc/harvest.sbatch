#!/bin/bash
# One shard: every prime $1 <= p <= $2 into its own store. Submit through submit_harvest.sh, which sets cores,
# memory, time and --signal (so that the job gets 15 minutes of warning before its time limit).
#SBATCH --nodes=1
#SBATCH --ntasks=1
set -euo pipefail
source "$ARC_ARCDIR/config.sh"
module reset
module load "$ARC_PYMOD"
source "$ARC_VENV/bin/activate"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1      # the parallelism is one process per prime
cd "$ARC_REPO"
# exec: Slurm's warning signal goes to the batch shell, and python has to be that process to receive it
exec python harvest/arc/run_shard.py --pmin "$1" --pmax "$2" --out "$ARC_OUT" --jobs "$SLURM_CPUS_PER_TASK" \
     --run-args="$ARC_RUN_ARGS"

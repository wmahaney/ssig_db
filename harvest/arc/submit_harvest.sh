#!/bin/bash
# Usage: bash harvest/arc/submit_harvest.sh PMIN PMAX [SHARDS]   (one job per shard of PMIN <= p <= PMAX; default 8 shards)
#        DRY=1 bash harvest/arc/submit_harvest.sh ...            (print the sbatch commands without submitting)
# Submitting the same command again continues every shard that is not finished and skips the finished ones.
set -euo pipefail
export ARC_ARCDIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$ARC_ARCDIR/config.sh"
mkdir -p "$ARC_OUT/logs"
while read -r lo hi flags; do
  name="shard_${lo}_${hi}"
  if [ -e "$ARC_OUT/$name.done" ]; then echo "$name already done"; continue; fi
  if [ -z "${DRY:-}" ] && [ -n "$(squeue -h -u "$USER" -n "ssig_$name" -o %i)" ]; then
    echo "$name is already queued or running, not submitted again"; continue   # two jobs would overwrite each other's snapshot
  fi
  cmd=(sbatch --account="$ARC_ACCOUNT" --partition="$ARC_PARTITION" $flags --job-name="ssig_$name"
       --signal=B:USR1@900 --export=ALL --output="$ARC_OUT/logs/${name}_%j.log" "$ARC_ARCDIR/harvest.sbatch" "$lo" "$hi")
  if [ -n "${DRY:-}" ]; then echo "${cmd[@]}"; else "${cmd[@]}" < /dev/null; fi
done < <(python3 "$ARC_ARCDIR/plan.py" "$1" "$2" --shards "${3:-8}" --cpus "$ARC_CPUS" --flags)

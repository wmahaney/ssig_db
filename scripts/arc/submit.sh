#!/usr/bin/env bash
# Submit (or continue) the sharded harvest on ARC as one Slurm job array.
#
#   scripts/arc/submit.sh             plan the shards (first time) and submit every unfinished one
#   scripts/arc/submit.sh --dry-run   show the plan and the sbatch command, submit nothing
#   scripts/arc/submit.sh --replan    discard the plan (only allowed while no shard has data)
#   scripts/arc/submit.sh 3 5         submit only shards 3 and 5
#
# Run it again whenever jobs have ended (time limit, node failure): finished
# shards are skipped and the others continue from their last snapshot.
set -euo pipefail
# shellcheck source=scripts/arc/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

dry=0; replan=0; only=()
for a in "$@"; do
  case "$a" in
    --dry-run) dry=1 ;;
    --replan) replan=1 ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    ''|*[!0-9]*) die "unknown argument $a" ;;
    *) only+=("$a") ;;
  esac
done
[ -n "${SSIG_ACCOUNT:-}" ] || [ "$dry" = 1 ] || die "set SSIG_ACCOUNT in $SSIG_ENV_FILE (the Slurm account from ColdFront or 'quota', not your PID)"
[ -n "${SSIG_PMAX:-}" ] || die "set SSIG_PMAX in $SSIG_ENV_FILE"
mkdir -p "$SSIG_OUT/logs"

plan="$SSIG_OUT/plan.tsv"
want="# plan pmin=$SSIG_PMIN pmax=$SSIG_PMAX shards=$SSIG_SHARDS"
shopt -s nullglob
if [ -f "$plan" ] && [ "$(head -n 1 "$plan")" != "$want" ]; then
  data=("$SSIG_OUT"/shard*.tar)
  if [ "$replan" = 1 ] && [ ${#data[@]} -eq 0 ]; then
    rm -f "$plan" "$SSIG_OUT"/shard*.done "$SSIG_OUT"/shard*.status
  else
    echo "the existing plan in $plan was made with other settings:" >&2
    echo "  $(head -n 1 "$plan")" >&2
    echo "  now: $want" >&2
    die "restore those settings to continue it, or use a new SSIG_OUT for the new range (a plan with shard data cannot be changed: the ranges would overlap)"
  fi
fi
if [ ! -f "$plan" ]; then
  ssig_python_env
  { echo "$want"
    (cd "$SSIG_REPO" && python -m ssig.harvest plan --store "$SSIG_OUT/.no-store" \
        --pmin "$SSIG_PMIN" --pmax "$SSIG_PMAX" --shards "$SSIG_SHARDS")
  } > "$plan.tmp"
  mv "$plan.tmp" "$plan"
fi
echo "plan ($plan):"
sed 's/^/  /' "$plan"

n="$(plan_count)"
todo=()
for ((k = 0; k < n; k++)); do
  if [ ${#only[@]} -gt 0 ]; then
    keep=0; for o in "${only[@]}"; do [ "$o" = "$k" ] && keep=1; done
    [ "$keep" = 1 ] || continue
  fi
  [ -f "$SSIG_OUT/$(shard_name "$k").done" ] && continue
  todo+=("$k")
done
if [ ${#todo[@]} -eq 0 ]; then
  echo "every shard is finished. Download with scripts/local/pull_arc.sh on your own machine."
  exit 0
fi
array="$(IFS=,; echo "${todo[*]}")"
[ -n "${SSIG_MAX_PARALLEL:-}" ] && array="$array%$SSIG_MAX_PARALLEL"

cmd=(sbatch --parsable --job-name=ssig --account="${SSIG_ACCOUNT:-ACCOUNT}" --partition="$SSIG_PARTITION"
     --nodes=1 --ntasks=1 --cpus-per-task="$SSIG_CPUS" --time="$SSIG_TIME"
     --array="$array" --signal="B:USR1@$SSIG_GRACE_SEC"
     --output="$SSIG_OUT/logs/%x-%A_%a.out"
     --export="ALL,SSIG_REPO=$SSIG_REPO,SSIG_ENV_FILE=$SSIG_ENV_FILE")
[ -n "${SSIG_QOS:-}" ] && cmd+=(--qos="$SSIG_QOS")
[ -n "${SSIG_MEM:-}" ] && cmd+=(--mem="$SSIG_MEM")
cmd+=("$SSIG_REPO/scripts/arc/harvest.sbatch")

echo "shards to run: ${todo[*]}  (${SSIG_CPUS} cores each, time limit $SSIG_TIME)"
printf '  %q' "${cmd[@]}"; echo
if [ "$dry" = 1 ]; then echo "(dry run: nothing submitted)"; exit 0; fi
if [ -n "$(squeue -h -u "$ME" -n ssig -o %i 2>/dev/null || true)" ]; then
  die "ssig jobs are already queued or running (see scripts/arc/status.sh); cancel them with 'scancel -n ssig -u $ME' or wait, so that no shard runs twice"
fi
jobid="$("${cmd[@]}")"
echo "submitted job array $jobid"
echo "watch: scripts/arc/status.sh    logs: $SSIG_OUT/logs/"

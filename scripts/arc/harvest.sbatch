#!/usr/bin/env bash
# One shard of the harvest = one task of the job array made by scripts/arc/submit.sh.
# (Account, partition, cores, time and --signal are passed by submit.sh on the
# sbatch command line, so that they come from your arc.env.)
#
# The shard's store lives on the node's local disk ($TMPDIR) while the job runs:
# SQLite and many small pack files are slow and fragile on network file systems.
# A consistent snapshot (one .tar) is copied to $SSIG_OUT every SSIG_SNAPSHOT_MIN
# minutes, when Slurm signals the end of the time limit, and when the shard is
# finished. A restarted shard unpacks its last snapshot and continues.
#SBATCH --job-name=ssig
#SBATCH --nodes=1
#SBATCH --ntasks=1
set -uo pipefail

: "${SSIG_REPO:?SSIG_REPO is not set; submit with scripts/arc/submit.sh}"
# shellcheck source=scripts/arc/common.sh
source "$SSIG_REPO/scripts/arc/common.sh"

k="${SLURM_ARRAY_TASK_ID:?not an array task; submit with scripts/arc/submit.sh}"
name="$(shard_name "$k")"
pmin="$(plan_field "$k" 2)"; pmax="$(plan_field "$k" 3)"
[ -n "$pmin" ] && [ -n "$pmax" ] || die "shard $k is not in $SSIG_OUT/plan.tsv"
jobs="${SLURM_CPUS_PER_TASK:-$SSIG_CPUS}"
work="${TMPDIR:-/tmp}/ssig-${SLURM_JOB_ID:-$$}-$k"
store="$work/$name"
tar_out="$SSIG_OUT/$name.tar"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1

echo "$(date '+%F %T') $name: p in [$pmin, $pmax], $jobs workers, node $(hostname), local disk $work"
ssig_python_env
cd "$SSIG_REPO" || die "cannot cd to $SSIG_REPO"
mkdir -p "$work" || die "cannot create $work"
trap 'rm -rf "$work"' EXIT

if [ -f "$SSIG_OUT/$name.done" ]; then echo "$name is already finished"; exit 0; fi
if [ -f "$tar_out" ]; then
  echo "resuming from $tar_out"
  tar -xf "$tar_out" -C "$work" || die "cannot unpack $tar_out"
  [ -f "$store/catalog.sqlite" ] || die "$tar_out does not contain $name/catalog.sqlite"
fi

snapshot() {   # consistent while the harvester runs; written atomically
  python -m ssig.harvest snapshot --store "$store" --to "$tar_out" --name "$name" >/dev/null \
    && python -m ssig.harvest status --store "$store" > "$SSIG_OUT/$name.status.tmp" \
    && mv "$SSIG_OUT/$name.status.tmp" "$SSIG_OUT/$name.status" \
    && echo "$(date '+%F %T') snapshot written: $(du -h "$tar_out" | cut -f1)"
}

# shellcheck disable=SC2086
python -u -m ssig.harvest run --store "$store" --yes --force \
  --pmin "$pmin" --pmax "$pmax" --jobs "$jobs" \
  --max-store-gb 0 --min-free-gb "$SSIG_MIN_FREE_GB" ${SSIG_RUN_ARGS:-} &
hpid=$!

winding_down=0
wind_down() {
  winding_down=1
  echo "$(date '+%F %T') time limit close: asking the harvester to finish the primes in progress"
  kill -TERM "$hpid" 2>/dev/null
}
trap wind_down USR1 TERM INT

last=$(date +%s)
while kill -0 "$hpid" 2>/dev/null; do
  if [ "$winding_down" = 1 ]; then nap=2; else nap=20; fi
  sleep "$nap" & wait $!      # 'wait' returns at once when a signal arrives
  now=$(date +%s)
  if [ "$winding_down" = 0 ] && [ $((now - last)) -ge $((SSIG_SNAPSHOT_MIN * 60)) ] \
     && [ -f "$store/catalog.sqlite" ]; then
    snapshot; last=$(date +%s)
  fi
done
wait "$hpid"; rc=$?
echo "$(date '+%F %T') harvester exited with status $rc"

[ -f "$store/catalog.sqlite" ] || die "the harvester wrote no store; see the messages above"
snapshot || die "final snapshot failed; the previous snapshot (if any) is still at $tar_out"

state="$(python - "$store" <<'PY'
import json, sqlite3, sys
db = sqlite3.connect(sys.argv[1] + "/catalog.sqlite")
r = db.execute("SELECT value FROM info WHERE key='last_run'").fetchone()
lr = json.loads(r[0]) if r else {}
print("complete" if lr.get("complete") else "partial", lr.get("failed_tasks", 0))
PY
)"
echo "$name: $state"
case "$state" in
  "complete 0") date '+%F %T' > "$SSIG_OUT/$name.done"; echo "$name finished: every prime in [$pmin, $pmax] is done" ;;
  complete*) echo "$name reached the end of its range but some primes failed; see $SSIG_OUT/$name.status and re-run with SSIG_RUN_ARGS='--retry-failed'" ;;
  *) echo "$name is not finished; run scripts/arc/submit.sh again to continue it" ;;
esac

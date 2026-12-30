#!/usr/bin/env bash
# Show the queue and the progress of every shard.   scripts/arc/status.sh
set -euo pipefail
# shellcheck source=scripts/arc/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

if command -v squeue >/dev/null 2>&1; then
  echo "== queue"
  squeue -u "$ME" -n ssig -o '%.18i %.9P %.8T %.10M %.11l %R' || true
fi
[ -f "$SSIG_OUT/plan.tsv" ] || die "no plan yet in $SSIG_OUT (run scripts/arc/submit.sh)"
echo "== shards in $SSIG_OUT"
printf '%-9s %-21s %-9s %10s %9s %7s %8s  %s\n' shard "p range" state "max p" graphs failed size snapshot
n="$(plan_count)"; done_n=0
for ((k = 0; k < n; k++)); do
  name="$(shard_name "$k")"
  range="$(plan_field "$k" 2)-$(plan_field "$k" 3)"
  state=waiting; maxp=-; graphs=-; failed=-; size=-; when=-
  if [ -f "$SSIG_OUT/$name.status" ]; then
    state=partial
    read -r maxp graphs failed < <(python3 - "$SSIG_OUT/$name.status" <<'PY'
import json, sys
s = open(sys.argv[1]).read()
d = json.loads(s[s.index("{"):])
print(d.get("max_p"), d.get("graphs"), d.get("tasks_failed"))
PY
    ) || true
  fi
  if [ -f "$SSIG_OUT/$name.tar" ]; then
    size="$(du -h "$SSIG_OUT/$name.tar" | cut -f1)"
    when="$(date -r "$SSIG_OUT/$name.tar" '+%m-%d %H:%M')"
  fi
  if [ -f "$SSIG_OUT/$name.done" ]; then state="done"; done_n=$((done_n + 1)); fi
  printf '%-9s %-21s %-9s %10s %9s %7s %8s  %s\n' "$name" "$range" "$state" "$maxp" "$graphs" "$failed" "$size" "$when"
done
echo "$done_n of $n shards finished; total $(du -sh "$SSIG_OUT" | cut -f1) in $SSIG_OUT"
[ "$done_n" = "$n" ] || echo "if no ssig jobs are queued above, continue with: scripts/arc/submit.sh"

#!/usr/bin/env bash
# Run the ssig harvester on this machine in the background, at low priority.
#
#   scripts/local/harvest.sh start [run options]   start in the background (asks once if the
#                                                  store is on the system disk)
#   scripts/local/harvest.sh fg [run options]      run in this terminal (Ctrl-C stops cleanly)
#   scripts/local/harvest.sh night HOURS           start, and stop submitting new primes after HOURS
#   scripts/local/harvest.sh stop                  finish the primes in progress, then exit
#   scripts/local/harvest.sh status                running or not, counts, largest p, last run
#   scripts/local/harvest.sh log                   follow the log (Ctrl-C leaves the harvester running)
#   scripts/local/harvest.sh estimate              projected size and hours against p
#   scripts/local/harvest.sh where                 which store and work directory are in use
#
# Settings: ~/.config/ssig/harvest.env (template: scripts/local/harvest.env.example),
# or the file named by $SSIG_HARVEST_ENV. Extra arguments are passed to
# `python -m ssig.harvest run` and override the settings.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
ENV_FILE="${SSIG_HARVEST_ENV:-${XDG_CONFIG_HOME:-$HOME/.config}/ssig/harvest.env}"
# shellcheck disable=SC1090
[ -f "$ENV_FILE" ] && source "$ENV_FILE"

if [ -z "${PYTHON:-}" ]; then
  if [ -x "$REPO/.venv/bin/python" ]; then PYTHON="$REPO/.venv/bin/python"; else PYTHON=python3; fi
fi
[ -n "${SSIG_STORE:-}" ] && export SSIG_STORE
[ -n "${WORK_DIR:-}" ] && export SSIG_WORK="$WORK_DIR"
NICE="${NICE:-15}"
IONICE="${IONICE:-3}"
MAX_STORE_GB="${MAX_STORE_GB:-8}"
MIN_FREE_GB="${MIN_FREE_GB:-5}"

die() { echo "harvest.sh: $*" >&2; exit 1; }
py() { (cd "$REPO" && "$PYTHON" "$@"); }
harvest() { py -m ssig.harvest "$@"; }

"$PYTHON" -c 'import flint, numpy, scipy' 2>/dev/null \
  || die "$PYTHON cannot import flint/numpy/scipy. Install with: $PYTHON -m pip install -r $REPO/requirements.txt (or set PYTHON in $ENV_FILE)"

store_root() {
  py -c 'from ssig.location import resolve_store; print(resolve_store(None)[0])'
}

# pid of a running harvester on this store (from its lock file), or nothing
running_pid() {
  local lock pid
  lock="$(store_root)/harvest.lock"
  [ -f "$lock" ] || return 0
  pid="$(cat "$lock" 2>/dev/null || true)"
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then echo "$pid"; fi
}

run_args() {
  local -a a=(run --max-store-gb "$MAX_STORE_GB" --min-free-gb "$MIN_FREE_GB")
  [ -n "${JOBS:-}" ] && a+=(--jobs "$JOBS")
  [ -n "${PMAX:-}" ] && a+=(--pmax "$PMAX")
  # shellcheck disable=SC2206
  [ -n "${RUN_ARGS:-}" ] && a+=($RUN_ARGS)
  printf '%s\n' "${a[@]}"
}

preflight() {
  # Ask the storage questions (system disk, missing store, unmounted drive) in the
  # terminal now, because the background process has no terminal to ask in.
  local yes=False
  [ "${ASSUME_YES:-0}" = 1 ] && yes=True
  py -c "
import sys
from ssig.location import resolve_store, check_store, resolve_work, check_work
root, src = resolve_store(None)
check_store(root, src, assume_yes=$yes)
print('store:', root)
work, wsrc = resolve_work(None)
if work:
    print('intermediate files:', check_work(work, wsrc, root, assume_yes=$yes))
"
}

lowprio() {
  local -a prio=(nice -n "$NICE")
  if command -v ionice >/dev/null 2>&1; then prio+=(ionice -c "$IONICE"); fi
  "${prio[@]}" "$@"
}

start_bg() {
  local pid root out
  pid="$(running_pid)"
  [ -z "$pid" ] || die "already running (pid $pid). Use: $0 stop"
  preflight
  root="$(store_root)"
  mkdir -p "$root/logs"
  out="$root/logs/console.log"
  mapfile -t args < <(run_args)
  local -a prio=(nice -n "$NICE")
  if command -v ionice >/dev/null 2>&1; then prio+=(ionice -c "$IONICE"); fi
  (cd "$REPO" && nohup setsid "${prio[@]}" \
      "$PYTHON" -u -m ssig.harvest "${args[@]}" --yes "$@" >>"$out" 2>&1 < /dev/null &)
  for _ in $(seq 50); do sleep 0.2; pid="$(running_pid)"; [ -n "$pid" ] && break; done
  if [ -n "$pid" ]; then
    echo "harvester running (pid $pid); log: $root/logs/harvest.log"
    echo "stop it with: $0 stop"
  else
    echo "harvester did not start; last lines of $out:" >&2
    tail -n 20 "$out" >&2
    exit 1
  fi
}

cmd="${1:-}"; [ $# -gt 0 ] && shift
case "$cmd" in
  start) start_bg "$@" ;;
  night)
    [ $# -ge 1 ] || die "usage: $0 night HOURS [run options]"
    h="$1"; shift; start_bg --hours "$h" "$@" ;;
  fg)
    mapfile -t args < <(run_args)
    (cd "$REPO" && lowprio "$PYTHON" -u -m ssig.harvest "${args[@]}" "$@") ;;
  stop)
    pid="$(running_pid)"
    [ -n "$pid" ] || { echo "not running"; exit 0; }
    echo "asking pid $pid to stop after the primes in progress (this can take a few minutes)..."
    kill -INT "$pid"
    while kill -0 "$pid" 2>/dev/null; do sleep 2; done
    echo "stopped." ;;
  status)
    pid="$(running_pid)"
    if [ -n "$pid" ]; then echo "running: pid $pid"; else echo "not running"; fi
    harvest status ;;
  log) tail -n 40 -F "$(store_root)/logs/harvest.log" ;;
  estimate) harvest estimate "$@" ;;
  where) harvest where "$@" ;;
  ""|-h|--help|help) sed -n '2,17p' "$0" ;;
  *) die "unknown command '$cmd' (try: $0 help)" ;;
esac

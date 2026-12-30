#!/usr/bin/env bash
# Download finished shards from Virginia Tech ARC and merge them into the local store.
#
#   scripts/local/pull_arc.sh            download new/changed shard tars, then merge them
#   scripts/local/pull_arc.sh --dry-run  only list what would be downloaded
#   scripts/local/pull_arc.sh --no-merge download only
#   scripts/local/pull_arc.sh --merge-only   merge what is already downloaded
#
# Needs ARC_USER and ARC_OUT in ~/.config/ssig/harvest.env (see harvest.env.example)
# and the VT network or VPN. rsync asks for your VT password / Duo unless you have
# an ssh key or ControlMaster set up. Safe to re-run: rsync skips unchanged tars
# and merge skips graphs that are already in the store.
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
ARC_HOST="${ARC_HOST:-datatransfer.arc.vt.edu}"

die() { echo "pull_arc.sh: $*" >&2; exit 1; }
dry=0; do_pull=1; do_merge=1
for a in "$@"; do
  case "$a" in
    --dry-run) dry=1; do_merge=0 ;;
    --no-merge) do_merge=0 ;;
    --merge-only) do_pull=0 ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) die "unknown option $a" ;;
  esac
done

STORE="$(cd "$REPO" && "$PYTHON" -c 'from ssig.location import resolve_store; print(resolve_store(None)[0])')"
if [ -z "${INCOMING:-}" ]; then
  if [ -n "${WORK_DIR:-}" ]; then INCOMING="$WORK_DIR/ssig_work/incoming"; else INCOMING="$STORE/incoming"; fi
fi

if [ "$do_pull" = 1 ]; then
  [ -n "${ARC_USER:-}" ] || die "set ARC_USER (your VT PID) in $ENV_FILE"
  [ -n "${ARC_OUT:-}" ] || die "set ARC_OUT (SSIG_OUT on ARC) in $ENV_FILE"
  command -v rsync >/dev/null || die "rsync is not installed"
  flags=(-av --partial --include='shard*.tar' --include='plan.tsv' --include='shard*.status' --include='shard*.done' --exclude='*')
  [ "$dry" = 1 ] && flags+=(--dry-run)
  [ "$dry" = 1 ] || mkdir -p "$INCOMING"
  echo "rsync ${ARC_USER}@${ARC_HOST}:${ARC_OUT}/ -> $INCOMING/"
  rsync "${flags[@]}" "${ARC_USER}@${ARC_HOST}:${ARC_OUT}/" "$INCOMING/"
fi

if [ "$do_merge" = 1 ]; then
  shopt -s nullglob
  tars=("$INCOMING"/shard*.tar)
  [ ${#tars[@]} -gt 0 ] || { echo "no shard tars in $INCOMING"; exit 0; }
  need=()
  for t in "${tars[@]}"; do   # skip tars merged before and unchanged since
    stamp="$t.merged"
    if [ -f "$stamp" ] && [ ! "$t" -nt "$stamp" ]; then continue; fi
    need+=("$t")
  done
  [ ${#need[@]} -gt 0 ] || { echo "all ${#tars[@]} downloaded shards are already merged"; exit 0; }
  yes=(); [ "${ASSUME_YES:-0}" = 1 ] && yes=(--yes)
  for t in "${need[@]}"; do
    echo "== merging $(basename "$t")"
    (cd "$REPO" && "$PYTHON" -m ssig.harvest merge "${yes[@]}" "$t")
    touch -r "$t" "$t.merged"
    if [ "${DELETE_AFTER_MERGE:-0}" = 1 ]; then : > "$t.merged"; rm -f "$t"; fi
  done
  (cd "$REPO" && "$PYTHON" -m ssig.harvest status --coverage)
fi

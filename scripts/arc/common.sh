# Shared by the ARC scripts: locate the repo, load settings, define helpers.
# shellcheck shell=bash
SSIG_REPO="${SSIG_REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
SSIG_ENV_FILE="${SSIG_ENV_FILE:-${XDG_CONFIG_HOME:-$HOME/.config}/ssig/arc.env}"
if [ -f "$SSIG_ENV_FILE" ]; then
  # shellcheck disable=SC1090
  source "$SSIG_ENV_FILE"
elif [ "${SSIG_ALLOW_NO_ENV:-0}" != 1 ]; then
  echo "no settings file at $SSIG_ENV_FILE; create it with:" >&2
  echo "  mkdir -p $(dirname "$SSIG_ENV_FILE") && cp $SSIG_REPO/scripts/arc/arc.env.example $SSIG_ENV_FILE" >&2
  exit 1
fi
SSIG_PARTITION="${SSIG_PARTITION:-normal_q}"
SSIG_CPUS="${SSIG_CPUS:-16}"
SSIG_TIME="${SSIG_TIME:-1-00:00:00}"
SSIG_PMIN="${SSIG_PMIN:-2}"
SSIG_SHARDS="${SSIG_SHARDS:-8}"
SSIG_OUT="${SSIG_OUT:-$HOME/ssig_out}"
SSIG_PYTHON_MODULE="${SSIG_PYTHON_MODULE-Python/3.12.3-GCCcore-13.3.0}"
SSIG_VENV="${SSIG_VENV:-$HOME/venvs/ssig}"
SSIG_SNAPSHOT_MIN="${SSIG_SNAPSHOT_MIN:-45}"
SSIG_GRACE_SEC="${SSIG_GRACE_SEC:-900}"
SSIG_MIN_FREE_GB="${SSIG_MIN_FREE_GB:-5}"

# shellcheck disable=SC2034
ME="${USER:-$(id -un)}"

die() { echo "ssig: $*" >&2; exit 1; }

# Load the Python module (when the module system exists) and activate the venv.
ssig_python_env() {
  if [ -n "$SSIG_PYTHON_MODULE" ] && type module >/dev/null 2>&1; then
    module reset >/dev/null 2>&1 || true
    module load "$SSIG_PYTHON_MODULE" || die "cannot load module $SSIG_PYTHON_MODULE (try: module spider Python/3)"
  fi
  [ -f "$SSIG_VENV/bin/activate" ] || die "no virtual environment at $SSIG_VENV; run scripts/arc/setup.sh on a login node first"
  # shellcheck disable=SC1091
  source "$SSIG_VENV/bin/activate"
}

shard_name() { printf 'shard%03d' "$1"; }

# plan_field INDEX COLUMN  (columns: 1 index, 2 pmin, 3 pmax, 4 primes)
plan_field() { awk -F'\t' -v i="$1" -v c="$2" '$1 == i { print $c }' "$SSIG_OUT/plan.tsv"; }
plan_count() { grep -vc '^#' "$SSIG_OUT/plan.tsv"; }

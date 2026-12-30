#!/usr/bin/env bash
# One-time setup on an ARC login node: create the Python environment.
#
#   git clone https://github.com/wmahaney/ssig_db && cd ssig_db
#   mkdir -p ~/.config/ssig && cp scripts/arc/arc.env.example ~/.config/ssig/arc.env
#   nano ~/.config/ssig/arc.env          # set SSIG_ACCOUNT, PMIN/PMAX
#   scripts/arc/setup.sh
#
# ARC's guidance is to build the environment on a login node of the cluster
# whose compute nodes will use it, never inside a batch job, and to load the same
# Python module in the job (docs.arc.vt.edu, "Managing Virtual Environments Using
# pip and venv"). If you use both TinkerCliffs and Owl, give each its own SSIG_VENV.
set -euo pipefail
SSIG_ALLOW_NO_ENV=1
# shellcheck source=scripts/arc/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

if [ -n "$SSIG_PYTHON_MODULE" ] && type module >/dev/null 2>&1; then
  module reset >/dev/null 2>&1 || true
  module load "$SSIG_PYTHON_MODULE" || die "cannot load $SSIG_PYTHON_MODULE; pick one from 'module spider Python/3' and set SSIG_PYTHON_MODULE"
fi
PY="${SSIG_BASE_PYTHON:-python3}"
echo "using $($PY --version) at $(command -v "$PY")"
[ -d "$SSIG_VENV" ] || "$PY" -m venv "$SSIG_VENV"
# shellcheck disable=SC1091
source "$SSIG_VENV/bin/activate"
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -r "$SSIG_REPO/requirements.txt"
cd "$SSIG_REPO"
python - <<'PY'
import flint, numpy, scipy
from ssig.harvest import run_task, Store
import tempfile, time
d = tempfile.mkdtemp()
Store(d)
t = time.perf_counter()
r = run_task(d, "elliptic", {"ells": [2, 3]}, {"p": 1009, "ells": [2, 3], "sets": [[2, 3]]}, {}, [])
from ssig.supersingular import expected_count
assert len(r["graphs"]) == 3 and r["max_n"] == expected_count(1009), (len(r["graphs"]), r["max_n"])
print(f"ok: python-flint {flint.__version__}, numpy {numpy.__version__}, scipy {scipy.__version__}; "
      f"test prime p=1009 built in {time.perf_counter() - t:.1f}s")
PY
mkdir -p "$SSIG_OUT"
echo "environment ready at $SSIG_VENV; shard snapshots will go to $SSIG_OUT"
echo "next: scripts/arc/submit.sh"

#!/bin/bash
# Makes the Python environment. Run it once per cluster, inside an interactive job on a compute node
# (ARC asks that environments are built on the node type that will use them, and not inside a batch job):
#   interact -A <account> -p normal_q -t 1:00:00
#   bash harvest/arc/setup_env.sh
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/config.sh"
module reset
module load "$ARC_PYMOD"
python -m venv ${ARC_VENV_FLAGS:-} "$ARC_VENV"
source "$ARC_VENV/bin/activate"
pip install --upgrade pip
# Wheels only, so nothing is compiled: python-flint brings its own FLINT library.
pip install --only-binary=:all: python-flint numpy scipy
mkdir -p "$ARC_OUT/logs"
# Self-test: a tiny shard (p <= 400) through the same code path as the real jobs (well under a minute).
cd "$ARC_REPO"
python harvest/arc/run_shard.py --pmin 2 --pmax 400 --out "$ARC_OUT/selftest" --jobs 2
echo "Environment ready in $ARC_VENV"

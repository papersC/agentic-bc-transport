#!/usr/bin/env bash
# Reproduce every number, table and figure in the paper (about 10-15 min on a laptop).
set -euo pipefail
cd "$(dirname "$0")"
python3 -m venv .venv && . .venv/bin/activate
pip install -q -r requirements.txt
python -m pytest -q tests
python scripts/gas_benchmark.py        # compiles Solidity 0.8.24, measures gas, checks EVM == Python model
python scripts/run_experiments.py      # E1-E4, 20/10 seeds, writes results/*.csv|json
python scripts/make_figures.py         # writes figures/*.pdf
python scripts/make_tables.py          # writes paper/tables/*.tex
cp figures/*.pdf paper/figures/        # figures used by paper/main.tex

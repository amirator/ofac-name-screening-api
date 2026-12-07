#!/usr/bin/env bash
# Same as `make all`, for machines without make: evaluate -> figures -> fixtures -> README -> tests
set -euo pipefail
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || { python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt; }
export PYTHONPATH=src
PY=.venv/bin/python
$PY -m screening.evaluate
$PY -m screening.figures
$PY scripts/make_fixtures.py
$PY -m screening.readme
$PY -m pytest -q

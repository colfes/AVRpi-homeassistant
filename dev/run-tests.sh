#!/usr/bin/env bash
# Run linters and tests in a container (Home Assistant needs Python 3.14).
# Usage: dev/run-tests.sh [pytest args...]
set -euo pipefail
cd "$(dirname "$0")/.."
docker build -q -f dev/Dockerfile.test -t pioneer-avr-test . >/dev/null
docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -e RUFF_CACHE_DIR=/tmp/ruff \
  -v "$PWD:/work" -w /work pioneer-avr-test sh -c '
    ruff format --check . && ruff check . &&
    python -m pytest -p no:cacheprovider "$@"' -- "$@"

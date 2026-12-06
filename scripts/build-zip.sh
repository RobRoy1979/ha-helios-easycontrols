#!/usr/bin/env bash
# Build dist/helios_easycontrols.zip (see scripts/package.py).
set -euo pipefail
cd "$(dirname "$0")/.."
exec python3 scripts/package.py "$@"
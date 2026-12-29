#!/usr/bin/env bash
set -euo pipefail
exec python3 -Bu "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/edt.py" validate "$@"

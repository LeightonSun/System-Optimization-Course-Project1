#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export LC_ALL=C TZ=UTC PYTHONDONTWRITEBYTECODE=1
exec python3 -B -u -m scripts.run "$@"

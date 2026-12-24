#!/usr/bin/env bash
set -Eeuo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
python3 "$root/tests/test-ghcr-recovery.py" "$root/recipe/pib-e2-fetch-ghcr-image.py"

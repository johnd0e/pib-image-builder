#!/usr/bin/env bash
set -Eeuo pipefail

if [[ "${1:-}" == --help || "${1:-}" == -h ]]; then
  echo "Usage: sudo bash scripts/recover-build-host-space.sh --expected-root-partuuid PARTUUID --target-free-bytes BYTES [--delete-legacy-e2-images] [--apply]"
  exit
fi
[[ "$EUID" -eq 0 ]] || { echo 'Run through sudo on the target Linux host' >&2; exit 1; }
project="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
settings="$project/scripts/host-settings.py"
python3 "$settings" check-storage
temporary="$(mktemp -d)"
trap 'rm -rf -- "$temporary"' EXIT
python3 "$settings" render-file "$project/scripts/recover-build-host-space-install.sh" "$temporary/recover-build-host-space.sh"
python3 "$settings" render-file "$project/scripts/cleanup-failed-build-raw.sh" "$temporary/cleanup-failed-build-raw.sh"
bash "$temporary/recover-build-host-space.sh" "$@"

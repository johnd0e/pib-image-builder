#!/usr/bin/env bash
set -Eeuo pipefail

project="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
settings="$project/scripts/host-settings.py"
python3 "$settings" check-storage
stage="$(python3 "$settings" get stage_root)"
cache="$(python3 "$settings" get cache_root)"
[[ -f "$stage/recipe/pib_download_cache.py" && ! -L "$stage/recipe/pib_download_cache.py" ]] \
  || { echo 'Stage the current recipe first with scripts/prepare-run.sh stage.' >&2; exit 1; }
exec python3 "$stage/recipe/pib_download_cache.py" --root "$cache" "$@"

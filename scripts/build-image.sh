#!/usr/bin/env bash
set -Eeuo pipefail

[[ $# == 2 || $# == 3 ]] || { echo 'Usage: build-image.sh RUN_ID_OR_RELEASE_TAG VARIANT_OR_ALL [RUNTIME_SECONDS]' >&2; exit 2; }
selector=$1
selection=$2
script_dir="$(cd -- "$(dirname -- "$0")" && pwd -P)"
stage_root="$(python3 "$script_dir/host-settings.py" get stage_root)"
recipe_dir="${PIB_IMAGE_RECIPE_DIR:-$stage_root/recipe}"
builder="$recipe_dir/pib-build-client"
[[ -x "$builder" ]] || { echo "Prepared PIB builder is missing: $builder" >&2; exit 1; }
if [[ "$selection" != all ]]; then
  bash "$recipe_dir/pib-select-variants" --variant "$selection" >/dev/null
fi
exec bash "$builder" "$selector" "$selection" "${3:-21600}"

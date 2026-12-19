#!/usr/bin/env bash
set -Eeuo pipefail

[[ $# == 2 || $# == 3 ]] || { echo 'Usage: build-image.sh RUN_ID_OR_RELEASE_TAG VARIANT_OR_ALL [RUNTIME_SECONDS]' >&2; exit 2; }
selector=$1
selection=$2
script_dir="$(cd -- "$(dirname -- "$0")" && pwd -P)"
stage_root="$(python3 "$script_dir/host-settings.py" get stage_root)"
recipe_dir="${PIB_E2_RECIPE_DIR:-$stage_root/recipe}"
builder="$recipe_dir/pib-e2-ci-build"
[[ -x "$builder" ]] || { echo "Prepared PIB builder is missing: $builder" >&2; exit 1; }
[[ "$selection" == all || "$selection" =~ ^pib(4|5)(advanced|edu|museum)$ ]] || { echo 'Unknown PIB variant selection.' >&2; exit 2; }
exec bash "$builder" "$selector" "$selection" "${3:-21600}"

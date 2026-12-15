#!/usr/bin/env bash
set -Eeuo pipefail

die() { printf 'Release run recovery failed: %s\n' "$*" >&2; exit 1; }
[[ $# -ge 1 && $# -le 3 ]] || die 'Usage: resolve-release-recovery.sh RELEASE_TAG [RELEASES_DIR [RUNS_DIR]]'
tag=$1
[[ "$tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || die 'release tag must have the form vX.Y.Z'
repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
releases_dir=${2:-/home/pib/e2-stage/releases}
runs_dir=${3:-/home/pib/e2-stage/runs}

ready_marker="$releases_dir/$tag.run"
prepared_marker="$releases_dir/$tag.prepared.run"
if [[ -e "$ready_marker" || -L "$ready_marker" ]]; then
  exec bash "$repo_root/recipe/pib-e2-resolve-release-run" "$tag" "$releases_dir" "$runs_dir"
fi
if [[ -e "$prepared_marker" || -L "$prepared_marker" ]]; then
  exec bash "$repo_root/recipe/pib-e2-resolve-release-prepared-run" "$tag" "$releases_dir" "$runs_dir"
fi
exit 0

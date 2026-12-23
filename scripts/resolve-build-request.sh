#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  echo 'Usage: resolve-build-request.sh EVENT RELEASE_TAG INPUT_RUN_ID INPUT_VERSION VARIANT INPUT_FORK_RUN_ID' >&2
  exit 2
}
[[ $# == 6 ]] || usage

event=$1
release_tag=$2
input_run_id=$3
input_version=$4
variant=$5
input_fork_run_id=$6
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"

case "$event" in
  push|release)
    [[ "$release_tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo 'Automatic builds require a stable vX.Y.Z tag.' >&2; exit 2; }
    [[ -z "$input_run_id" && -z "$input_version" && -z "$input_fork_run_id" ]] || { echo 'Automatic builds cannot contain manual run inputs.' >&2; exit 2; }
    run_id=''
    fork_from_run_id=''
    version=$release_tag
    variant=pib4edu,pib5edu
    prepare=true
    release=true
    ;;
  workflow_dispatch)
    [[ -z "$release_tag" ]] || { echo 'Manual dispatch cannot contain a release tag.' >&2; exit 2; }
    if [[ -n "$input_fork_run_id" ]]; then
      [[ -z "$input_run_id" && -z "$input_version" ]] || { echo 'Choose fork_run_id alone, not run_id or version.' >&2; exit 2; }
      [[ "$input_fork_run_id" =~ ^[0-9]{8}T[0-9]{6}Z-v[0-9A-Za-z.-]+-[0-9]+$ ]] || { echo 'Manual fork_run_id is malformed.' >&2; exit 2; }
      run_id=''
      fork_from_run_id=$input_fork_run_id
      version=''
      prepare=false
    elif [[ -n "$input_run_id" ]]; then
      [[ -z "$input_version" ]] || { echo 'Choose run_id or version, not both.' >&2; exit 2; }
      [[ "$input_run_id" =~ ^[0-9]{8}T[0-9]{6}Z-v[0-9A-Za-z.-]+-[0-9]+$ ]] || { echo 'Manual run_id is malformed.' >&2; exit 2; }
      run_id=$input_run_id
      fork_from_run_id=''
      version=''
      prepare=false
    else
      [[ "$input_version" =~ ^v[0-9]+\.[0-9]+\.[0-9]+([.-][A-Za-z0-9.-]+)?$ ]] || { echo 'Supply a valid version when run_id is empty.' >&2; exit 2; }
      run_id=''
      fork_from_run_id=''
      version=$input_version
      prepare=true
    fi
    variant=${5:-pib4edu,pib5edu}
    release=false
    ;;
  *)
    echo "Unsupported workflow event: $event" >&2
    exit 2
    ;;
esac

if [[ "$variant" != all ]]; then
  bash "$script_dir/../recipe/pib-e2-select-variants" --variant "$variant" >/dev/null
fi

printf 'run_id=%s\nversion=%s\nvariant=%s\nprepare=%s\nrelease=%s\nfork_from_run_id=%s\n' \
  "$run_id" "$version" "$variant" "$prepare" "$release" "$fork_from_run_id"


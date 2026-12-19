#!/usr/bin/env bash
set -Eeuo pipefail

if [[ $# != 1 ]]; then
  echo "Usage: bash tests/test-portable-account-container.sh LOCAL_DEBIAN_IMAGE" >&2
  exit 2
fi
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
docker image inspect "$1" >/dev/null
docker run --rm --pull=never --network none --security-opt no-new-privileges --user 0:0 \
  --mount "type=bind,src=$root,dst=/source,readonly" \
  --entrypoint /bin/bash "$1" -c '
    set -Eeuo pipefail
    if getent passwd pib >/dev/null; then
      echo "Test image already contains a pib account" >&2
      exit 1
    fi
    groupadd buildoperators
    useradd -m -g buildoperators imagebuilder
    python3 /source/tests/test-portable-account-container.py
  '

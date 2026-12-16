#!/usr/bin/env bash
set -Eeuo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
script="$root/scripts/inspect-image-first-boot.sh"
bash -n "$script"
bash "$script" --help | grep -q -- '--ollama-url'
for args in '--lines 0' '--lines invalid' '--ollama-url http://example.com' '--unknown'; do
  read -r -a words <<<"$args"
  if bash "$script" "${words[@]}" >/dev/null 2>&1; then
    echo "Invalid arguments accepted: $args" >&2
    exit 1
  fi
done
echo 'First-boot inspection argument checks passed.'

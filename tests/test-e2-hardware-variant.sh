#!/bin/bash
set -euo pipefail

recipe_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../recipe" && pwd)"
reader="$recipe_dir/pib-e2-read-variant"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

for variant in pib4advanced pib4edu pib5advanced pib5edu pib5museum; do
  printf '%s\n' "$variant" >"$tmp/variant"
  [[ "$(bash "$reader" "$tmp/variant")" == "$variant" ]]
done

[[ "$(bash "$reader" "$tmp/missing" pib5edu)" == pib5edu ]]
printf '\n' >"$tmp/variant"
if bash "$reader" "$tmp/variant" >/dev/null 2>&1; then
  echo 'An empty variant file was accepted.' >&2
  exit 1
fi
printf 'pib5wrong\n' >"$tmp/variant"
if bash "$reader" "$tmp/variant" >/dev/null 2>&1; then
  echo 'An unsupported hardware variant was accepted.' >&2
  exit 1
fi

echo 'E2 hardware variant checks passed.'

#!/bin/bash
set -euo pipefail

research_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
recipe_dir="$research_dir/recipe"
renderer="$recipe_dir/pib-e2-render-pifile"
template="$recipe_dir/pib-blockly-e2.Pifile"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

raw="$tmp/raw image.img"
variant_file="$tmp/input/hardware-variant"
output="$tmp/generated.Pifile"

for variant in pib4advanced pib4edu pib5advanced pib5edu pib5museum; do
  bash "$renderer" "$template" "$raw" "$variant" "$variant_file" "$output" >/dev/null
  grep -qx "TO $raw" "$output"
  grep -qx 'INSTALL 644 /var/lib/pib-image-build/e2/input/authorized_keys /opt/pib-e2/authorized_keys' "$output"
  grep -qx 'INSTALL 644 /var/lib/pib-image-build/e2/input/hardware-variant /opt/pib-e2/hardware-variant' "$output"
  [[ "$(cat "$variant_file")" == "$variant" ]]
done

if bash "$renderer" "$template" "$raw" pib5invalid "$variant_file" "$output" >/dev/null 2>&1; then
  echo 'Unsupported hardware variant was accepted.' >&2
  exit 1
fi

bad_template="$tmp/incomplete.Pifile"
printf 'FROM base.img\nTO old.img\n' >"$bad_template"
if bash "$renderer" "$bad_template" "$raw" pib5edu "$variant_file" "$output" >/dev/null 2>&1; then
  echo 'Template without the current authorized_keys source was accepted.' >&2
  exit 1
fi

echo 'E2 Pifile rendering checks passed.'

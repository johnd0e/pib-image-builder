#!/bin/bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
renderer="$root/recipe/pib-render-pifile"
template="$root/recipe/pib-image.Pifile"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT

python3 - "$tmp" <<'PYFIXTURE'
import json
from pathlib import Path
import sys
root = Path(sys.argv[1])
for name in ("base.img", "payload.tar.zst", "containers.tar", "containers.json", "assets.json", "ollama.json", "plan.json", "recipe.json"):
    (root / name).touch()
lock = {
    "state": "prepared", "run_id": "20261221T120000Z-v1.2.3-123",
    "variants": ["pib4advanced", "pib4edu", "pib5advanced", "pib5edu", "pib5museum"],
    "base_os": {"image_path": "base.img"},
    "payload": {"archive_path": "payload.tar.zst"},
    "containers": {"archive_path": "containers.tar", "manifest_path": "containers.json"},
    "assets": {"manifest_path": "assets.json"}, "ollama": {"manifest_path": "ollama.json"},
    "build_plan": {"manifest_path": "plan.json"}, "recipe": {"files_manifest_path": "recipe.json"},
}
(root / "build-lock.json").write_text(json.dumps(lock))
PYFIXTURE
export PIB_IMAGE_TRUSTED_RECIPE_DIR="$root/recipe"
for variant in pib4advanced pib4edu pib5advanced pib5edu pib5museum; do
  bash "$renderer" "$template" "$tmp/build-lock.json" "$tmp/raw.img" "$variant" "$tmp/variant" "$tmp/output.Pifile" >/dev/null
  grep -Fxq "TO $tmp/raw.img" "$tmp/output.Pifile"
  grep -Fxq "INSTALL 644 $tmp/payload.tar.zst /opt/pib-image/application-payload.tar.zst" "$tmp/output.Pifile"
  grep -Fxq "FROM $tmp/base.img" "$tmp/output.Pifile"
  ! grep -Eq '@@[A-Z_]+@@' "$tmp/output.Pifile"
  [[ "$(cat "$tmp/variant")" == "$variant" ]]
done
if bash "$renderer" "$template" "$tmp/build-lock.json" "$tmp/raw.img" pib5invalid "$tmp/variant" "$tmp/output.Pifile" >/dev/null 2>&1; then
  echo 'Unsupported hardware variant was accepted.' >&2; exit 1
fi
printf 'FROM base.img\nTO old.img\n' >"$tmp/incomplete.Pifile"
if bash "$renderer" "$tmp/incomplete.Pifile" "$tmp/build-lock.json" "$tmp/raw.img" pib5edu "$tmp/variant" "$tmp/output.Pifile" >/dev/null 2>&1; then
  echo 'Incomplete template was accepted.' >&2; exit 1
fi
echo 'PIB_IMAGE_PIFILE_RENDER_PASS'

#!/usr/bin/env bash
set -Eeuo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
workflow="$root/.github/workflows/pib-image-builder.yml"
temporary="$(mktemp -d)"
trap 'rm -rf -- "$temporary"' EXIT
mkdir -p "$temporary/bin" "$temporary/manifests"
cat >"$temporary/bin/python3" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$@" >"$CALLS_FILE"
STUB
chmod +x "$temporary/bin/python3"
export PATH="$temporary/bin:$PATH" CALLS_FILE="$temporary/calls"
export PIB_RUN_ID=20261211T150000Z-v1.2.3-12345 PIB_VARIANT=pib5edu
export PIB_EXPECTED_VARIANTS=pib5edu
export MANIFEST_DIR="$temporary/manifests" PIB_RELEASE_TAG=v1.2.3
touch "$MANIFEST_DIR/pib5edu-v1.2.3.rpi-imager-manifest"
bash "$root/scripts/publish-workflow-manifest.sh"
grep -Fxq "$root/scripts/publish-release-manifest.py" "$CALLS_FILE"
grep -Fxq 'v1.2.3' "$CALLS_FILE"
grep -Fxq "$MANIFEST_DIR/pib5edu-v1.2.3.rpi-imager-manifest" "$CALLS_FILE"
rm "$CALLS_FILE"
if PIB_RELEASE_TAG=v1.2.4 bash "$root/scripts/publish-workflow-manifest.sh" >/dev/null 2>&1; then
  echo 'Mismatched tag accepted.' >&2; exit 1
fi
if PIB_VARIANT=pib5advanced bash "$root/scripts/publish-workflow-manifest.sh" >/dev/null 2>&1; then
  echo 'Missing variant manifest accepted.' >&2; exit 1
fi
if PIB_RUN_ID=invalid bash "$root/scripts/publish-workflow-manifest.sh" >/dev/null 2>&1; then
  echo 'Invalid run ID accepted.' >&2; exit 1
fi
[[ ! -e "$CALLS_FILE" ]]
PIB_VARIANT=all bash "$root/scripts/publish-workflow-manifest.sh"
grep -Fxq "$MANIFEST_DIR/pib5edu-v1.2.3.rpi-imager-manifest" "$CALLS_FILE"
touch "$MANIFEST_DIR/pib-multi-v1.2.3.rpi-imager-manifest"
if PIB_VARIANT=all bash "$root/scripts/publish-workflow-manifest.sh" >/dev/null 2>&1; then
  echo 'Ambiguous manifests accepted.' >&2; exit 1
fi
rm "$MANIFEST_DIR/pib5edu-v1.2.3.rpi-imager-manifest"
PIB_VARIANT=all bash "$root/scripts/publish-workflow-manifest.sh"
grep -Fxq "$MANIFEST_DIR/pib-multi-v1.2.3.rpi-imager-manifest" "$CALLS_FILE"

awk '/^  build:$/ { section="build" } /^  publish:$/ { section="publish" } section=="build" { print }' "$workflow" >"$temporary/build"
awk '/^  publish:$/ { section=1 } section { print }' "$workflow" >"$temporary/publish"
grep -Fq 'contents: read' "$temporary/build"
if grep -Fq 'contents: write' "$temporary/build" || grep -Fq 'PIB_RELEASE_TOKEN' "$temporary/build"; then
  echo 'Build job has publication credentials.' >&2; exit 1
fi
grep -Fq 'actions/upload-artifact@v4' "$temporary/build"
grep -Fq 'contents: write' "$temporary/publish"
grep -Fq 'actions/download-artifact@v4' "$temporary/publish"
grep -Fq 'recipe/pib-e2-select-variants' "$temporary/publish"
grep -Fq 'secrets.PIB_RELEASE_TOKEN || github.token' "$temporary/publish"
grep -Fq 'runs-on: ubuntu-latest' "$temporary/publish"
echo 'Release publication separation checks passed.'

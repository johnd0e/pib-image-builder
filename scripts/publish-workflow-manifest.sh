#!/usr/bin/env bash
set -Eeuo pipefail

: "${PIB_RUN_ID:?missing prepared run ID}"
: "${PIB_VARIANT:?missing variant}"
: "${MANIFEST_DIR:?missing manifest directory}"
: "${PIB_EXPECTED_VARIANTS:?missing expected variants}"
[[ "$PIB_RUN_ID" =~ ^[0-9]{8}T[0-9]{6}Z-v[0-9]+\.[0-9]+\.[0-9]+-[0-9]+$ ]] || {
  echo 'Invalid prepared run ID.' >&2; exit 1;
}
tag="${PIB_RUN_ID#*-}"
tag="${tag%-*}"
[[ -z "${PIB_RELEASE_TAG:-}" || "$PIB_RELEASE_TAG" == "$tag" ]] || {
  echo 'Release tag does not match the prepared run.' >&2; exit 1;
}
case "$PIB_VARIANT" in
  all) prefixes=(pib-multi pib4advanced pib4edu pib5advanced pib5edu pib5museum) ;;
  pib4advanced|pib4edu|pib5advanced|pib5edu|pib5museum) prefixes=("$PIB_VARIANT") ;;
  *,*)
    repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
    bash "$repo_root/recipe/pib-e2-select-variants" --variant "$PIB_VARIANT" >/dev/null
    prefixes=(pib-multi) ;;
  *) echo 'Invalid image variant.' >&2; exit 1 ;;
esac
manifests=()
for prefix in "${prefixes[@]}"; do
  candidate="$MANIFEST_DIR/$prefix-$tag.rpi-imager-manifest"
  if [[ -f "$candidate" && ! -L "$candidate" ]]; then manifests+=("$candidate"); fi
done
(( ${#manifests[@]} == 1 )) || { echo 'Expected exactly one matching manifest.' >&2; exit 1; }
manifest=${manifests[0]}
repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
exec python3 "$repo_root/scripts/publish-release-manifest.py" "$tag" "$manifest"

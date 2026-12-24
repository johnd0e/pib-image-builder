#!/usr/bin/env bash
set -Eeuo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
awk "/^current_stage='provision_robot_model_from_selected_backend_release'/{copy=1} /^current_stage='write_asset_manifest'/{copy=0} copy{print}" \
  "$root/recipe/pib-acquire-assets" >"$tmp/provision.sh"
[[ -s "$tmp/provision.sh" ]]
die() { echo "$*" >&2; exit 1; }
run_dir="$tmp/run"
backend="$tmp/backend"
payload_root="$run_dir/inputs/payload-root"
lock_file="$run_dir/build-lock.json"
version=v0.7.22
mkdir -p "$backend/setup/installation_scripts" "$payload_root/home/pib/app/pib-models" \
  "$payload_root/home/pib/app/data/voice/models/whisper/small" \
  "$payload_root/home/pib/app/data/voice/models/supertone/onnx"
touch "$payload_root/home/pib/app/pib-models/manifest.yaml" \
  "$payload_root/home/pib/app/data/voice/models/whisper/small/model.bin" \
  "$payload_root/home/pib/app/data/voice/models/supertone/onnx/vocoder.onnx"
for f in "$payload_root/home/pib/app/pib-models/manifest.yaml" "$payload_root/home/pib/app/data/voice/models/whisper/small/model.bin" "$payload_root/home/pib/app/data/voice/models/supertone/onnx/vocoder.onnx"; do echo fixture >"$f"; done
printf '{"variants":["pib5edu","pib5advanced","pib4edu"]}\n' >"$lock_file"
installer="$backend/setup/installation_scripts/install_robot_model.sh"
cat >"$installer" <<'INSTALLER'
#!/usr/bin/env bash
# PIB_ROBOT_MODEL_SKIP_DB
# PIB_ROBOT_MODEL_URL
NATIVE_VARIANTS="pib4edu pib5advanced pib5edu"
BUNDLE_VARIANT_ALIASES="pib4edu=pib5edu"
set -eu
if [[ -n "${TEST_FETCH_LOG:-}" ]]; then
  [[ -f "${PIB_ROBOT_MODEL_URL#file://}" ]]
  printf '%s %s\n' "$PIB_HARDWARE_VARIANT" "$PIB_ROBOT_MODEL_SHA256" >>"$TEST_INSTALL_LOG"
fi
[[ "$PIB_ROBOT_MODEL_SKIP_DB" == 1 ]]
case "$PIB_HARDWARE_VARIANT" in
  pib4edu|pib5edu|pib5advanced) dest="$PIB_ROBOT_MODEL_DIR/$PIB_HARDWARE_VARIANT" ;;
  *) dest="$PIB_ROBOT_MODEL_DIR" ;;
esac
mkdir -p "$dest"
echo '{}' >"$dest/model.json"
echo '{}' >"$dest/version.json"
INSTALLER
# shellcheck source=/dev/null
source "$tmp/provision.sh"
[[ -s "$robot_model_root/pib5edu/model.json" && -s "$robot_model_root/pib5advanced/model.json" && -s "$robot_model_root/pib4edu/model.json" ]]
[[ "${#robot_required[@]}" == 6 ]]
staging_root="$tmp/stage"
cache_root="$tmp/shared-cache"
mkdir -p "$staging_root/recipe" "$run_dir/cache"
export TEST_FETCH_LOG="$tmp/fetch.log" TEST_INSTALL_LOG="$tmp/install.log"
legacy=$(printf '1%.0s' {1..64})
edu=$(printf '2%.0s' {1..64})
advanced=$(printf '3%.0s' {1..64})
printf 'v0.14.2\n%s\npib5edu=%s\npib5advanced=%s\n' "$legacy" "$edu" "$advanced" >"$backend/robot_model_version.txt"
cat >"$staging_root/recipe/pib_download_cache.py" <<'PYTHON'
import os, pathlib, sys
_, flag, root, command, url, sha, destination = sys.argv
assert flag == '--root' and command == 'fetch'
with open(os.environ['TEST_FETCH_LOG'], 'a', encoding='utf-8') as log:
    print(url, sha, file=log)
pathlib.Path(destination).write_bytes(b'fixture')
PYTHON
source "$tmp/provision.sh"
grep -Fxq "https://github.com/pib-rocks/pib-3d/releases/download/v0.14.2/robot-model-v0.14.2-pib5edu.zip $edu" "$TEST_FETCH_LOG"
grep -Fxq "https://github.com/pib-rocks/pib-3d/releases/download/v0.14.2/robot-model-v0.14.2-pib5advanced.zip $advanced" "$TEST_FETCH_LOG"
grep -Fxq "https://github.com/pib-rocks/pib-3d/releases/download/v0.14.2/robot-model-v0.14.2-pib5edu.zip $edu" "$TEST_FETCH_LOG"
grep -Fxq "pib5edu $edu" "$TEST_INSTALL_LOG"
grep -Fxq "pib5advanced $advanced" "$TEST_INSTALL_LOG"
grep -Fxq "pib4edu $edu" "$TEST_INSTALL_LOG"
echo 'PIB_IMAGE_VARIANT_ROBOT_MODELS=PASS'

#!/usr/bin/env bash
set -Eeuo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
awk "/^current_stage='provision_robot_model_from_selected_backend_release'/{copy=1} /^current_stage='write_asset_manifest'/{copy=0} copy{print}" \
  "$root/recipe/pib-e2-acquire-assets" >"$tmp/provision.sh"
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
set -eu
[[ "$PIB_ROBOT_MODEL_SKIP_DB" == 1 ]]
case "$PIB_HARDWARE_VARIANT" in
  pib5edu|pib5advanced) dest="$PIB_ROBOT_MODEL_DIR/$PIB_HARDWARE_VARIANT" ;;
  *) dest="$PIB_ROBOT_MODEL_DIR" ;;
esac
mkdir -p "$dest"
echo '{}' >"$dest/model.json"
echo '{}' >"$dest/version.json"
INSTALLER
# shellcheck source=/dev/null
source "$tmp/provision.sh"
[[ -s "$robot_model_root/pib5edu/model.json" && -s "$robot_model_root/pib5advanced/model.json" && -s "$robot_model_root/model.json" ]]
[[ "${#robot_required[@]}" == 6 ]]
echo 'E2_VARIANT_ROBOT_MODELS=PASS'

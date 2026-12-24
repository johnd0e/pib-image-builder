#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat <<'EOF'
Usage: sudo bash scripts/bootstrap-pib-image-builder.sh --expected-root-partuuid ID \
  --authorized-keys FILE [--user NAME] [--stage-root PATH] [--cache-root PATH] [--data-root PATH] [--http-state-root PATH] \
  --stage-device /dev/DEVICE --cache-device /dev/DEVICE --data-device /dev/DEVICE [--http-device /dev/DEVICE]
  [--cache-max-age-days N] [--cache-max-size-bytes N] [--cache-target-free-bytes N]
  [--cache-partial-age-days N]

The build account defaults to the sudo caller. Paths must be absolute and use
simple Linux path characters. The authorized keys file is copied into images.
EOF
}
die() { echo "PIB host bootstrap refused: $*" >&2; exit 1; }
[[ "$EUID" -eq 0 ]] || die 'run through sudo on the target Linux host'
user='' stage='' cache='' data='' http_state='' keys='' partuuid=''
stage_device='' cache_device='' data_device='' http_device=''
policy=()
while (($#)); do
  case "$1" in
    --cache-max-age-days|--cache-max-size-bytes|--cache-target-free-bytes|--cache-partial-age-days)
      (($# >= 2)) || { usage >&2; exit 2; }
      policy+=("$1" "$2"); shift 2 ;;
    --user|--stage-root|--cache-root|--data-root|--http-state-root|--stage-device|--cache-device|--data-device|--http-device|--authorized-keys|--expected-root-partuuid)
      (($# >= 2)) || { usage >&2; exit 2; }
      case "$1" in
        --user) user=$2 ;;
        --stage-root) stage=$2 ;;
        --cache-root) cache=$2 ;;
        --data-root) data=$2 ;;
        --http-state-root) http_state=$2 ;;
        --stage-device) stage_device=$2 ;;
        --cache-device) cache_device=$2 ;;
        --data-device) data_device=$2 ;;
        --http-device) http_device=$2 ;;
        --authorized-keys) keys=$2 ;;
        --expected-root-partuuid) partuuid=$2 ;;
      esac
      shift 2 ;;
    --help|-h) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
  esac
done
[[ "$partuuid" =~ ^[[:xdigit:]]{4,}-[[:xdigit:]-]+$ ]] || die 'explicit root PARTUUID required'
[[ "$(uname -m)" == aarch64 ]] || die "expected ARM64 Linux, got $(uname -m)"
[[ -n "$keys" ]] || die 'provide the image public keys with --authorized-keys'
project="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
temporary="$(mktemp -d)"
selector_tmp=''
cleanup() {
  [[ -z "$selector_tmp" ]] || rm -f -- "$selector_tmp"
  rm -rf -- "$temporary"
}
trap cleanup EXIT
python3 "$project/scripts/host-settings.py" preflight --user "$user" --stage "$stage" \
  --cache "$cache" --data "$data" --http-state "$http_state" --keys "$keys" --partuuid "$partuuid" \
  --stage-device "$stage_device" --cache-device "$cache_device" --data-device "$data_device" --http-device "$http_device" "${policy[@]}"
python3 "$project/scripts/host-settings.py" resolve --user "$user" --stage "$stage" \
  --cache "$cache" --data "$data" --http-state "$http_state" --keys "$keys" --partuuid "$partuuid" \
  --stage-device "$stage_device" --cache-device "$cache_device" --data-device "$data_device" --http-device "$http_device" "${policy[@]}" >"$temporary/host.json"

if [[ -e /run/lock/pib-build-e2-image.lock && ! -e /run/lock/pib-image-build.lock ]]; then
  die 'legacy build lock detected; follow the host cutover plan'
fi
config_dir=/etc/pib-image-builder
config="$config_dir/host.json"
[[ ! -L "$config_dir" && ! -L "$config" ]] || die 'unsafe settings path'
install -d -o root -g root -m 0755 "$config_dir"
if [[ -e "$config" ]]; then
  [[ "$(stat -c '%U:%G:%a' "$config")" == root:root:644 ]] || die 'unsafe installed settings'
  cmp -s "$temporary/host.json" "$config" || die 'existing settings differ; preserve them and use the documented migration procedure'
else
  install -o root -g root -m 0644 "$temporary/host.json" "$config"
fi

mkdir -p "$temporary/tree/scripts" "$temporary/tree/recipe"
python3 "$project/scripts/host-settings.py" render-tree "$project/recipe" "$temporary/tree/recipe"
python3 "$project/scripts/host-settings.py" render-file \
  "$project/scripts/bootstrap-pib-host-install.sh" "$temporary/tree/scripts/bootstrap-pib-host-install.sh"
python3 "$project/scripts/host-settings.py" render-file \
  "$project/scripts/cleanup-failed-build-raw.sh" "$temporary/tree/scripts/cleanup-failed-build-raw.sh"
install -d -o root -g root -m 0755 /usr/local/libexec
# The privileged controller reads only the root-owned, validated settings helper.
python3 -c 'import sys; p=sys.argv[1]; compile(open(p, encoding="utf-8").read(), p, "exec")' "$project/scripts/host-settings.py"
settings_source="$project/scripts/host-settings.py"
settings_target=/usr/local/libexec/pib-host-settings
[[ -d /usr/local/libexec && ! -L /usr/local/libexec && "$(stat -c '%U:%G:%a' /usr/local/libexec)" == root:root:755 ]] || { echo 'Unsafe settings directory.' >&2; exit 1; }
if [[ -e "$settings_target" || -L "$settings_target" ]]; then
  [[ -f "$settings_target" && ! -L "$settings_target" && "$(stat -c '%U:%G:%a' "$settings_target")" == root:root:755 ]] || { echo 'Unsafe settings helper.' >&2; exit 1; }
fi
settings_tmp="$(mktemp /usr/local/libexec/.pib-host-settings.XXXXXX)"
install -o root -g root -m 0755 "$settings_source" "$settings_tmp"
cmp -s "$settings_source" "$settings_tmp" || { rm -f -- "$settings_tmp"; exit 1; }
mv -fT -- "$settings_tmp" "$settings_target"
selector=/usr/local/libexec/pib-trusted-recipe
[[ ! -L "$selector" ]] || die 'unsafe selector path'
if [[ -e "$selector" ]]; then
  [[ -f "$selector" && "$(stat -c '%U:%G:%a' "$selector")" == root:root:755 ]] || die 'unsafe installed selector'
fi
python3 -c 'import sys; p=sys.argv[1]; compile(open(p, encoding="utf-8").read(), p, "exec")' "$project/scripts/install-trusted-recipe.py"
selector_tmp="$(mktemp /usr/local/libexec/.pib-trusted-recipe.XXXXXX)"
install -o root -g root -m 0755 "$project/scripts/install-trusted-recipe.py" "$selector_tmp"
cmp -s -- "$project/scripts/install-trusted-recipe.py" "$selector_tmp" || die 'selector copy changed'
mv -fT -- "$selector_tmp" "$selector"
selector_tmp=''
"$selector" install "$temporary/tree/recipe" >/dev/null
bash "$temporary/tree/scripts/bootstrap-pib-host-install.sh" --expected-root-partuuid "$partuuid"
echo 'PIB_PORTABLE_BOOTSTRAP=PASS'

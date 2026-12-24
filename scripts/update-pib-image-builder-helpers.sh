#!/usr/bin/env bash
set -Eeuo pipefail
[[ "$EUID" -eq 0 ]] || { echo 'Run through sudo.' >&2; exit 1; }
project="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
usage() { echo 'Usage: sudo bash scripts/update-pib-image-builder-helpers.sh --expected-root-partuuid ID [--lock-only]' >&2; }
expected='' lock_only=false
while (($#)); do
  case "$1" in
    --expected-root-partuuid)
      (($# >= 2)) || { usage; exit 2; }
      expected=$2; shift 2 ;;
    --lock-only) lock_only=true; shift ;;
    --help|-h) usage; exit 0 ;;
    *) usage; exit 2 ;;
  esac
done
[[ "$expected" =~ ^[[:xdigit:]]{4,}-[[:xdigit:]-]+$ ]] || { usage; exit 2; }
settings="$project/scripts/host-settings.py"
device="$(python3 "$settings" get root_device)"
recorded="$(python3 "$settings" get root_partuuid)"
[[ "$(findmnt -nro SOURCE /)" == "$device" && "$expected" == "$recorded" ]] \
  || { echo 'Host identity does not match the requested update.' >&2; exit 1; }
[[ "$(lsblk -nro PARTUUID "$device" | head -n 1)" == "$expected" ]] \
  || { echo 'Root PARTUUID does not match.' >&2; exit 1; }
python3 "$settings" check-storage
temporary="$(mktemp -d)"
selector_tmp=''
cleanup() {
  [[ -z "$selector_tmp" ]] || rm -f -- "$selector_tmp"
  rm -rf -- "$temporary"
}
trap cleanup EXIT
mkdir -p "$temporary/tree/scripts" "$temporary/tree/recipe"
python3 "$project/scripts/host-settings.py" render-tree "$project/recipe" "$temporary/tree/recipe"
python3 "$project/scripts/host-settings.py" render-file \
  "$project/scripts/update-pib-host-helpers-install.sh" "$temporary/tree/scripts/update-pib-host-helpers-install.sh"
python3 "$project/scripts/host-settings.py" render-file \
  "$project/scripts/cleanup-failed-build-raw.sh" "$temporary/tree/scripts/cleanup-failed-build-raw.sh"
# Refuse a legacy host before changing any installed helper. Cutover drains
# the old lock and creates the new one under the separate procedure.
build_lock=/run/lock/pib-image-build.lock
[[ -f "$build_lock" && ! -L "$build_lock" ]] || { echo 'New build lock is missing; follow the host cutover plan.' >&2; exit 1; }
exec 8<>"$build_lock"
flock -w 600 8 || { echo 'Build is active; helper refresh timed out.' >&2; exit 1; }
[[ "$(stat -Lc '%d:%i' /proc/$$/fd/8)" == "$(stat -c '%d:%i' "$build_lock")" ]] || { echo 'Build lock changed.' >&2; exit 1; }
if [[ "$lock_only" != true ]]; then
  # Refuse customized units before changing any installed helper or snapshot.
  installed_unit=/etc/systemd/system/pib-image-http.service
  pending=/etc/systemd/system/.pib-image-http-enable-pending
  if [[ -e "$pending" || -L "$pending" ]]; then
    [[ -f "$pending" && ! -L "$pending" && "$(stat -c '%U:%G:%a' "$pending")" == root:root:600 ]] \
      || { echo 'Unsafe HTTP activation marker.' >&2; exit 1; }
  fi
  if [[ -e "$installed_unit" || -L "$installed_unit" ]]; then
    [[ -f "$installed_unit" && ! -L "$installed_unit" && "$(stat -c '%U:%G' "$installed_unit")" == root:root ]] \
      && cmp -s "$temporary/tree/recipe/pib-image-http.service" "$installed_unit" \
      || { echo 'Installed HTTP unit differs; preserve and review its settings before cutover.' >&2; exit 1; }
    if [[ ! -e "$pending" ]]; then
      [[ "$(systemctl is-enabled pib-image-http.service)" == enabled ]] \
        || { echo 'HTTP unit must be enabled for reboot; review enablement before refresh.' >&2; exit 1; }
    fi
  fi
  python3 "$project/scripts/host-settings.py" http-candidate-port "$temporary/tree/recipe/pib-image-http.service" >/dev/null \
    || { echo 'HTTP service configuration requires review before refresh.' >&2; exit 1; }
  visudo -c -f "$temporary/tree/recipe/pib-build-control.sudoers"
  systemd-analyze verify "$temporary/tree/recipe/pib-image-http.service"
  settings_source="$project/scripts/host-settings.py"
  python3 -c 'import sys; p=sys.argv[1]; compile(open(p, encoding="utf-8").read(), p, "exec")' "$settings_source"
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
  source="$project/scripts/install-trusted-recipe.py"
  [[ -f "$source" && ! -L "$source" ]] || { echo 'Unsafe selector source.' >&2; exit 1; }
  [[ -d /usr/local/libexec && ! -L /usr/local/libexec && "$(stat -c '%U:%G:%a' /usr/local/libexec)" == root:root:755 ]] \
    || { echo 'Unsafe selector installation directory.' >&2; exit 1; }
  if [[ -e "$selector" || -L "$selector" ]]; then
    [[ -f "$selector" && ! -L "$selector" && "$(stat -c '%U:%G:%a' "$selector")" == root:root:755 ]] \
      || { echo 'Unsafe installed selector.' >&2; exit 1; }
  fi
  python3 -c 'import sys; p=sys.argv[1]; compile(open(p, encoding="utf-8").read(), p, "exec")' "$source"
  selector_tmp="$(mktemp /usr/local/libexec/.pib-trusted-recipe.XXXXXX)"
  install -o root -g root -m 0755 "$source" "$selector_tmp"
  cmp -s -- "$source" "$selector_tmp" || { echo 'Selector copy changed.' >&2; exit 1; }
  mv -fT -- "$selector_tmp" "$selector"
  selector_tmp=''
  "$selector" install "$temporary/tree/recipe" >/dev/null
fi
export PIB_HOST_REFRESH_LOCK_FD=8
if [[ "$lock_only" == true ]]; then
  bash "$temporary/tree/scripts/update-pib-host-helpers-install.sh" --expected-root-partuuid "$expected" --lock-only
else
  bash "$temporary/tree/scripts/update-pib-host-helpers-install.sh" --expected-root-partuuid "$expected"
fi

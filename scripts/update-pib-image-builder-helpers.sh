#!/usr/bin/env bash
set -Eeuo pipefail
die() { printf 'PIB host-helper update refused: %s\n' "$*" >&2; exit 1; }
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
[[ "$(uname -m)" == aarch64 ]] || die 'expected ARM64 Linux'
[[ "$(tr -d '[:space:]' </etc/pib-image-builder/root-partuuid)" == "$expected" ]] || die 'recorded root PARTUUID mismatch'
group="$(python3 "$settings" get group)"
if [[ "$lock_only" != true ]]; then python3 "$settings" check-storage; fi
work_dir="$(mktemp -d)"
temporary="$work_dir"
selector_tmp=''
cleanup() {
  [[ -z "$selector_tmp" ]] || rm -f -- "$selector_tmp"
  [[ -z "${temporary_file:-}" ]] || rm -f -- "$temporary_file"
  rm -rf -- "$work_dir"
}
trap cleanup EXIT
mkdir -p "$temporary/tree/scripts" "$temporary/tree/recipe"
if [[ "$lock_only" == true ]]; then
  python3 "$settings" render-file "$project/recipe/pib-image-build-lock.conf" "$temporary/tree/recipe/pib-image-build-lock.conf"
else
  python3 "$settings" render-tree "$project/recipe" "$temporary/tree/recipe"
  python3 "$settings" render-file "$project/scripts/cleanup-failed-build-raw.sh" "$temporary/tree/scripts/cleanup-failed-build-raw.sh"
fi
# Refuse a legacy host before changing any installed helper. Cutover drains
# the old lock and creates the new one under the separate procedure.
build_lock=/run/lock/pib-image-build.lock
[[ -f "$build_lock" && ! -L "$build_lock" ]] || { echo 'New build lock is missing; follow the host cutover plan.' >&2; exit 1; }
exec 8<>"$build_lock"
flock -w 600 8 || { echo 'Build is active; helper refresh timed out.' >&2; exit 1; }
lock_identity="$(stat -Lc '%d:%i' /proc/$$/fd/8)"
[[ "$lock_identity" == "$(stat -c '%d:%i' "$build_lock")" ]] || die 'Build lock changed.'
build_lock_file="$build_lock"
repo_root="$temporary/tree"
declare -A helpers=(
  [pib-build-control]="$repo_root/recipe/pib-build-control"
  [pib-validate-build-lock]="$repo_root/recipe/pib-validate-build-lock"
  [pib-check-builder]="$repo_root/recipe/pib-check-builder"
  [pib-cleanup-failed-build-raw]="$repo_root/scripts/cleanup-failed-build-raw.sh"
)
readonly lock_rule_source="$repo_root/recipe/pib-image-build-lock.conf"
readonly lock_rule_target='/etc/tmpfiles.d/pib-image-build-lock.conf'
getent group "$group" >/dev/null || die "build group is missing: $group"
temporary_file=''

if [[ "$lock_only" != true ]]; then
for name in "${!helpers[@]}"; do
  source=${helpers[$name]}
  destination="/usr/local/sbin/$name"
  [[ -f "$source" && ! -L "$source" && -r "$source" ]] || die "source helper is missing or unsafe: $source"
  bash -n "$source" || die "shell syntax check failed: $source"
  if [[ -e "$destination" ]]; then
    [[ -f "$destination" && ! -L "$destination" ]] || die "installed helper is not a regular file: $destination"
    [[ "$(stat -c '%U:%G:%a' "$destination")" == root:root:755 ]] || die "installed helper ownership or mode is unsafe: $destination"
  fi
done
fi
[[ -f "$lock_rule_source" && ! -L "$lock_rule_source" && -r "$lock_rule_source" ]] \
  || die "shared build-lock tmpfiles rule is missing or unsafe: $lock_rule_source"
if [[ -e "$lock_rule_target" || -L "$lock_rule_target" ]]; then
  [[ -f "$lock_rule_target" && ! -L "$lock_rule_target" ]] || die "installed tmpfiles rule is not a regular file: $lock_rule_target"
fi
if [[ "$lock_only" != true ]]; then
  sudoers_target=/etc/sudoers.d/pib-build-control
  if [[ -e "$sudoers_target" || -L "$sudoers_target" ]]; then
    [[ -f "$sudoers_target" && ! -L "$sudoers_target" && "$(stat -c '%U:%G' "$sudoers_target")" == root:root ]] \
      || die "unsafe destination: $sudoers_target"
  fi
fi
if [[ "$lock_only" != true ]]; then
  visudo -c -f "$temporary/tree/recipe/pib-build-control.sudoers"
  settings_source="$project/scripts/host-settings.py"
  python3 -c 'import sys; p=sys.argv[1]; compile(open(p, encoding="utf-8").read(), p, "exec")' "$settings_source"
  settings_target=/usr/local/libexec/pib-host-settings
  [[ -d /usr/local/libexec && ! -L /usr/local/libexec && "$(stat -c '%U:%G:%a' /usr/local/libexec)" == root:root:755 ]] || { echo 'Unsafe settings directory.' >&2; exit 1; }
  if [[ -e "$settings_target" || -L "$settings_target" ]]; then
    [[ -f "$settings_target" && ! -L "$settings_target" && "$(stat -c '%U:%G:%a' "$settings_target")" == root:root:755 ]] || { echo 'Unsafe settings helper.' >&2; exit 1; }
  fi
  selector=/usr/local/libexec/pib-trusted-recipe
  source="$project/scripts/install-trusted-recipe.py"
  [[ -f "$source" && ! -L "$source" ]] || die 'Unsafe selector source.'
  if [[ -e "$selector" || -L "$selector" ]]; then
    [[ -f "$selector" && ! -L "$selector" && "$(stat -c '%U:%G:%a' "$selector")" == root:root:755 ]] \
      || die 'Unsafe installed selector.'
  fi
  python3 -c 'import sys; p=sys.argv[1]; compile(open(p, encoding="utf-8").read(), p, "exec")' "$source"
  settings_tmp="$(mktemp /usr/local/libexec/.pib-host-settings.XXXXXX)"
  install -o root -g root -m 0755 "$settings_source" "$settings_tmp"
  cmp -s "$settings_source" "$settings_tmp" || { rm -f -- "$settings_tmp"; exit 1; }
  mv -fT -- "$settings_tmp" "$settings_target"
  selector_tmp="$(mktemp /usr/local/libexec/.pib-trusted-recipe.XXXXXX)"
  install -o root -g root -m 0755 "$source" "$selector_tmp"
  cmp -s -- "$source" "$selector_tmp" || { echo 'Selector copy changed.' >&2; exit 1; }
  mv -fT -- "$selector_tmp" "$selector"
  selector_tmp=''
  "$selector" install "$temporary/tree/recipe" >/dev/null
fi
if [[ "$lock_only" != true ]]; then
for name in "${!helpers[@]}"; do
  source=${helpers[$name]}
  destination="/usr/local/sbin/$name"
  temporary_file="$(mktemp "/usr/local/sbin/.${name}.XXXXXX")"
  install -o root -g root -m 0755 "$source" "$temporary_file"
  if ! cmp -s "$source" "$temporary_file"; then die "staged helper does not match source: $name"; fi
  bash -n "$temporary_file"
  mv -f -- "$temporary_file" "$destination"
  temporary_file=''
  printf 'HOST_HELPER_UPDATED name=%s sha256=%s\n' "$name" "$(sha256sum "$destination" | awk '{print $1}')"
done
fi
if [[ "$lock_only" != true ]]; then
  sudoers_source="$repo_root/recipe/pib-build-control.sudoers"
  visudo -c -f "$sudoers_source"
  install_checked_file() {
    local source=$1 destination=$2 mode=$3 staged
    [[ -f "$source" && ! -L "$source" ]] || die "unsafe source: $source"
    if [[ -e "$destination" || -L "$destination" ]]; then
      [[ -f "$destination" && ! -L "$destination" && "$(stat -c '%U:%G' "$destination")" == root:root ]] || die "unsafe destination: $destination"
      if cmp -s "$source" "$destination"; then return 0; fi
    fi
    staged="$(mktemp "${destination}.XXXXXX")"
    install -o root -g root -m "$mode" "$source" "$staged"
    mv -fT -- "$staged" "$destination"
  }
  install_checked_file "$sudoers_source" /etc/sudoers.d/pib-build-control 0440
  visudo -c -f /etc/sudoers.d/pib-build-control

fi
temporary_file="$(mktemp '/etc/tmpfiles.d/.pib-build-lock.XXXXXX')"
install -o root -g root -m 0644 "$lock_rule_source" "$temporary_file"
cmp -s "$lock_rule_source" "$temporary_file" || die 'staged lock rule does not match source'
mv -f -- "$temporary_file" "$lock_rule_target"
temporary_file=''
systemd-tmpfiles --create "$lock_rule_target"
[[ -f "$build_lock_file" && ! -L "$build_lock_file" ]] || die 'systemd-tmpfiles did not create the shared build lock'
[[ "$(stat -c '%d:%i' "$build_lock_file")" == "$lock_identity" ]] \
  || die 'shared image-build lock inode changed during update'
chown "root:$group" "$build_lock_file"
chmod 0660 "$build_lock_file"
[[ "$(stat -c '%U:%G:%a' "$build_lock_file")" == "root:$group:660" ]] || die 'shared build lock has unexpected ownership or mode'
printf 'HOST_HELPER_UPDATED name=pib-image-build-lock.conf sha256=%s\n' "$(sha256sum "$lock_rule_target" | awk '{print $1}')"
printf 'PIB_HOST_HELPERS_UPDATE=PASS root=%s partuuid=%s\n' "$device" "$expected"

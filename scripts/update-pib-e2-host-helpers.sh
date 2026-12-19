#!/usr/bin/env bash
set -Eeuo pipefail
[[ "$EUID" -eq 0 ]] || { echo 'Run through sudo.' >&2; exit 1; }
project="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
usage() { echo 'Usage: sudo bash scripts/update-pib-e2-host-helpers.sh --expected-root-partuuid ID [--lock-only]' >&2; }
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
  "$project/scripts/update-pib-e2-host-helpers-install.sh" "$temporary/tree/scripts/update-pib-e2-host-helpers.sh"
python3 "$project/scripts/host-settings.py" render-file \
  "$project/scripts/cleanup-failed-build-raw.sh" "$temporary/tree/scripts/cleanup-failed-build-raw.sh"
if [[ "$lock_only" != true ]]; then
  selector=/usr/local/libexec/pib-e2-trusted-recipe
  source="$project/scripts/install-trusted-recipe.py"
  [[ -f "$source" && ! -L "$source" ]] || { echo 'Unsafe selector source.' >&2; exit 1; }
  [[ -d /usr/local/libexec && ! -L /usr/local/libexec && "$(stat -c '%U:%G:%a' /usr/local/libexec)" == root:root:755 ]] \
    || { echo 'Unsafe selector installation directory.' >&2; exit 1; }
  if [[ -e "$selector" || -L "$selector" ]]; then
    [[ -f "$selector" && ! -L "$selector" && "$(stat -c '%U:%G:%a' "$selector")" == root:root:755 ]] \
      || { echo 'Unsafe installed selector.' >&2; exit 1; }
  fi
  python3 -c 'import sys; p=sys.argv[1]; compile(open(p, encoding="utf-8").read(), p, "exec")' "$source"
  selector_tmp="$(mktemp /usr/local/libexec/.pib-e2-trusted-recipe.XXXXXX)"
  install -o root -g root -m 0755 "$source" "$selector_tmp"
  cmp -s -- "$source" "$selector_tmp" || { echo 'Selector copy changed.' >&2; exit 1; }
  mv -fT -- "$selector_tmp" "$selector"
  selector_tmp=''
  "$selector" install "$temporary/tree/recipe" >/dev/null
fi
if [[ "$lock_only" == true ]]; then
  bash "$temporary/tree/scripts/update-pib-e2-host-helpers.sh" --expected-root-partuuid "$expected" --lock-only
else
  bash "$temporary/tree/scripts/update-pib-e2-host-helpers.sh" --expected-root-partuuid "$expected"
fi

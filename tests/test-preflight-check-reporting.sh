#!/usr/bin/env bash
set -euo pipefail

repo_root="$PWD"
preflight="$repo_root/recipe/pib-image-preflight"
[[ -f "$preflight" ]] || {
  echo 'Run this check from the repository root.' >&2
  exit 2
}

temporary="$(mktemp -d)"
trap 'rm -rf -- "$temporary"' EXIT
# The normal image path must initialize the size used in the PASS record.
sed '/^work=/,$d' "$preflight" >"$temporary/arguments.sh"
grep '^if (( ! cow )); then image_bytes=' "$preflight" >>"$temporary/arguments.sh"
printf 'image' >"$temporary/image.img"
printf 'key' >"$temporary/keys"
size="$(bash -c 'set -u; source "$1" "$2" pib5edu "$3"; printf "%s" "$image_bytes"' \
  _ "$temporary/arguments.sh" "$temporary/image.img" "$temporary/keys")"
[[ "$size" == 5 ]] || { echo 'Normal preflight image size was not initialized.' >&2; exit 1; }
awk '/^check_preflight\(\) \{$/ { copy = 1 } copy { print } copy && /^\}$/ { exit }' "$preflight" >"$temporary/check-function.sh"
[[ -s "$temporary/check-function.sh" ]] || { echo 'Could not extract check_preflight.' >&2; exit 1; }
# shellcheck source=/dev/null
source "$temporary/check-function.sh"

pass_output="$(check_preflight test_condition_passes true)"
[[ "$pass_output" == 'PREFLIGHT_CHECK name=test_condition_passes result=PASS' ]]

if check_preflight test_condition_fails false >"$temporary/fail.stdout" 2>"$temporary/fail.stderr"; then
  echo 'A failed preflight condition returned success.' >&2
  exit 1
fi
grep -Fqx 'PREFLIGHT_CHECK name=test_condition_fails result=FAIL' "$temporary/fail.stderr"

network_checks="$(sed -n '/^begin_stage network_configuration$/,/^begin_stage resize_configuration$/p' "$preflight" | grep -c '^check_preflight ')"
[[ "$network_checks" -eq 19 ]] || {
  printf 'Expected 19 named network-configuration checks, got %s.\n' "$network_checks" >&2
  exit 1
}
names="$(sed -n '/^begin_stage network_configuration$/,/^begin_stage resize_configuration$/p' "$preflight" | sed -n 's/^check_preflight \([a-z0-9_]*\) .*/\1/p')"
unique_names="$(printf '%s\n' "$names" | sort -u | wc -l)"
[[ "$unique_names" -eq "$network_checks" ]] || { echo 'Network preflight check names must be unique.' >&2; exit 1; }
grep -Fqx "After=local-fs.target cloud-final.service docker.service docker_cleaner.service pib-wifi-radio-first-boot.service" "$repo_root/recipe/pib-first-boot.service"
grep -Fqx "Wants=docker.service docker_cleaner.service pib-wifi-radio-first-boot.service" "$repo_root/recipe/pib-first-boot.service"
echo 'E2 preflight check reporting tests passed.'

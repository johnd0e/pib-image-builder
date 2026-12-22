#!/usr/bin/env bash
set -Eeuo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
temporary="$(mktemp -d)"
trap 'rm -rf -- "$temporary"' EXIT
awk '/^check_runner_health\(\) \{$/ { copy = 1 } copy { print } copy && /^\}$/ { exit }' \
  "$repo_root/scripts/check-build-host.sh" >"$temporary/function.sh"
[[ -s "$temporary/function.sh" ]]
# shellcheck source=/dev/null
source "$temporary/function.sh"

sudo() {
  printf '%-32s %s\n' 'Free NVMe space (100 GiB)' "FAIL:$free_bytes"
  printf 'RUNNER_CHECK=FAIL failures=%s\n' "$failures"
  return 1
}
free_bytes=$((87 * 1073741824))
failures=1
min_free_gib=100
if check_runner_health >/dev/null; then echo 'Default threshold unexpectedly passed.' >&2; exit 1; fi
min_free_gib=80
check_runner_health | grep -q 'HOST_CAPACITY_OVERRIDE=PASS'
min_free_gib=88
if check_runner_health >/dev/null; then echo 'Insufficient space unexpectedly passed.' >&2; exit 1; fi
min_free_gib=80
failures=2
if check_runner_health >/dev/null; then echo 'Unrelated failure was waived.' >&2; exit 1; fi
echo 'E2 capacity override tests passed.'

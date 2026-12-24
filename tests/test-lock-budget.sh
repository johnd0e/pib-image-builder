#!/usr/bin/env bash
set -Eeuo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
source "$root/recipe/pib-lock-budget"
fixture="$(mktemp -d)"
trap 'rm -rf -- "$fixture"' EXIT
touch "$fixture/stage" "$fixture/build"
printf '1000\n' >"$fixture/clock"
pib_image_now() { cat "$fixture/clock"; }
pib_image_sleep() {
  local now
  now="$(cat "$fixture/clock")"
  printf '%s\n' "$((now + $1))" >"$fixture/clock"
  if (( now + $1 >= 1650 )); then flock -u 6; fi
}
exec 6<>"$fixture/build" 8<"$fixture/stage" 9<>"$fixture/build"
flock -x 6
pib_image_wait_lock 8 shared recipe-staging 2000 >"$fixture/events"
pib_image_wait_lock 9 exclusive image-build 2000 >>"$fixture/events"
[[ "$(cat "$fixture/clock")" == 1650 ]]
grep -q 'PIB_IMAGE_LOCK_WAIT name=image-build' "$fixture/events"
flock -u 9
flock -u 8
# Expiry is checked even when the lock is free.
rc=0
pib_image_wait_lock 9 exclusive image-build 1650 >"$fixture/out" 2>&1 || rc=$?
[[ "$rc" == 75 ]]
flock -n -x 9
flock -u 9
# Expiry while contending must not acquire the lock.
flock -x 6
printf '1000\n' >"$fixture/clock"
rc=0
pib_image_wait_lock 9 exclusive image-build 1010 >"$fixture/out" 2>&1 || rc=$?
[[ "$rc" == 75 ]]
flock -u 6
flock -n -x 9
flock -u 9
printf '1000\n' >"$fixture/clock"
export PIB_IMAGE_JOB_DEADLINE_EPOCH=1010
[[ "$(pib_image_deadline)" == 1010 ]]
export PIB_IMAGE_JOB_DEADLINE_EPOCH=invalid
rc=0
pib_image_deadline >"$fixture/out" 2>&1 || rc=$?
[[ "$rc" == 2 ]]
export PIB_IMAGE_JOB_DEADLINE_EPOCH=999
rc=0
pib_image_deadline >"$fixture/out" 2>&1 || rc=$?
[[ "$rc" == 75 ]]
echo 'PIB_IMAGE_LOCK_BUDGET=PASS'

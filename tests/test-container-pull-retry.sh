#!/usr/bin/env bash
set -Eeuo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
function_text="$(sed -n '/^pull_image_with_retry() {/,/^}/p' "$root/recipe/pib-e2-acquire-containers")"
[[ -n "$function_text" ]]
source /dev/stdin <<< "$function_text"
calls=0
delays=
fail_until=2
docker() {
  calls=$((calls + 1))
  (( calls > fail_until ))
}
sleep() { delays="$delays $1"; }
pull_image_with_retry example/image:tag
[[ "$calls" == 3 && "$delays" == ' 15 30' ]]
calls=0
delays=
fail_until=9
if pull_image_with_retry example/image:tag; then
  echo 'Expected final pull failure' >&2
  exit 1
fi
[[ "$calls" == 4 && "$delays" == ' 15 30 60' ]]
echo 'CONTAINER_PULL_RETRY=PASS'

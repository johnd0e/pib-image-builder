#!/usr/bin/env bash
set -Eeuo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT

# Run the account configuration with isolated account-database stand-ins.
awk '/^if ! getent group pib/ {copy=1} copy {print} /^\/usr\/sbin\/usermod --gid pib pib$/ {exit}' \
  "$root/recipe/pib-e2-configure-base" | sed 's@/usr/sbin/@@g' >"$tmp/block"
grep -q '^usermod --gid pib pib$' "$tmp/block"

getent() {
  case "$1:$2" in
    group:pib) [[ -f "$tmp/group" ]] && echo 'pib:x:1001:' ;;
    passwd:pib) [[ "$(cat "$tmp/user")" == pib ]] && echo 'pib:x:1000:1000::/home/pib:/bin/bash' ;;
    passwd:1000) [[ "$(cat "$tmp/user")" == pi ]] && echo 'pi:x:1000:1000::/nonexistent-pib-fixture:/bin/bash' ;;
    *) return 1 ;;
  esac
}
id() { [[ "$1" == -u && "$2" == pib ]] && echo 1000; }
groupadd() { [[ "$1" == pib ]] && [[ ! -e "$tmp/group" ]] && touch "$tmp/group"; }
usermod() {
  case "$1" in
    --login) [[ "$2" == pib ]] && echo pib >"$tmp/user" ;;
    --gid) [[ "$2" == pib && "$3" == pib && -e "$tmp/group" ]] && echo pib >"$tmp/primary" ;;
    *) return 1 ;;
  esac
}
adduser() {
  [[ "$1" == --ingroup && "$2" == pib && -e "$tmp/group" ]] || return 1
  echo pib >"$tmp/user"
}

for initial in pi pib empty; do
  rm -f -- "$tmp/group" "$tmp/primary"
  echo "$initial" >"$tmp/user"
  if [[ "$initial" == pib ]]; then touch "$tmp/group"; fi
  # The fixture has no home to move; the real script selects the non-move path.
  source "$tmp/block"
  [[ "$(cat "$tmp/user")" == pib && "$(cat "$tmp/primary")" == pib && -e "$tmp/group" ]]
done
grep -Fq '== "1000:$pib_gid"' "$root/recipe/pib-e2-image-preflight"
if grep -Fq '== 1000:1000' "$root/recipe/pib-e2-image-preflight"; then
  echo 'Image preflight must use the resolved primary group.' >&2; exit 1
fi
echo 'E2 primary group configuration checks passed.'

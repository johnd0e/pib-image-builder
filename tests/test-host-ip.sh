#!/usr/bin/env bash
set -Eeuo pipefail
root="$(cd -- "$(dirname -- "$0")/.." && pwd -P)"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
mkdir -p "$tmp/bin"
sed "s|/etc/pib_host_ip|$tmp/primary|g; s|/home/pib/app/pib-backend/pib_api/flask/host_ip.txt|$tmp/legacy|g" "$root/recipe/99-pib-update-ip" >"$tmp/update"
cat >"$tmp/bin/ip" <<'STUB'
#!/bin/sh
if [ "$1" = -4 ] && [ "$TEST_ROUTE" = 1 ]; then
  echo '1.0.0.0 dev eth0 src 192.0.2.5'
elif [ "$1" = -j ]; then
  echo '[]'
else
  exit 1
fi
STUB
cat >"$tmp/bin/runuser" <<'STUB'
#!/bin/sh
[ "$1" = -u ] && [ "$2" = pib ] && [ "$3" = -- ] || exit 1
shift 3
exec "$@"
STUB
chmod +x "$tmp/bin/"*
export PATH="$tmp/bin:$PATH"
printf 'old\n' >"$tmp/primary"
printf 'old\n' >"$tmp/legacy"
inode="$(stat -c %i "$tmp/primary")"
TEST_ROUTE=1 bash "$tmp/update"
[[ "$(cat "$tmp/primary")" == 192.0.2.5 && "$(cat "$tmp/legacy")" == 192.0.2.5 ]]
[[ "$(stat -c %i "$tmp/primary")" == "$inode" ]]
printf 'stale\n' >"$tmp/legacy"
TEST_ROUTE=1 bash "$tmp/update"
[[ "$(cat "$tmp/legacy")" == 192.0.2.5 ]]
TEST_ROUTE=0 bash "$tmp/update"
[[ "$(cat "$tmp/primary")" == 127.0.0.1 && "$(cat "$tmp/legacy")" == 127.0.0.1 ]]
echo 'PIB_IMAGE_HOST_IP_TEST=PASS'

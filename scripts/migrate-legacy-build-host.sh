#!/usr/bin/env bash
set -Eeuo pipefail

# Migrate an existing legacy E2 host without reinstalling its toolchain.
[[ $EUID -eq 0 ]] || { echo 'Run through sudo.' >&2; exit 1; }
[[ $# == 3 && $1 =~ ^[[:xdigit:]]{4,}-[[:xdigit:]-]+$ && $2 =~ ^[a-z_][a-z0-9_-]*$ ]] || {
  echo 'Usage: migrate-legacy-build-host.sh ROOT_PARTUUID BUILD_USER PUBLIC_KEYS' >&2; exit 2;
}
partuuid=$1 user=$2 keys=$3
build_home="$(getent passwd "$user" | cut -d: -f6)"
[[ "$build_home" == /* && "$build_home" != / ]] || { echo 'Invalid build home.' >&2; exit 1; }
project="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
[[ "$(uname -m)" == aarch64 ]] || { echo 'Expected ARM64.' >&2; exit 1; }
[[ "$(tr -d '[:space:]' </etc/pib-image-builder/root-partuuid)" == "$partuuid" ]] || { echo 'Recorded identity differs.' >&2; exit 1; }
[[ ! -e /etc/pib-image-builder/host.json && ! -L /etc/pib-image-builder/host.json ]] || { echo 'Portable settings already exist; use the normal helper update.' >&2; exit 1; }
python3 "$project/scripts/host-settings.py" preflight --user "$user" --partuuid "$partuuid" --keys "$keys" \
  --cache-max-age-days 30 --cache-max-size-bytes 21474836480 \
  --cache-target-free-bytes 118111600640 --cache-partial-age-days 7
[[ -f /run/lock/pib-build-e2-image.lock && ! -L /run/lock/pib-build-e2-image.lock ]] || { echo 'Unsafe build lock.' >&2; exit 1; }
exec 8</run/lock/pib-build-e2-image.lock
flock -n -x 8 || { echo 'Build is active; drain it first.' >&2; exit 1; }
if systemctl list-units --state=running --no-legend 'pib-e2-build-*' 'pib-e2-prepare-gh-*' | grep -q .; then
  echo 'Preparation or build is active.' >&2; exit 1
fi
backup="$(mktemp -d /var/backups/pib-image-builder-migration.XXXXXX)"
chmod 0700 "$backup"
for path in /etc/pib-image-builder /usr/local/sbin/pib-e2-ci-runner-privileged \
  /usr/local/sbin/pib-e2-validate-build-lock /usr/local/sbin/pib-e2-check-runner \
  /usr/local/sbin/pib-e2-cleanup-failed-build-raw /etc/sudoers.d/pib-e2-ci-runner \
  /etc/tmpfiles.d/pib-e2-build-lock.conf /etc/systemd/system/pib-e2-image-http.service \
  /usr/local/libexec/pib-e2-trusted-recipe; do
  if [[ -e "$path" || -L "$path" ]]; then cp -a --parents -- "$path" "$backup"; fi
done
printf 'PIB_MIGRATION_BACKUP=%s\n' "$backup"
temporary="$(mktemp -d)"
trap 'rm -rf -- "$temporary"' EXIT
python3 "$project/scripts/host-settings.py" resolve --user "$user" --partuuid "$partuuid" --keys "$keys" \
  --cache-max-age-days 30 --cache-max-size-bytes 21474836480 \
  --cache-target-free-bytes 118111600640 --cache-partial-age-days 7 >"$temporary/host.json"
[[ "$(stat -c '%U:%G:%a' /etc/pib-image-builder)" == root:root:755 ]] || { echo 'Unsafe settings directory.' >&2; exit 1; }
# The legacy copy was writable by the build account. Verify a private copy
# before installing the pinned tool in the root-owned tool directory.
tool_dir=/usr/local/lib/pib-image-build
tool_target="$tool_dir/pishrink-v26.03.16.sh"
expected_sha=71026f0c02ac099e588a3eb8f70760c1b680aa8ea3acde61a0141fbaeb68c777
[[ -d "$tool_dir" && ! -L "$tool_dir" && "$(stat -c '%U:%G:%a' "$tool_dir")" == root:root:755 ]] || { echo 'Unsafe tool directory.' >&2; exit 1; }
[[ ! -L "$tool_target" ]] || { echo 'Unsafe PiShrink target.' >&2; exit 1; }
if [[ -e "$tool_target" ]]; then
  [[ -f "$tool_target" && "$(stat -c '%U:%G:%a' "$tool_target")" == root:root:755 && "$(sha256sum "$tool_target" | awk '{print $1}')" == "$expected_sha" ]] || { echo 'Existing PiShrink differs; preserving it.' >&2; exit 1; }
else
  cp -- "$build_home/e2-stage/tools/pishrink-v26.03.16.sh" "$temporary/pishrink.sh"
  [[ "$(sha256sum "$temporary/pishrink.sh" | awk '{print $1}')" == "$expected_sha" ]] || { echo 'PiShrink checksum differs.' >&2; exit 1; }
  bash -n "$temporary/pishrink.sh"
  install -o root -g root -m 0755 "$temporary/pishrink.sh" "$tool_target"
fi
install -d -o "$user" -g "$(id -gn "$user")" -m 0750 "$build_home/e2-stage/cache/downloads"
install -o root -g root -m 0644 "$temporary/host.json" /etc/pib-image-builder/host.json
flock -u 8
exec 8<&-
bash "$project/scripts/update-pib-e2-host-helpers.sh" --expected-root-partuuid "$partuuid"
printf 'PIB_LEGACY_MIGRATION=PASS backup=%s\n' "$backup"

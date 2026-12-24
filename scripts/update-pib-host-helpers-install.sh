#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat >&2 <<'EOF'
Usage: sudo bash scripts/update-pib-image-builder-helpers.sh --expected-root-partuuid PARTUUID [--lock-only]

Refreshes the root-owned PIB CI wrapper, lock validator and health checker,
then installs the persistent shared-lock rule. It does not modify prepared
runs, build artifacts, or runner config.
With --lock-only, repair the shared lock and its persistent rule without
replacing installed helpers.
EOF
}
die() { printf 'PIB host-helper update refused: %s\n' "$*" >&2; exit 1; }

expected_partuuid=''
lock_only=false
while (($#)); do
  case "$1" in
    --expected-root-partuuid)
      (($# >= 2)) || { usage; exit 2; }
      expected_partuuid=$2
      shift 2
      ;;
    --lock-only) lock_only=true; shift ;;
    --help|-h) usage; exit 0 ;;
    *) usage; die "unknown argument: $1" ;;
  esac
done

[[ "$EUID" -eq 0 ]] || die 'run through sudo on the target Linux host'
[[ "$expected_partuuid" =~ ^[[:xdigit:]]{4,}-[[:xdigit:]-]+$ ]] || { usage; exit 2; }
[[ "$(uname -m)" == aarch64 ]] || die "expected ARM64 Linux, got $(uname -m)"
root_source="$(findmnt -nro SOURCE /)"
[[ "$root_source" == /dev/nvme0n1p2 ]] || die "root is $root_source, expected /dev/nvme0n1p2"
actual_partuuid="$(lsblk -nro PARTUUID "$root_source" | head -n 1)"
[[ "$actual_partuuid" == "$expected_partuuid" ]] || die "root PARTUUID is $actual_partuuid, expected $expected_partuuid"
[[ "$(tr -d '[:space:]' </etc/pib-image-builder/root-partuuid)" == "$actual_partuuid" ]] \
  || die 'recorded runner PARTUUID does not match the current NVMe root'
readonly build_lock_file='/run/lock/pib-image-build.lock'
[[ -f "$build_lock_file" && ! -L "$build_lock_file" ]] \
  || die 'shared image-build lock is missing; bootstrap the host before refreshing helpers'
if [[ "${PIB_HOST_REFRESH_LOCK_FD:-}" == 8 ]]; then
  [[ -e /proc/$$/fd/8 && "$(stat -Lc '%d:%i' /proc/$$/fd/8)" == "$(stat -c '%d:%i' "$build_lock_file")" ]] \
    || die 'inherited build lock is invalid'
  flock -n 8 || die 'inherited build lock is not available'
else
  exec 8<>"$build_lock_file"
fi
lock_wait_deadline="$(( $(date +%s) + 600 ))"
while ! flock -n 8; do
  now="$(date +%s)"
  (( now < lock_wait_deadline )) || die 'timed out waiting for the active build before refreshing host helpers'
  printf 'HOST_HELPER_UPDATE_WAIT active_build=YES remaining_seconds=%s\n' "$((lock_wait_deadline-now))"
  sleep 15
done
lock_identity="$(stat -Lc '%d:%i' /proc/$$/fd/8)"
[[ "$(stat -c '%d:%i' "$build_lock_file")" == "$lock_identity" ]] \
  || die 'shared image-build lock inode changed while acquiring it'

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
declare -A helpers=(
  [pib-build-control]="$repo_root/recipe/pib-build-control"
  [pib-validate-build-lock]="$repo_root/recipe/pib-validate-build-lock"
  [pib-check-builder]="$repo_root/recipe/pib-check-builder"
  [pib-cleanup-failed-build-raw]="$repo_root/scripts/cleanup-failed-build-raw.sh"
)
readonly lock_rule_source="$repo_root/recipe/pib-image-build-lock.conf"
readonly lock_rule_target='/etc/tmpfiles.d/pib-image-build-lock.conf'
getent group pib >/dev/null || die 'pib group required for shared E2 lock access does not exist'
temporary=''
cleanup_temporary() {
  [[ -z "$temporary" ]] || rm -f -- "$temporary"
}
trap cleanup_temporary EXIT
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
for name in "${!helpers[@]}"; do
  source=${helpers[$name]}
  destination="/usr/local/sbin/$name"
  temporary="$(mktemp "/usr/local/sbin/.${name}.XXXXXX")"
  install -o root -g root -m 0755 "$source" "$temporary"
  if ! cmp -s "$source" "$temporary"; then die "staged helper does not match source: $name"; fi
  bash -n "$temporary"
  mv -f -- "$temporary" "$destination"
  temporary=''
  printf 'HOST_HELPER_UPDATED name=%s sha256=%s\n' "$name" "$(sha256sum "$destination" | awk '{print $1}')"
done
fi
if [[ "$lock_only" != true ]]; then
  sudoers_source="$repo_root/recipe/pib-build-control.sudoers"
  unit_source="$repo_root/recipe/pib-image-http.service"
  visudo -c -f "$sudoers_source"
  systemd-analyze verify "$unit_source"
  installed_unit=/etc/systemd/system/pib-image-http.service
  if [[ -e "$installed_unit" || -L "$installed_unit" ]]; then
    [[ -f "$installed_unit" && ! -L "$installed_unit" && "$(stat -c '%U:%G' "$installed_unit")" == root:root ]] \
      || die 'unsafe installed HTTP unit'
    cmp -s "$unit_source" "$installed_unit" \
      || die 'installed HTTP unit differs; preserve its settings and review the unit in the host cutover procedure'
  fi
  install_checked_file() {
    local source=$1 destination=$2 mode=$3 staged
    [[ -f "$source" && ! -L "$source" ]] || die "unsafe source: $source"
    if [[ -e "$destination" || -L "$destination" ]]; then
      [[ -f "$destination" && ! -L "$destination" && "$(stat -c '%U:%G' "$destination")" == root:root ]] || die "unsafe destination: $destination"
      if cmp -s "$source" "$destination"; then changed=false; return 0; fi
    fi
    staged="$(mktemp "${destination}.XXXXXX")"
    install -o root -g root -m "$mode" "$source" "$staged"
    mv -fT -- "$staged" "$destination"
    changed=true
  }
  changed=false
  install_checked_file "$sudoers_source" /etc/sudoers.d/pib-build-control 0440
  visudo -c -f /etc/sudoers.d/pib-build-control
  # BEGIN HTTP ACTIVATION
  activate_http_unit() {
    local source=$1 unit=$2 pending=$3 pending_exists=false
    if [[ -e "$pending" || -L "$pending" ]]; then
      [[ -f "$pending" && ! -L "$pending" && "$(stat -c '%u:%a' "$pending")" == "$(stat -c '%u' "$(dirname -- "$pending")"):600" ]] \
        || die 'unsafe HTTP activation marker'
      pending_exists=true
    fi
    if [[ -e "$unit" || -L "$unit" ]]; then
      [[ -f "$unit" && ! -L "$unit" ]] && cmp -s "$source" "$unit" || die 'HTTP unit differs'
      if [[ "$pending_exists" != true ]]; then
        [[ "$(systemctl is-enabled pib-image-http.service)" == enabled ]] || die 'HTTP unit is disabled'
      fi
    else
      if [[ "$pending_exists" != true ]]; then
        (umask 077; set -C; : >"$pending") || die 'cannot record HTTP activation'
        pending_exists=true
      fi
      install_checked_file "$source" "$unit" 0644
    fi
    systemctl daemon-reload
    if [[ "$pending_exists" == true ]]; then
      systemctl enable pib-image-http.service
    fi
    [[ "$(systemctl is-enabled pib-image-http.service)" == enabled ]] || die 'HTTP unit is not enabled'
    if [[ "$pending_exists" == true ]]; then rm -- "$pending"; fi
  }
  # END HTTP ACTIVATION
  activate_http_unit "$unit_source" /etc/systemd/system/pib-image-http.service \
    /etc/systemd/system/.pib-image-http-enable-pending
  # The outer updater validated the candidate and rejected systemd overrides before installation.
  http_port="$(/usr/local/libexec/pib-host-settings http-candidate-port "$unit_source")"
  # Activation already reloaded systemd. Retry restart on every refresh.
  systemctl restart pib-image-http.service
  [[ "$(systemctl is-enabled pib-image-http.service)" == enabled ]] \
    || die 'HTTP service is disabled; restore its intended enablement during cutover'
  ready=false
  for attempt in {1..20}; do
    if headers="$(curl --fail --silent --connect-timeout 1 --max-time 2 --dump-header - --output /dev/null "http://127.0.0.1:$http_port/healthz" 2>/dev/null)" \
      && grep -iq '^X-PIB-Catalog-Format: 2' <<<"$headers" \
      && systemctl is-active --quiet pib-image-http.service; then
      ready=true; break
    fi
    sleep 1
  done
  [[ "$ready" == true ]] || die 'HTTP service did not become ready after refresh'

fi
temporary="$(mktemp '/etc/tmpfiles.d/.pib-build-lock.XXXXXX')"
install -o root -g root -m 0644 "$lock_rule_source" "$temporary"
cmp -s "$lock_rule_source" "$temporary" || die 'staged lock rule does not match source'
mv -f -- "$temporary" "$lock_rule_target"
temporary=''
systemd-tmpfiles --create "$lock_rule_target"
[[ -f "$build_lock_file" && ! -L "$build_lock_file" ]] || die 'systemd-tmpfiles did not create the shared E2 lock'
[[ "$(stat -c '%d:%i' "$build_lock_file")" == "$lock_identity" ]] \
  || die 'shared image-build lock inode changed during update'
chown root:pib "$build_lock_file"
chmod 0660 "$build_lock_file"
[[ "$(stat -c '%U:%G:%a' "$build_lock_file")" == root:pib:660 ]] || die 'shared E2 lock has unexpected ownership or mode'
printf 'HOST_HELPER_UPDATED name=pib-image-build-lock.conf sha256=%s\n' "$(sha256sum "$lock_rule_target" | awk '{print $1}')"
printf 'PIB_HOST_HELPERS_UPDATE=PASS root=%s partuuid=%s\n' "$root_source" "$actual_partuuid"

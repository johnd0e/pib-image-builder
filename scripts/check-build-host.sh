#!/usr/bin/env bash
set -Eeuo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
cleanup_run_ids_csv=''
fork_run_id=''
verify_run_id=''
while (($#)); do
  case "$1" in
    --cleanup-failed-raw-run-ids)
      (($# >= 2)) || { echo 'Missing cleanup run IDs.' >&2; exit 2; }
      cleanup_run_ids_csv=$2; shift 2 ;;
    --verify-fork-run-id)
      (($# >= 2)) || { echo 'Missing fork run ID.' >&2; exit 2; }
      fork_run_id=$2; shift 2 ;;
    --verify-run-id)
      (($# >= 2)) || { echo 'Missing prepared run ID.' >&2; exit 2; }
      verify_run_id=$2; shift 2 ;;
    *) echo "Unknown host preflight argument: $1" >&2; exit 2 ;;
  esac
done

if [[ -n "$fork_run_id" ]]; then
  [[ "$fork_run_id" =~ ^[0-9]{8}T[0-9]{6}Z-v[0-9A-Za-z.-]+-[0-9]+$ ]] \
    || { echo 'HOST_PREFLIGHT_FAIL malformed fork run ID' >&2; exit 2; }
fi
if [[ -n "$verify_run_id" ]]; then
  [[ "$verify_run_id" =~ ^[0-9]{8}T[0-9]{6}Z-v[0-9A-Za-z.-]+-[0-9]+$ ]] \
    || { echo 'HOST_PREFLIGHT_FAIL malformed prepared run ID' >&2; exit 2; }
fi

if [[ -n "$cleanup_run_ids_csv" ]]; then
  [[ "$cleanup_run_ids_csv" != ,* && "$cleanup_run_ids_csv" != *, && "$cleanup_run_ids_csv" != *,,* ]] \
    || { echo 'HOST_PREFLIGHT_FAIL cleanup run IDs contain an empty entry' >&2; exit 2; }
  IFS=',' read -r -a cleanup_run_ids <<<"$cleanup_run_ids_csv"
  declare -A seen_cleanup_run_ids=()
  for run_id in "${cleanup_run_ids[@]}"; do
    [[ "$run_id" =~ ^[0-9]{8}T[0-9]{6}Z-v[0-9]+\.[0-9]+\.[0-9]+-[0-9]+$ ]] \
      || { printf 'HOST_PREFLIGHT_FAIL malformed cleanup run ID: %s\n' "$run_id" >&2; exit 2; }
    [[ -z "${seen_cleanup_run_ids[$run_id]:-}" ]] \
      || { printf 'HOST_PREFLIGHT_FAIL duplicate cleanup run ID: %s\n' "$run_id" >&2; exit 2; }
    seen_cleanup_run_ids[$run_id]=1
  done
  printf 'HOST_PREFLIGHT_CLEANUP_IDS_VALIDATED count=%s\n' "${#cleanup_run_ids[@]}"
fi

min_free_gib="${PIB_E2_MIN_FREE_GIB:-100}"
[[ "$min_free_gib" =~ ^[1-9][0-9]{0,2}$ ]] && ((min_free_gib <= 100)) || { echo 'HOST_PREFLIGHT_FAIL invalid minimum free GiB' >&2; exit 2; }

host_user="$(python3 "$repo_root/scripts/host-settings.py" get user)"
host_group="$(python3 "$repo_root/scripts/host-settings.py" get group)"
check_copy() {
  local source="$1" installed="$2"
  [[ -f "$source" && ! -L "$source" ]] || { printf 'HOST_PREFLIGHT_FAIL missing checkout file: %s\n' "$source" >&2; exit 1; }
  [[ -f "$installed" && ! -L "$installed" ]] || { printf 'HOST_PREFLIGHT_FAIL missing or unsafe installed helper: %s\n' "$installed" >&2; exit 1; }
  local rendered
  rendered="$(mktemp)"
  python3 "$repo_root/scripts/host-settings.py" render-file "$source" "$rendered" || { rm -f -- "$rendered"; exit 1; }
  if ! cmp -s -- "$rendered" "$installed"; then
    rm -f -- "$rendered";
    printf 'HOST_PREFLIGHT_FAIL installed helper is stale: %s; refresh host helpers before dispatch.\n' "$installed" >&2
    exit 1
  fi
  rm -f -- "$rendered"
  printf 'HOST_HELPER_SYNC=PASS path=%s\n' "$installed"
}

check_copy "$repo_root/recipe/pib-e2-ci-runner-privileged" /usr/local/sbin/pib-e2-ci-runner-privileged
check_copy "$repo_root/recipe/pib-e2-validate-build-lock" /usr/local/sbin/pib-e2-validate-build-lock
check_copy "$repo_root/recipe/pib-e2-check-runner" /usr/local/sbin/pib-e2-check-runner
check_copy "$repo_root/recipe/pib-e2-build-lock.conf" /etc/tmpfiles.d/pib-e2-build-lock.conf
check_copy "$repo_root/scripts/cleanup-failed-build-raw.sh" /usr/local/sbin/pib-e2-cleanup-failed-build-raw
bash "$repo_root/scripts/check-trusted-recipe.sh"

lock_file=/run/lock/pib-build-e2-image.lock
[[ -f "$lock_file" && ! -L "$lock_file" ]] || { echo "HOST_PREFLIGHT_FAIL missing or unsafe shared lock: $lock_file" >&2; exit 1; }
[[ "$(stat -c '%U:%G:%a' "$lock_file")" == "root:$host_group:660" ]] || {
  printf 'HOST_PREFLIGHT_FAIL shared lock must be root:pib:660, got %s\n' "$(stat -c '%U:%G:%a' "$lock_file")" >&2
  exit 1
}
echo 'HOST_BUILD_LOCK=PASS root:pib:660'

if [[ -n "$fork_run_id" ]]; then
  sudo -n /usr/local/sbin/pib-e2-ci-runner-privileged verify-prepared "$fork_run_id"
fi
if [[ -n "$verify_run_id" ]]; then
  sudo -n /usr/local/sbin/pib-e2-ci-runner-privileged verify-prepared "$verify_run_id"
fi

# Do not reject a queued Actions job for transient low disk space while an
# orphaned systemd worker is still building. Wait for the real lock, with the
# workflow deadline as an upper bound, before cleanup/capacity checks.
exec 9>"$lock_file"
last_lock_report=0
max_lock_wait_seconds="${PIB_E2_LOCK_WAIT_MAX_SECONDS:-600}"
[[ "$max_lock_wait_seconds" =~ ^[0-9]+$ && "$max_lock_wait_seconds" -gt 0 ]] \
  || { echo 'HOST_PREFLIGHT_FAIL invalid maximum build-lock wait' >&2; exit 2; }
lock_wait_deadline="$(( $(date +%s) + max_lock_wait_seconds ))"
if [[ -n "${PIB_E2_JOB_DEADLINE_EPOCH:-}" ]]; then
  [[ "$PIB_E2_JOB_DEADLINE_EPOCH" =~ ^[0-9]+$ ]] || { echo 'HOST_PREFLIGHT_FAIL invalid Actions job deadline' >&2; exit 2; }
  publication_reserve_deadline="$((PIB_E2_JOB_DEADLINE_EPOCH - 300))"
  (( publication_reserve_deadline < lock_wait_deadline )) && lock_wait_deadline="$publication_reserve_deadline"
fi
(( lock_wait_deadline > $(date +%s) )) || {
  echo 'HOST_PREFLIGHT_LOCK_BUSY_TIMEOUT: insufficient job budget remains for cleanup or preparation.' >&2
  exit 75
}
# Exclusive lock availability also waits for preparation/fork workers, which
# hold shared locks while they download or rewrite inputs.
while ! flock -n -x 9; do
  now="$(date +%s)"
  if (( now >= lock_wait_deadline )); then
    echo 'HOST_PREFLIGHT_LOCK_BUSY_TIMEOUT: active E2 operation still holds the build lock; no cleanup or preparation was started.' >&2
    exit 75
  fi
  if (( now - last_lock_report >= 30 )); then
    printf 'HOST_PREFLIGHT_LOCK_WAIT active_build=YES remaining_seconds=%s time=%s\n' \
      "$((lock_wait_deadline-now))" "$(date -Is)"
    last_lock_report="$now"
  fi
  sleep 5
done
printf 'HOST_BUILD_LOCK_IDLE=PASS time=%s\n' "$(date -Is)"

check_runner_health() {
  local output available_bytes rc=0
  output="$(sudo -n /usr/local/sbin/pib-e2-ci-runner-privileged check 2>&1)" || rc=$?
  printf '%s\n' "$output"
  ((rc != 0)) || return 0
  # Only the single capacity failure may be waived by an explicit lower threshold.
  available_bytes="$(sed -nE 's/^Free NVMe space \(100 GiB\)[[:space:]]+FAIL:([0-9]+)$/\1/p' <<<"$output")"
  if [[ "$min_free_gib" != 100 && "$available_bytes" =~ ^[0-9]+$ ]] \
    && grep -Fxq 'RUNNER_CHECK=FAIL failures=1' <<<"$output" \
    && ((available_bytes >= min_free_gib * 1073741824)); then
    printf 'HOST_CAPACITY_OVERRIDE=PASS min_free_gib=%s free_bytes=%s\n' "$min_free_gib" "$available_bytes"
    return 0
  fi
  return "$rc"
}

if [[ -n "$cleanup_run_ids_csv" ]]; then
  # The root cleanup helper takes the same lock itself; release the probe lock
  # immediately before handing off so it can acquire exclusive ownership.
  exec 9>&-
  for run_id in "${cleanup_run_ids[@]}"; do
    printf 'HOST_CLEANUP_START run_id=%s\n' "$run_id"
    sudo -n /usr/local/sbin/pib-e2-ci-runner-privileged cleanup-raw "$run_id"
  done
  check_runner_health
else
  check_runner_health
  exec 9>&-
fi
echo 'BUILD_HOST_PREFLIGHT=PASS'

#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  echo 'Usage: scripts/inspect-build-host.sh [--run-id RUN_ID]' >&2
  exit 2
}

run_id=''
while (($#)); do
  case "$1" in
    --run-id)
      (($# >= 2)) || usage
      run_id=$2
      shift 2
      ;;
    --help|-h) usage ;;
    *) usage ;;
  esac
done

if [[ -n "$run_id" && ! "$run_id" =~ ^[0-9]{8}T[0-9]{6}Z-v[0-9]+\.[0-9]+\.[0-9]+-[0-9]+$ ]]; then
  usage
fi

readonly wrapper='/usr/local/sbin/pib-e2-ci-runner-privileged'
readonly expected_wrapper='recipe/pib-e2-ci-runner-privileged'

echo '== build host identity =='
date --iso-8601=seconds
uname -a
printf 'RUNNER_USER=%s\n' "$(id -un)"
root_source="$(findmnt -nro SOURCE /)"
root_partuuid="$(lsblk -nro PARTUUID "$root_source" | head -n 1)"
printf 'ROOT_DEVICE=%s\nROOT_PARTUUID=%s\n' "$root_source" "$root_partuuid"

echo '== filesystem capacity =='
df -B1 --output=avail,size,target /

echo '== installed CI wrapper =='
if [[ -f "$wrapper" && ! -L "$wrapper" ]]; then
  installed_sha="$(sha256sum "$wrapper" | awk '{print $1}')"
  expected_sha="$(sha256sum "$expected_wrapper" | awk '{print $1}')"
  printf 'INSTALLED_WRAPPER_SHA256=%s\nEXPECTED_WRAPPER_SHA256=%s\n' "$installed_sha" "$expected_sha"
  if [[ "$installed_sha" == "$expected_sha" ]]; then
    echo 'CI_WRAPPER_SYNC=MATCH'
  else
    echo 'CI_WRAPPER_SYNC=STALE'
  fi
else
  echo 'CI_WRAPPER=ABSENT_OR_UNSAFE'
fi

echo '== guarded runner health check =='
set +e
sudo -n "$wrapper" check
check_exit=$?
set -e
printf 'RUNNER_HEALTH_EXIT=%s\n' "$check_exit"

if [[ -n "$run_id" ]]; then
  echo "== requested build status: $run_id =="
  set +e
  sudo -n "$wrapper" status "$run_id" all
  status_exit=$?
  set -e
  printf 'BUILD_STATUS_QUERY_EXIT=%s\n' "$status_exit"
  echo "== requested build log tail: $run_id =="
  set +e
  sudo -n "$wrapper" tail "$run_id"
  tail_exit=$?
  set -e
  printf 'BUILD_LOG_TAIL_EXIT=%s\n' "$tail_exit"
fi

echo 'BUILD_HOST_INSPECTION=COMPLETE'

#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
cleanup="$repo_root/scripts/cleanup-failed-build-raw.sh"
[[ -f "$cleanup" && -s "$cleanup" ]] || { echo 'Missing failed-raw cleanup helper.' >&2; exit 1; }

grep -Fq 'seed_image_preflight)' "$cleanup"
grep -Fq 'pimod_build)' "$cleanup"
grep -Fq 'PIMOD failure has no verified terminal stage evidence' "$cleanup"
grep -Fq '[[ -z "$loop_users" ]]' "$cleanup"
grep -Fq 'fuser -s "$raw"' "$cleanup"
grep -Fq '[[ -z "$(find "$candidate_dir" -mindepth 1 -maxdepth 1 -print -quit)" ]]' "$cleanup"
grep -Fq 'run_dir="/home/pib/pib-image-stage/runs/$run_id"' "$cleanup"
if grep -Fq 'run_dir="/var/lib/pib-image-build/data/runs/$run_id"' "$cleanup"; then
  echo 'Failed-raw cleanup must read build locks from the immutable input run directory.' >&2
  exit 1
fi
grep -Fq 'rm -- "$raw"' "$cleanup"
grep -Fq 'FAILED_RAW_CLEANUP=PASS run_id=%s' "$cleanup"

for args in \
  '--run-id malformed --expected-root-partuuid 33b0dc54-02' \
  '--run-id 20261211T171132Z-v0.7.19-53376 --expected-root-partuuid invalid'; do
  set +e
  output="$(bash "$cleanup" $args 2>&1)"
  status=$?
  set -e
  [[ "$status" == 2 ]] || { printf 'Expected malformed cleanup input exit 2, got %s: %s\n' "$status" "$output" >&2; exit 1; }
done

echo 'E2 failed-raw cleanup safety checks passed.'

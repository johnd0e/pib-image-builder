#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
finalizer="$repo_root/recipe/pib-e2-finalize-inputs"
validator="$repo_root/recipe/pib-e2-validate-build-lock"
worker="$repo_root/recipe/pib-build-e2-locked-variants"
workflow="$repo_root/.github/workflows/pib-image-builder.yml"
host_preflight="$repo_root/scripts/check-build-host.sh"
wrapper="$repo_root/recipe/pib-e2-ci-runner-privileged"
prepare="$repo_root/scripts/prepare-run.sh"
prepare_worker="$repo_root/recipe/pib-e2-prepare-inputs"
dispatch="$repo_root/scripts/dispatch-build.sh"

grep -Fq "stage_root='/home/pib/e2-stage'" "$prepare_worker"
grep -Fq 'stage="$stage_root/recipe"' "$prepare_worker"
grep -Fq 'runs="$stage_root/runs"' "$prepare_worker"
grep -Fq 'recipe_stage_lock="$stage_root/.recipe-stage.lock"' "$prepare_worker"

grep -Fq 'cleanup_helper_source="$project_root/scripts/cleanup-failed-build-raw.sh"' "$prepare"
grep -Fq 'cleanup_helper_target="$stage_root/pib-e2-cleanup-failed-build-raw"' "$prepare"
recipe_dir_line="$(grep -nF 'recipe_dir="$run_dir/recipe"' "$finalizer" | head -n 1 | cut -d: -f1)"
recipe_file_copy_line="$(grep -nF 'for name in "${files[@]}"' "$finalizer" | cut -d: -f1)"
recipe_validator_check_line="$(grep -nF 'helper="$recipe_dir/pib-e2-validate-build-lock"' "$finalizer" | cut -d: -f1)"
[[ -n "$recipe_dir_line" && -n "$recipe_file_copy_line" && -n "$recipe_validator_check_line" ]]
((recipe_dir_line < recipe_file_copy_line && recipe_file_copy_line < recipe_validator_check_line)) || {
  echo 'The finalizer must stage the current validator into a fork before validating the frozen recipe copy.' >&2
  exit 1
}
grep -Fq 'failed_raw_cleanup_sha256' "$validator"
grep -Fq 'build plan validator hash does not match the frozen recipe' "$validator"
grep -Fq -- "--cleanup-failed-raw-run-ids)" "$dispatch"

recipe_lock_line="$(grep -nF 'pib_e2_wait_lock 8 shared recipe-staging' "$worker" | cut -d: -f1)"
build_lock_line="$(grep -nF 'pib_e2_wait_lock 9 exclusive image-build' "$worker" | cut -d: -f1)"
first_image_write_line="$(grep -nF 'mkdir -p "$root/input"' "$worker" | cut -d: -f1)"
capacity_line="$(grep -nF 'check_capacity "$seed_headroom"' "$worker" | cut -d: -f1)"
[[ -n "$recipe_lock_line" && -n "$build_lock_line" && -n "$first_image_write_line" && -n "$capacity_line" ]]
((recipe_lock_line < build_lock_line && build_lock_line < first_image_write_line && first_image_write_line < capacity_line)) || {
  echo 'The worker must lock the staged recipe and global image store before its first image-state write.' >&2
  exit 1
}
grep -Fq 'failed-raw cleanup must run in workflow preflight' "$worker"
grep -Fq "printf 'E2_LOCK_WAIT name=%s" "$repo_root/recipe/pib-e2-lock-budget"
grep -Fq 'cleanup_failed_raw_run_ids:' "$workflow"
grep -Fq 'PIB_E2_CLEANUP_FAILED_RAW_RUN_IDS:' "$workflow"
grep -Fq 'cleanup-raw "$run_id"' "$host_preflight"
grep -Fq "check_copy \"\$repo_root/scripts/cleanup-failed-build-raw.sh\" /usr/local/sbin/pib-e2-cleanup-failed-build-raw" "$host_preflight"
fork_check_line="$(grep -nF 'verify-prepared "$fork_run_id"' "$host_preflight" | head -n 1 | cut -d: -f1)"
cleanup_call_line="$(grep -nF 'cleanup-raw "$run_id"' "$host_preflight" | cut -d: -f1)"
normal_check_line="$(grep -nF '  check_runner_health' "$host_preflight" | tail -n 1 | cut -d: -f1)"
[[ "$fork_check_line" -lt "$cleanup_call_line" && "$cleanup_call_line" -lt "$normal_check_line" ]] || {
  echo 'A requested fork source must be fully verified before cleanup; normal capacity check must follow cleanup.' >&2
  exit 1
}
grep -Fq 'PREPARED_FORK_SOURCE=PASS' "$host_preflight" "$wrapper"
grep -Fq 'pib_e2_wait_lock 9 exclusive image-build' "$host_preflight"
grep -Fq 'HOST_BUILD_LOCK_IDLE=PASS' "$host_preflight"
grep -Fq 'source "$repo_root/recipe/pib-e2-lock-budget"' "$host_preflight"
grep -Fq 'PIB_E2_JOB_DEADLINE_EPOCH: ${{ steps.deadline.outputs.epoch }}' "$workflow"
if grep -Fq 'PIB_E2_LOCK_WAIT_MAX_SECONDS: 600' "$workflow"; then exit 1; fi
grep -Fq 'remaining_worker_seconds > 60' "$workflow"
grep -Fq 'PIB_E2_BUILD_LOCK_DEADLINE_EPOCH=$worker_deadline' "$wrapper"
grep -Fq 'minimum_cleanup_space_bytes' "$host_preflight" && {
  echo 'Guarded cleanup must not have an arbitrary free-space floor.' >&2
  exit 1
}
grep -Fq 'if [[ -n "${matrix_log:-}" ]]; then printf' "$worker"
resolve_line="$(grep -nF 'name: Resolve requested image build' "$workflow" | cut -d: -f1)"
preflight_line="$(grep -nF 'bash scripts/check-build-host.sh' "$workflow" | head -n 1 | cut -d: -f1)"
((resolve_line < preflight_line)) || { echo 'Build request must be resolved before guarded cleanup.' >&2; exit 1; }

echo 'E2 host cleanup and lock-order checks passed.'

# PIMOD recursively binds /sys. Its mount teardown must stay in a private namespace.
grep -Fq 'run_stage pimod_build unshare --mount --propagation private -- "$pimod"' "$worker"
grep -Fq 'Host cgroup v2 mount' "$repo_root/recipe/pib-e2-check-runner"
grep -Fq 'findmnt -nro FSTYPE --mountpoint /sys/fs/cgroup' "$repo_root/recipe/pib-e2-check-runner"
echo 'PIMOD mount isolation and cgroup preflight checks passed.'

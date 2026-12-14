#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
finalizer="$repo_root/recipe/pib-e2-finalize-inputs"
validator="$repo_root/recipe/pib-e2-validate-build-lock"
worker="$repo_root/recipe/pib-build-e2-locked-variants"
workflow="$repo_root/.github/workflows/pib-image-builder.yml"
prepare="$repo_root/scripts/prepare-run.sh"
dispatch="$repo_root/scripts/dispatch-build.sh"

grep -Fq 'cleanup_helper_source="$project_root/scripts/cleanup-failed-build-raw.sh"' "$prepare"
grep -Fq 'cleanup_helper_target="$stage_root/pib-e2-cleanup-failed-build-raw"' "$prepare"
recipe_dir_line="$(grep -nF 'recipe_dir="$run_dir/recipe"' "$finalizer" | head -n 1 | cut -d: -f1)"
helper_validation_line="$(grep -nF 'for helper in "$stage/pib-e2-ci-runner-privileged"' "$finalizer" | cut -d: -f1)"
[[ -n "$recipe_dir_line" && -n "$helper_validation_line" ]]
((recipe_dir_line < helper_validation_line)) || {
  echo 'The finalizer must initialize recipe_dir before validating its helper paths.' >&2
  exit 1
}
staged_validator_check_line="$(grep -nF 'for helper in "$stage/pib-e2-ci-runner-privileged" "$stage/pib-e2-validate-build-lock"' "$finalizer" | cut -d: -f1)"
recipe_file_copy_line="$(grep -nF 'for name in "${files[@]}"' "$finalizer" | cut -d: -f1)"
recipe_validator_check_line="$(grep -nF 'helper="$recipe_dir/pib-e2-validate-build-lock"' "$finalizer" | cut -d: -f1)"
[[ -n "$staged_validator_check_line" && -n "$recipe_file_copy_line" && -n "$recipe_validator_check_line" ]]
((staged_validator_check_line < recipe_file_copy_line && recipe_file_copy_line < recipe_validator_check_line)) || {
  echo 'The finalizer must stage the current validator into a fork before validating the frozen recipe copy.' >&2
  exit 1
}
grep -Fq "'ci_host_maintenance': {" "$finalizer"
grep -Fq "'cleanup_failed_raw_run_ids': json.loads" "$finalizer"
grep -Fq 'failed_raw_cleanup_sha256' "$validator"
grep -Fq 'build plan validator hash does not match the frozen recipe' "$validator"
grep -Fq -- "--cleanup-failed-raw-run-ids)" "$dispatch"

sync_line="$(grep -nF "install_locked_host_helper 'pib-e2-ci-runner-privileged'" "$worker" | cut -d: -f1)"
cleanup_line="$(grep -nF 'FAILED_RAW_CLEANUP_START run_id=' "$worker" | cut -d: -f1)"
capacity_line="$(grep -nF 'check_capacity "$seed_headroom"' "$worker" | cut -d: -f1)"
[[ -n "$sync_line" && -n "$cleanup_line" && -n "$capacity_line" ]]
((sync_line < cleanup_line && cleanup_line < capacity_line)) || {
  echo 'Host-helper synchronization and guarded cleanup must precede seed capacity checks.' >&2
  exit 1
}
grep -Fq 'cleanup_failed_raw_run_ids:' "$workflow"
grep -Fq 'PIB_E2_CLEANUP_FAILED_RAW_RUN_IDS:' "$workflow"
grep -Fq 'requires a newly prepared or forked immutable run' "$workflow"
grep -Fq 'HOST_HELPER_SYNC=SKIP reason=legacy_build_plan' "$worker"
grep -Fq 'legacy immutable plan cannot request host maintenance' "$worker"
grep -Fq 'if [[ -n "${matrix_log:-}" ]]; then printf' "$worker"
grep -Fq 'build plan requests failed-raw cleanup without pinned CI host-maintenance helpers' "$validator"

echo 'E2 self-healing host maintenance checks passed.'

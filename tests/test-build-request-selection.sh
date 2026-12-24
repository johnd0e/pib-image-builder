#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
resolver="$repo_root/scripts/resolve-build-request.sh"
workflow="$repo_root/.github/workflows/pib-image-builder.yml"
prepare="$repo_root/scripts/prepare-run.sh"

release_output="$(bash "$resolver" release v1.2.3 '' '' '' '')"
grep -qx 'run_id=' <<<"$release_output"
grep -qx 'version=v1.2.3' <<<"$release_output"
grep -Fxq 'variant=pib4edu,pib5edu' <<<"$release_output"
grep -qx 'prepare=true' <<<"$release_output"
grep -qx 'release=true' <<<"$release_output"

manual_run='20261211T120000Z-v1.2.3-12345'
manual_run_output="$(bash "$resolver" workflow_dispatch '' "$manual_run" '' pib5advanced '')"
grep -qx "run_id=$manual_run" <<<"$manual_run_output"
grep -qx 'version=' <<<"$manual_run_output"
grep -qx 'variant=pib5advanced' <<<"$manual_run_output"
grep -qx 'prepare=false' <<<"$manual_run_output"
grep -qx 'release=false' <<<"$manual_run_output"

manual_version_output="$(bash "$resolver" workflow_dispatch '' '' v2.4.0 pib4edu '')"
grep -qx 'run_id=' <<<"$manual_version_output"
grep -qx 'version=v2.4.0' <<<"$manual_version_output"
grep -qx 'variant=pib4edu' <<<"$manual_version_output"
grep -qx 'prepare=true' <<<"$manual_version_output"
grep -qx 'release=false' <<<"$manual_version_output"

manual_fork_output="$(bash "$resolver" workflow_dispatch '' '' '' pib5edu "$manual_run")"
grep -qx 'run_id=' <<<"$manual_fork_output"
grep -qx 'version=' <<<"$manual_fork_output"
grep -qx 'variant=pib5edu' <<<"$manual_fork_output"
grep -qx 'prepare=false' <<<"$manual_fork_output"
grep -qx "fork_from_run_id=$manual_run" <<<"$manual_fork_output"

check_rejected() {
  if bash "$resolver" "$@" >/dev/null 2>&1; then
    echo "Invalid build request was accepted: $*" >&2
    exit 1
  fi
}
check_rejected release v1.2.3 "$manual_run" '' pib5edu ''
check_rejected release v1.2 '' '' '' '' ''
check_rejected workflow_dispatch '' '' v1.2.3-rc1 pib5edu ''
check_rejected workflow_dispatch '' 20261211T120000Z-v1.2.3-rc1-123 '' pib5edu ''
check_rejected release v1.2.3-rc.1 '' '' '' '' ''
check_rejected workflow_dispatch '' '' '' pib5edu ''
check_rejected workflow_dispatch '' "$manual_run" v2.4.0 pib5advanced ''
check_rejected workflow_dispatch '' '' v2.4 pib5edu ''
check_rejected workflow_dispatch '' '' v2.4.0 unknown ''
check_rejected workflow_dispatch '' '' v2.4.0 pib4edu,pib4edu ''
check_rejected workflow_dispatch '' '' v2.4.0 pib4edu,unknown ''
check_rejected workflow_dispatch '' "$manual_run" '' pib5edu "$manual_run"
check_rejected workflow_dispatch '' '' v2.4.0 pib5edu "$manual_run"

grep -Fq 'bash scripts/resolve-build-request.sh' "$workflow"
grep -Fq '  push:' "$workflow"
grep -Fq "    tags: ['v*']" "$workflow"
grep -Fq "      (github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v') && github.event.deleted == false) ||" "$workflow"
grep -Fq 'bash ./scripts/prepare-build-job.sh "$GITHUB_RUN_ID" "$PIB_VERSION" "$PIB_VARIANT"' "$workflow"
grep -Fq 'bash ./scripts/prepare-run.sh fork --ci "$PIB_FORK_RUN_ID"' "$workflow"
grep -Fq 'PIB_RELEASE_BUILD' "$workflow"
grep -Fq 'pib-mark-release-ready' "$workflow"
grep -Fq 'exec bash "$recipe_target/pib-prepare-inputs" --worker --version' "$prepare"
grep -Fq 'exec bash "$recipe_target/pib-fork-prepared-run" --worker --from "$run_id"' "$prepare"
grep -Fq 'PIB_IMAGE_INPUT_PREPARATION_PASS run_id=$run_id' "$repo_root/recipe/pib-prepare-inputs"

echo 'E2 build request selection and CI preparation checks passed.'


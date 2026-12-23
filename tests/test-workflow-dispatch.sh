#!/usr/bin/env bash
set -Eeuo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
script="$repo_root/scripts/dispatch-build.sh"
workflow="$repo_root/.github/workflows/pib-image-builder.yml"
host_preflight="$repo_root/scripts/check-build-host.sh"
inspect_workflow="$repo_root/.github/workflows/inspect-build-host.yml"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
mkdir -p "$tmp/bin"
calls="$tmp/calls"
export GH_CALLS_FILE="$calls"

cat >"$tmp/bin/gh" <<'FAKE_GH'
#!/usr/bin/env bash
set -Eeuo pipefail
{
  printf 'CALL\n'
  printf '%s\n' "$@"
} >>"$GH_CALLS_FILE"
case "$1" in
  repo)
    case "${*: -1}" in
      .nameWithOwner) printf 'johnd0e/pib-image-builder\n' ;;
      .defaultBranchRef.name) printf 'stable/builds\n' ;;
      *) exit 99 ;;
    esac
    ;;
  *) : ;;
esac
FAKE_GH
chmod +x "$tmp/bin/gh"
export PATH="$tmp/bin:$PATH"

"$script" --help >/dev/null
grep -Fq 'timeout-minutes: 360' "$workflow"
grep -Fq '  push:' "$workflow"
grep -Fq "    tags: ['v*']" "$workflow"
grep -Fq "github.event.deleted == false" "$workflow"
grep -Fq 'variant=pib4edu,pib5edu' "$repo_root/scripts/resolve-build-request.sh"
grep -Fq 'default: pib4edu,pib5edu' "$workflow"
grep -Fq 'bash scripts/check-build-host.sh' "$workflow"
grep -Fq "if: github.event_name == 'workflow_dispatch' && github.ref_name == github.event.repository.default_branch" "$inspect_workflow"
grep -Fq 'group: pib-e2-image-builder-${{ github.run_id }}' "$workflow"
grep -Fq 'PIB_E2_CLEANUP_FAILED_RAW_RUN_IDS: ${{ inputs.cleanup_failed_raw_run_ids' "$workflow"
grep -Fq 'preflight_args+=(--cleanup-failed-raw-run-ids "$PIB_E2_CLEANUP_FAILED_RAW_RUN_IDS")' "$workflow"
preflight_line="$(grep -nF 'bash scripts/check-build-host.sh' "$workflow" | head -n 1 | cut -d: -f1)"
resolve_line="$(grep -nF 'name: Resolve requested image build' "$workflow" | cut -d: -f1)"
[[ "$resolve_line" -lt "$preflight_line" ]] || {
  echo 'The full build request must be validated before host cleanup or capacity preflight.' >&2
  exit 1
}
cleanup_line="$(grep -nF 'cleanup-raw "$run_id"' "$host_preflight" | cut -d: -f1)"
normal_check_line="$(grep -nF '  check_runner_health' "$host_preflight" | tail -n 1 | cut -d: -f1)"
prepare_job_line="$(grep -n '^  prepare:' "$workflow" | cut -d: -f1)"
prepare_action_line="$(grep -nF 'name: Select existing run or prepare inputs' "$workflow" | cut -d: -f1)"
build_job_line="$(grep -n '^  build:' "$workflow" | cut -d: -f1)"
[[ "$cleanup_line" -lt "$normal_check_line" && "$preflight_line" -lt "$prepare_action_line" && "$prepare_job_line" -lt "$build_job_line" ]] || {
  echo 'Guarded cleanup and the normal capacity check must finish before input preparation starts.' >&2
  exit 1
}
[[ "$(grep -Fc 'timeout-minutes: 360' "$workflow")" == 2 ]] || {
  echo 'Input preparation and image build must each have an independent six-hour job budget.' >&2
  exit 1
}
grep -Fq 'needs: [validate, prepare]' "$workflow"
grep -Fq 'run_id: ${{ steps.select.outputs.run_id }}' "$workflow"
grep -Fq 'PIB_RUN_ID: ${{ needs.prepare.outputs.run_id }}' "$workflow"
grep -Fq 'pib-e2-mark-release-prepared' "$workflow"
grep -Fq 'scripts/resolve-release-recovery.sh "$PIB_VERSION"' "$workflow"
for path in \
  /usr/local/sbin/pib-e2-ci-runner-privileged \
  /usr/local/sbin/pib-e2-validate-build-lock \
  /usr/local/sbin/pib-e2-check-runner \
  /etc/tmpfiles.d/pib-e2-build-lock.conf; do
  grep -Fq "$path" "$host_preflight"
done
grep -Fq '/run/lock/pib-build-e2-image.lock' "$host_preflight"
grep -Fq 'sudo -n /usr/local/sbin/pib-e2-ci-runner-privileged check' "$host_preflight"
grep -Fq 'cleanup-raw "$run_id"' "$host_preflight"
grep -Fq '/usr/local/sbin/pib-e2-cleanup-failed-build-raw' "$host_preflight"
grep -Fq 'PIB_E2_JOB_DEADLINE_EPOCH: ${{ steps.deadline.outputs.epoch }}' "$workflow"
grep -Fq 'sudo -n /usr/local/sbin/pib-e2-ci-runner-privileged verify-prepared "$PIB_RUN_ID"' "$workflow"
grep -Fq 'remaining_worker_seconds=$((PIB_E2_JOB_DEADLINE_EPOCH - $(date +%s)))' "$workflow"
grep -Fq './scripts/build-image.sh "$PIB_RUN_ID" "$PIB_VARIANT" "$remaining_worker_seconds"' "$workflow"
if "$script" --variant pib5edu >/dev/null 2>&1; then
  echo 'expected dispatch without a source input to fail' >&2
  exit 1
fi
if [[ -e "$calls" ]]; then
  echo 'invalid input reached gh' >&2
  exit 1
fi

"$script" --version v0.7.19 --variant pib5edu >"$tmp/output"
grep -Fq 'WORKFLOW_DISPATCH=ACCEPTED repository=johnd0e/pib-image-builder ref=stable/builds' "$tmp/output"
grep -Fqx 'workflow' "$calls"
grep -Fqx '.github/workflows/pib-image-builder.yml' "$calls"
grep -Fqx -- '--repo' "$calls"
grep -Fqx 'johnd0e/pib-image-builder' "$calls"
grep -Fqx -- '--ref' "$calls"
grep -Fqx 'stable/builds' "$calls"
grep -Fqx 'variant=pib5edu' "$calls"
grep -Fqx 'publish_manifest=false' "$calls"
grep -Fqx 'version=v0.7.19' "$calls"

: >"$calls"
"$script" --version v0.7.19 >/dev/null
grep -Fqx 'variant=pib4edu,pib5edu' "$calls"
: >"$calls"
"$script" --version v0.7.19 --variants pib4edu,pib5advanced >/dev/null
grep -Fqx 'variant=pib4edu,pib5advanced' "$calls"
: >"$calls"
if "$script" --version v0.7.19 --variants pib4edu,pib4edu >/dev/null 2>&1; then
  echo 'expected duplicate variants to fail' >&2; exit 1
fi
[[ ! -s "$calls" ]]
: >"$calls"
source_run_id='20260101T000000Z-v0.7.19-10001'
"$script" --fork-run-id "$source_run_id" --variant all --publish-manifest >/dev/null
grep -Fqx "fork_run_id=$source_run_id" "$calls"
grep -Fqx 'variant=all' "$calls"
grep -Fqx 'publish_manifest=true' "$calls"

: >"$calls"
cleanup_ids='20260101T000001Z-v0.7.19-10002,20260101T000002Z-v0.7.19-10003'
"$script" --fork-run-id "$source_run_id" --variant pib5edu \
  --cleanup-failed-raw-run-ids "$cleanup_ids" >/dev/null
grep -Fqx "cleanup_failed_raw_run_ids=$cleanup_ids" "$calls"

if "$script" --run-id "$source_run_id" \
  --cleanup-failed-raw-run-ids 20260101T000001Z-v0.7.19-10002 >/dev/null 2>&1; then
  echo 'expected cleanup with a frozen existing run to fail' >&2
  exit 1
fi
if "$script" --fork-run-id "$source_run_id" \
  --cleanup-failed-raw-run-ids '20260101T000001Z-v0.7.19-10002,20260101T000001Z-v0.7.19-10002' >/dev/null 2>&1; then
  echo 'expected duplicate cleanup IDs to fail' >&2
  exit 1
fi

if "$script" --version v0.7.19 --run-id "$source_run_id" >/dev/null 2>&1; then
  echo 'expected mutually exclusive source inputs to fail' >&2
  exit 1
fi
if "$script" --version v0.7.19 --variant not-a-variant >/dev/null 2>&1; then
  echo 'expected unsupported variant to fail' >&2
  exit 1
fi

echo 'workflow dispatch helper checks passed'

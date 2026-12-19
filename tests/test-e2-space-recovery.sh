#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
launcher="$repo_root/scripts/recover-build-host-space.sh"
planner="$repo_root/scripts/recover-build-host-space-install.sh"
cleanup="$repo_root/scripts/cleanup-failed-build-raw.sh"
[[ -s "$planner" && -s "$cleanup" ]] || { echo 'Missing E2 space-recovery scripts.' >&2; exit 1; }

grep -Fq 'if [[ "$apply" != true ]]' "$planner"
grep -Fq 'planned_free < target_free_bytes' "$planner"
grep -Fq -- '--dry-run' "$planner"
grep -Fq 'cleanup_helper" --dry-run --mode unpublished-candidate' "$planner"
grep -Fq 'cleanup_helper" --dry-run --run-id' "$planner"
grep -Fq -- '--delete-legacy-e2-images' "$planner"
grep -Fq 'referenced-by-publication-index' "$planner"
grep -Fq 'CLEANUP_PLAN=PASS type=failed-raw' "$cleanup"
grep -Fq 'CLEANUP_PLAN=PASS type=unpublished-candidate' "$cleanup"
grep -Fq 'flock -n 8 || die' "$cleanup"

if grep -Eq 'rm -rf .*e2/(work|candidate)$|rm -rf .*pib-image-build/e2' "$planner"; then
  echo 'Space recovery must not remove E2 roots recursively.' >&2
  exit 1
fi
if grep -Eq '(/var/lib/pib-image-build/e1|/var/lib/docker|/var/lib/containerd)' "$planner"; then
  echo 'Space recovery must not target E1 or Docker/containerd storage.' >&2
  exit 1
fi

grep -Fq 'render-file' "$launcher"
help_output="$(bash "$launcher" --help)"
grep -Fq -- '--target-free-bytes BYTES' <<<"$help_output"
grep -Fq -- '--delete-legacy-e2-images' <<<"$help_output"

echo 'E2 space-recovery safety checks passed.'

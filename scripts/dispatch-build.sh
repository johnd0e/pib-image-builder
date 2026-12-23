#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat <<'EOF'
Usage:
  scripts/dispatch-build.sh --version vX.Y.Z [OPTIONS]
  scripts/dispatch-build.sh --run-id RUN_ID [OPTIONS]
  scripts/dispatch-build.sh --fork-run-id RUN_ID [OPTIONS]

Options:
  --variants NAMES     Comma-separated variants or all (default: pib4edu,pib5edu)
  --variant NAMES      Alias for --variants
  --repo OWNER/REPO    GitHub repository (default: detected from this checkout)
  --min-free-gib N     Minimum free GiB before preparation (default: 100)
  --publish-manifest   Upload the generated manifest to an existing matching
                       stable GitHub Release
  --replace-manifest   Replace the matching release asset after a successful build
  --cleanup-failed-raw-run-ids IDS
                       Clean exact failed seed_image_preflight or pimod_build raw runs before
                       capacity checks (requires --version or --fork-run-id)
  -h, --help           Show this help

Exactly one of --version, --run-id, or --fork-run-id is required. The workflow
always runs from the repository's default branch. GitHub authentication
is taken from the existing `gh` login; this script never accepts a token.
EOF
}

die() { printf 'dispatch-build: %s\n' "$*" >&2; exit 2; }

variant='pib4edu,pib5edu'
repo=''
run_id=''
fork_run_id=''
version=''
publish_manifest='false'
replace_manifest='false'
min_free_gib=100
cleanup_run_ids_csv=''

while (($#)); do
  case "$1" in
    --variant|--variants) (($# >= 2)) || die '--variant requires a value'; variant=$2; shift 2 ;;
    --repo) (($# >= 2)) || die '--repo requires OWNER/REPO'; repo=$2; shift 2 ;;
    --run-id) (($# >= 2)) || die '--run-id requires a value'; run_id=$2; shift 2 ;;
    --fork-run-id) (($# >= 2)) || die '--fork-run-id requires a value'; fork_run_id=$2; shift 2 ;;
    --version) (($# >= 2)) || die '--version requires a value'; version=$2; shift 2 ;;
    --cleanup-failed-raw-run-ids) (($# >= 2)) || die '--cleanup-failed-raw-run-ids requires a value'; cleanup_run_ids_csv=$2; shift 2 ;;
    --min-free-gib) (($# >= 2)) || die '--min-free-gib requires a value'; min_free_gib=$2; shift 2 ;;
    --publish-manifest) publish_manifest='true'; shift ;;
    --replace-manifest) replace_manifest='true'; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; die "unknown option: $1" ;;
  esac
done

[[ "$replace_manifest" != true || "$publish_manifest" == true ]] || die "--replace-manifest requires --publish-manifest"

source_count=0
[[ -z "$run_id" ]] || ((source_count+=1))
[[ -z "$fork_run_id" ]] || ((source_count+=1))
[[ -z "$version" ]] || ((source_count+=1))
((source_count == 1)) || die 'supply exactly one of --run-id, --fork-run-id, or --version'
[[ -z "$run_id" || "$run_id" =~ ^[0-9]{8}T[0-9]{6}Z-v[0-9A-Za-z.-]+-[0-9]+$ ]] || die 'malformed --run-id'
[[ -z "$fork_run_id" || "$fork_run_id" =~ ^[0-9]{8}T[0-9]{6}Z-v[0-9A-Za-z.-]+-[0-9]+$ ]] || die 'malformed --fork-run-id'
[[ -z "$version" || "$version" =~ ^v[0-9]+\.[0-9]+\.[0-9]+([.-][A-Za-z0-9.-]+)?$ ]] || die 'malformed --version'
[[ -z "$repo" || "$repo" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || die 'malformed --repo; expected OWNER/REPO'
cleanup_run_ids=()
if [[ -n "$cleanup_run_ids_csv" ]]; then
  [[ -z "$run_id" ]] || die 'failed-raw cleanup requires --version or --fork-run-id; it cannot be used with an existing --run-id'
  [[ "$cleanup_run_ids_csv" != ,* && "$cleanup_run_ids_csv" != *, && "$cleanup_run_ids_csv" != *,,* ]] || die 'cleanup run IDs must be comma-separated without empty entries'
  IFS=',' read -r -a cleanup_run_ids <<<"$cleanup_run_ids_csv"
  declare -A seen_cleanup_run_ids=()
  for cleanup_run_id in "${cleanup_run_ids[@]}"; do
    [[ "$cleanup_run_id" =~ ^[0-9]{8}T[0-9]{6}Z-v[0-9]+\.[0-9]+\.[0-9]+-[0-9]+$ ]] || die "malformed failed-raw cleanup run ID: $cleanup_run_id"
    [[ -z "${seen_cleanup_run_ids[$cleanup_run_id]:-}" ]] || die "duplicate failed-raw cleanup run ID: $cleanup_run_id"
    seen_cleanup_run_ids[$cleanup_run_id]=1
  done
fi
[[ "$min_free_gib" =~ ^[1-9][0-9]{0,2}$ ]] && ((min_free_gib <= 100)) || die 'invalid --min-free-gib (expected 1-100)'
command -v gh >/dev/null 2>&1 || die 'GitHub CLI (gh) is required'
repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd -- "$repo_root"
if [[ "$variant" != all ]]; then
  bash recipe/pib-e2-select-variants --variant "$variant" >/dev/null
fi

if [[ -z "$repo" ]]; then
  repo="$(gh repo view --json nameWithOwner --jq .nameWithOwner)" || die 'could not detect the GitHub repository from this checkout'
fi

gh auth status --hostname github.com >/dev/null || die 'gh is not authenticated for github.com'

default_branch="$(gh repo view "$repo" --json defaultBranchRef --jq .defaultBranchRef.name)" \
  || die 'could not resolve the target repository default branch'
[[ -n "$default_branch" ]] && git check-ref-format "refs/heads/$default_branch" \
  || die 'target repository returned an invalid default branch'

workflow='.github/workflows/pib-image-builder.yml'
fields=(--field "variant=$variant" --field "publish_manifest=$publish_manifest" --field "replace_manifest=$replace_manifest" --field "min_free_gib=$min_free_gib")
[[ -z "$run_id" ]] || fields+=(--field "run_id=$run_id")
[[ -z "$fork_run_id" ]] || fields+=(--field "fork_run_id=$fork_run_id")
[[ -z "$version" ]] || fields+=(--field "version=$version")
[[ -z "$cleanup_run_ids_csv" ]] || fields+=(--field "cleanup_failed_raw_run_ids=$cleanup_run_ids_csv")

printf 'Dispatching %s on %s: variant=%s' "$workflow" "$default_branch" "$variant"
[[ -z "$run_id" ]] || printf ' run_id=%s' "$run_id"
[[ -z "$fork_run_id" ]] || printf ' fork_run_id=%s' "$fork_run_id"
[[ -z "$version" ]] || printf ' version=%s' "$version"
[[ -z "$cleanup_run_ids_csv" ]] || printf ' cleanup_failed_raw_run_ids=%s' "$cleanup_run_ids_csv"
printf ' publish_manifest=%s min_free_gib=%s\n' "$publish_manifest" "$min_free_gib"

gh workflow run "$workflow" --repo "$repo" --ref "$default_branch" "${fields[@]}"
printf 'WORKFLOW_DISPATCH=ACCEPTED repository=%s ref=%s\n' "$repo" "$default_branch"
printf 'Latest run status: gh run list --repo %s --workflow %s --event workflow_dispatch --branch %q --limit 5\n' "$repo" "$workflow" "$default_branch"

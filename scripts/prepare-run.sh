#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat <<'EOF'
Usage:
  scripts/prepare-run.sh prepare --version vX.Y.Z [--variant NAME[,NAME...] | --all] [--direct-llm]
  scripts/prepare-run.sh prepare --ci --version vX.Y.Z [--variant NAME[,NAME...] | --all] [--direct-llm]
  scripts/prepare-run.sh resume RUN_ID
  scripts/prepare-run.sh fork RUN_ID
  scripts/prepare-run.sh fork --ci RUN_ID
  scripts/prepare-run.sh build RUN_ID [--variant NAME[,NAME...] | --all]

Run as the `pib` account from a checkout of this repository on the prepared
ARM64 PIB build host. The checked-out recipe is staged atomically before the
selected immutable-run operation starts. Interactive preparation attaches to
tmux; `--ci` runs the preparation worker in the calling job for streamed logs.
EOF
}
die() { printf 'PIB run preparation refused: %s\n' "$*" >&2; exit 1; }


if (($# == 0)) || [[ "$1" == --help || "$1" == -h ]]; then usage; exit 0; fi
operation=$1
shift

version=''
run_id=''
ci_mode=0
variant_args=()
build_args=()
case "$operation" in
  stage) (($# == 0)) || die 'stage takes no arguments' ;;
  prepare)
    while (($#)); do
      case "$1" in
        --ci) ci_mode=1; shift ;;
        --version) (($# >= 2)) || die '--version requires vX.Y.Z'; version=$2; shift 2 ;;
        --variant|--all)
          variant_args+=("$1")
          if [[ "$1" == --variant ]]; then (($# >= 2)) || die '--variant requires a name'; variant_args+=("$2"); shift 2; else shift; fi
          ;;
        --direct-llm) variant_args+=(--direct-llm); shift ;;
        *) usage >&2; die "unknown prepare option: $1" ;;
      esac
    done
    [[ "$version" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || die 'supply an explicit release version with --version'
    [[ ${#variant_args[@]} -gt 0 ]] || variant_args=(--variant pib4edu,pib5edu)
    ;;
  resume)
    (($# == 1)) || { usage >&2; die "$operation requires exactly one RUN_ID"; }
    run_id=$1
    [[ "$run_id" =~ ^[0-9]{8}T[0-9]{6}Z-v[0-9]+\.[0-9]+\.[0-9]+-[0-9]+$ ]] || die 'malformed RUN_ID'
    ;;
  fork)
    if [[ "${1:-}" == --ci ]]; then ci_mode=1; shift; fi
    (($# == 1)) || { usage >&2; die 'fork requires exactly one RUN_ID'; }
    run_id=$1
    [[ "$run_id" =~ ^[0-9]{8}T[0-9]{6}Z-v[0-9]+\.[0-9]+\.[0-9]+-[0-9]+$ ]] || die 'malformed RUN_ID'
    ;;
  build)
    (($# >= 1)) || { usage >&2; die 'build requires RUN_ID'; }
    run_id=$1; shift
    [[ "$run_id" =~ ^[0-9]{8}T[0-9]{6}Z-v[0-9]+\.[0-9]+\.[0-9]+-[0-9]+$ ]] || die 'malformed RUN_ID'
    case "$#" in
      0) build_args=(--all) ;;
      1) [[ "$1" == --all ]] || die 'expected --all or --variant NAME'; build_args=(--all) ;;
      2) [[ "$1" == --variant ]] || die 'expected --variant NAME'; build_args=(--variant "$2") ;;
      *) usage >&2; die 'too many build arguments' ;;
    esac
    ;;
  *) usage >&2; die "unknown operation: $operation" ;;
esac
if ((ci_mode)) && [[ "$operation" != prepare && "$operation" != fork ]]; then
  die '--ci is supported only with prepare or fork'
fi

settings_tool="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/host-settings.py"
python3 "$settings_tool" check-storage
host_user="$(python3 "$settings_tool" get user)"
host_device="$(python3 "$settings_tool" get root_device)"
stage_device="$(python3 "$settings_tool" get stage_device)"
stage_root="$(python3 "$settings_tool" get stage_root)"
[[ "$EUID" -ne 0 ]] || die 'run as the configured build account, not root'
[[ "$(id -un)" == "$host_user" ]] || die "run as $host_user"
[[ "$(uname -m)" == aarch64 ]] || die "expected ARM64 Linux, got $(uname -m)"
[[ "$(findmnt -nro SOURCE /)" == "$host_device" ]] || die 'root device differs from the configured host'
command -v tmux >/dev/null || die 'tmux is not installed'
command -v flock >/dev/null || die 'flock is not installed'

project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
recipe_source="$project_root/recipe"
recipe_target="$stage_root/recipe"
runs_root="$stage_root/runs"
[[ -d "$recipe_source" && -s "$recipe_source/pib-e2-prepare-inputs" ]] || die 'public recipe checkout is incomplete'
[[ -d "$stage_root" && -d "$runs_root" ]] || die 'E2 staging tree is missing; bootstrap the host first'
[[ "$(findmnt -nro SOURCE --target "$runs_root")" == "$stage_device" ]] || die 'E2 run storage is on an unexpected filesystem'

source "$project_root/recipe/pib-e2-lock-budget"
admission_deadline="$(pib_e2_deadline)" || exit $?
export PIB_E2_JOB_DEADLINE_EPOCH="$admission_deadline"
lock_file="$stage_root/.recipe-stage.lock"
exec 9>"$lock_file"
pib_e2_wait_lock 9 exclusive recipe-staging "$admission_deadline" || exit $?

# Hold a shared image-build lock while replacing staged recipe/helper sources.
# This detects live builds by their real lock, not by whether an old tmux shell
# happens to exist, and prevents a new worker from starting mid-staging.
build_lock_file='/run/lock/pib-build-e2-image.lock'
[[ -f "$build_lock_file" && ! -L "$build_lock_file" && -r "$build_lock_file" ]] \
  || die 'shared image-build lock is missing or unreadable; rerun the host bootstrap'
exec 8<"$build_lock_file"
pib_e2_wait_lock 8 shared image-build "$admission_deadline" || exit $?

for session in pib-e2-prepare-inputs pib-e2-fork-prepared pib-e2-variant-build; do
  if tmux has-session -t "$session" 2>/dev/null; then die "E2 session is active: $session"; fi
  if sudo -n tmux has-session -t "$session" 2>/dev/null; then die "privileged E2 session is active: $session"; fi
done

temporary=''
backup=''
cleanup_helper_tmp=''
cleanup() {
  local rc=$?
  if [[ -n "$temporary" && -d "$temporary" ]]; then rm -rf -- "$temporary"; fi
  if [[ -n "$cleanup_helper_tmp" && -e "$cleanup_helper_tmp" ]]; then rm -f -- "$cleanup_helper_tmp"; fi
  if [[ -n "$backup" && -d "$backup" && ! -e "$recipe_target" ]]; then mv -- "$backup" "$recipe_target"; fi
  return "$rc"
}
trap cleanup EXIT

(( $(pib_e2_now) < admission_deadline )) || { echo E2_DEADLINE_EXPIRED >&2; exit 75; }
temporary="$(mktemp -d "$stage_root/.recipe-stage.XXXXXX")"
python3 "$settings_tool" render-tree "$recipe_source" "$temporary"
if [[ -e "$recipe_target" || -L "$recipe_target" ]]; then
  [[ -d "$recipe_target" && ! -L "$recipe_target" ]] || die 'existing staged recipe is not a real directory'
  backup="$stage_root/.recipe-previous.$$"
  [[ ! -e "$backup" ]] || die 'staging backup path already exists'
  mv -- "$recipe_target" "$backup"
fi
if ! mv -- "$temporary" "$recipe_target"; then
  [[ -z "$backup" ]] || mv -- "$backup" "$recipe_target"
  backup=''
  die 'could not atomically install the checked-out recipe'
fi
temporary=''
recipe_digest="$(pib_e2_recipe_digest "$recipe_target")"
if [[ -n "$backup" ]]; then
  [[ "$backup" == "$stage_root"/.recipe-previous.* ]] || die 'refusing to remove an unexpected staging backup path'
  rm -rf -- "$backup"
  backup=''
fi
trap - EXIT
printf 'RECIPE_STAGE=PASS source=%s target=%s\n' "$recipe_source" "$recipe_target"

# The cleanup helper runs only from a new immutable build plan. Keep a staged
# copy outside recipe/ so the frozen image recipe manifest remains unchanged.
cleanup_helper_source="$project_root/scripts/cleanup-failed-build-raw.sh"
cleanup_helper_target="$stage_root/pib-e2-cleanup-failed-build-raw"
trap '[[ -z "$cleanup_helper_tmp" ]] || rm -f -- "$cleanup_helper_tmp"' EXIT
[[ -f "$cleanup_helper_source" && ! -L "$cleanup_helper_source" ]] || die 'failed-raw cleanup helper is missing or unsafe'
bash -n "$cleanup_helper_source" || die 'failed-raw cleanup helper has invalid Bash syntax'
cleanup_helper_tmp="$(mktemp "$stage_root/.pib-e2-cleanup-failed-build-raw.XXXXXX")"
python3 "$settings_tool" render-file "$cleanup_helper_source" "$cleanup_helper_tmp"
bash -n "$cleanup_helper_tmp" || die 'rendered cleanup helper has invalid syntax'
mv -f -- "$cleanup_helper_tmp" "$cleanup_helper_target"
cleanup_helper_tmp=''
printf 'FAILED_RAW_CLEANUP_HELPER_STAGE=PASS sha256=%s\n' \
  "$(sha256sum "$cleanup_helper_target" | awk '{print $1}')"

if [[ "$operation" == stage ]]; then
  exec 9>&-
else
  # Downgrade the stage lock and verify after conversion. flock conversion
  # can release the old lock before acquiring the new one.
  pib_e2_wait_lock 9 shared recipe-staging "$admission_deadline" || exit $?
  [[ "$(pib_e2_recipe_digest "$recipe_target")" == "$recipe_digest" ]] || die 'staged recipe changed before launch'
  # Workers reuse descriptors 8 and 9. Keep a separate reference to the
  # shared stage lock until they have acquired their own locks.
  exec 7<&9
  exec 9>&-
fi

# The staging critical section is over. Release before starting any worker that
# may need the exclusive build lock.
exec 8<&-

case "$operation" in
  stage) printf 'E2_RECIPE_STAGE_SHA256=%s\n' "$recipe_digest"; echo 'E2_RECIPE_STAGE_ONLY=PASS' ;;
  prepare)
    if ((ci_mode)); then
      exec bash "$recipe_target/pib-e2-prepare-inputs" --worker --version "$version" "${variant_args[@]}"
    fi
    exec bash "$recipe_target/pib-e2-prepare-inputs" --version "$version" "${variant_args[@]}"
    ;;
  resume) exec bash "$recipe_target/pib-e2-prepare-inputs" --resume "$run_id" ;;
  fork)
    if ((ci_mode)); then
      exec bash "$recipe_target/pib-e2-fork-prepared-run" --worker --from "$run_id"
    fi
    exec bash "$recipe_target/pib-e2-fork-prepared-run" --from "$run_id"
    ;;
  build) exec bash "$recipe_target/pib-e2-run-locked-variants" "$runs_root/$run_id/build-lock.json" "${build_args[@]}" ;;
esac


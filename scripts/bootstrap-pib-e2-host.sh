#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat <<'EOF'
Usage: sudo bash scripts/bootstrap-pib-e2-host.sh --expected-root-partuuid PARTUUID

Stages this checkout's E2 recipe on a compatible PIB host, then runs the guarded
host bootstrap. The current build recipe requires /dev/nvme0n1p2 and the `pib`
account; it refuses a different root device or an existing staged recipe.
EOF
}
die() { printf 'PIB host bootstrap refused: %s\n' "$*" >&2; exit 1; }

expected_partuuid=''
while (($#)); do
  case "$1" in
    --expected-root-partuuid)
      (($# >= 2)) || { usage >&2; exit 2; }
      expected_partuuid=$2
      shift 2
      ;;
    --help|-h) usage; exit 0 ;;
    *) usage >&2; die "unknown argument: $1" ;;
  esac
done

[[ "$EUID" -eq 0 ]] || die 'run through sudo on the target Linux host'
[[ "$expected_partuuid" =~ ^[[:xdigit:]]{4,}-[[:xdigit:]-]+$ ]] || { usage >&2; exit 2; }
[[ "$(uname -m)" == aarch64 ]] || die "expected ARM64 Linux, got $(uname -m)"
[[ "$(findmnt -nro SOURCE /)" == /dev/nvme0n1p2 ]] || die 'current PIB recipe requires root on /dev/nvme0n1p2'
actual_partuuid="$(lsblk -nro PARTUUID /dev/nvme0n1p2 | head -n 1)"
[[ "$actual_partuuid" == "$expected_partuuid" ]] || die "root PARTUUID is $actual_partuuid, expected $expected_partuuid"
id pib >/dev/null 2>&1 || die 'the current PIB recipe expects an existing pib account'

project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
recipe_source="$project_root/recipe"
[[ -x "$recipe_source/pib-e2-bootstrap-runner" && -s "$recipe_source/pib-e2-ci-build" ]] || die 'E2 recipe checkout is incomplete'
stage_root='/home/pib/e2-stage'
recipe_target="$stage_root/recipe"
[[ ! -e "$stage_root" || ( -d "$stage_root" && ! -L "$stage_root" ) ]] || die 'staging root exists but is not a real directory'
install -d -o pib -g pib -m 0750 "$stage_root"
if [[ -e "$recipe_target" ]]; then
  [[ -d "$recipe_target" && ! -L "$recipe_target" ]] || die 'existing recipe path is unsafe'
  cmp -s "$recipe_source/pib-e2-bootstrap-runner" "$recipe_target/pib-e2-bootstrap-runner" \
    || die 'a different staged recipe already exists; preserve it and resolve the version difference before bootstrap'
else
  temporary="$(mktemp -d "$stage_root/.recipe-bootstrap.XXXXXX")"
  trap 'rm -rf -- "$temporary"' EXIT
  cp -a -- "$recipe_source/." "$temporary/"
  chown -R pib:"$(id -gn pib)" "$temporary"
  mv -- "$temporary" "$recipe_target"
  trap - EXIT
fi

printf 'BOOTSTRAP_ROOT_DEVICE=/dev/nvme0n1p2 BOOTSTRAP_ROOT_PARTUUID=%s\n' "$actual_partuuid"
bash "$recipe_target/pib-e2-bootstrap-runner" --expected-root-partuuid "$expected_partuuid"
cleanup_helper_source="$project_root/scripts/cleanup-failed-build-raw.sh"
cleanup_helper_target='/usr/local/sbin/pib-e2-cleanup-failed-build-raw'
[[ -f "$cleanup_helper_source" && ! -L "$cleanup_helper_source" ]] || die 'failed-raw cleanup helper is missing or unsafe'
bash -n "$cleanup_helper_source" || die 'failed-raw cleanup helper has invalid Bash syntax'
if [[ -e "$cleanup_helper_target" || -L "$cleanup_helper_target" ]]; then
  [[ -f "$cleanup_helper_target" && ! -L "$cleanup_helper_target" ]] || die 'installed failed-raw cleanup helper is unsafe'
  [[ "$(stat -c '%U:%G:%a' "$cleanup_helper_target")" == root:root:755 ]] || die 'installed failed-raw cleanup helper ownership or mode is unsafe'
fi
cleanup_helper_tmp="$(mktemp /usr/local/sbin/.pib-e2-cleanup-failed-build-raw.XXXXXX)"
trap 'rm -f -- "$cleanup_helper_tmp"' EXIT
install -o root -g root -m 0755 "$cleanup_helper_source" "$cleanup_helper_tmp"
cmp -s "$cleanup_helper_source" "$cleanup_helper_tmp" || die 'staged failed-raw cleanup helper differs from the checkout'
mv -f -- "$cleanup_helper_tmp" "$cleanup_helper_target"
trap - EXIT
bash "$recipe_target/pib-e2-check-runner"
printf 'PIB_E2_HOST_BOOTSTRAP=PASS root_partuuid=%s\n' "$actual_partuuid"

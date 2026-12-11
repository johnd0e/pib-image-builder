#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat >&2 <<'EOF'
Usage: sudo bash scripts/update-pib-e2-host-helpers.sh --expected-root-partuuid PARTUUID

Refreshes only the root-owned PIB CI wrapper and build-lock validator from this
checkout. It does not modify prepared runs, build artifacts, or runner config.
EOF
}
die() { printf 'PIB host-helper update refused: %s\n' "$*" >&2; exit 1; }

expected_partuuid=''
while (($#)); do
  case "$1" in
    --expected-root-partuuid)
      (($# >= 2)) || { usage; exit 2; }
      expected_partuuid=$2
      shift 2
      ;;
    --help|-h) usage; exit 0 ;;
    *) usage; die "unknown argument: $1" ;;
  esac
done

[[ "$EUID" -eq 0 ]] || die 'run through sudo on the target Linux host'
[[ "$expected_partuuid" =~ ^[[:xdigit:]]{4,}-[[:xdigit:]-]+$ ]] || { usage; exit 2; }
[[ "$(uname -m)" == aarch64 ]] || die "expected ARM64 Linux, got $(uname -m)"
root_source="$(findmnt -nro SOURCE /)"
[[ "$root_source" == /dev/nvme0n1p2 ]] || die "root is $root_source, expected /dev/nvme0n1p2"
actual_partuuid="$(lsblk -nro PARTUUID "$root_source" | head -n 1)"
[[ "$actual_partuuid" == "$expected_partuuid" ]] || die "root PARTUUID is $actual_partuuid, expected $expected_partuuid"
[[ "$(tr -d '[:space:]' </etc/pib-image-builder/root-partuuid)" == "$actual_partuuid" ]] \
  || die 'recorded runner PARTUUID does not match the current NVMe root'

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
declare -A helpers=(
  [pib-e2-ci-runner-privileged]="$repo_root/recipe/pib-e2-ci-runner-privileged"
  [pib-e2-validate-build-lock]="$repo_root/recipe/pib-e2-validate-build-lock"
)
temporary=''
cleanup_temporary() {
  [[ -z "$temporary" ]] || rm -f -- "$temporary"
}
check_python_syntax() {
  python3 -c 'import ast, pathlib, sys; ast.parse(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))' "$1"
}
trap cleanup_temporary EXIT
for name in "${!helpers[@]}"; do
  source=${helpers[$name]}
  destination="/usr/local/sbin/$name"
  [[ -f "$source" && ! -L "$source" && -r "$source" ]] || die "source helper is missing or unsafe: $source"
  if [[ -e "$destination" ]]; then
    [[ -f "$destination" && ! -L "$destination" ]] || die "installed helper is not a regular file: $destination"
    [[ "$(stat -c '%U:%G:%a' "$destination")" == root:root:755 ]] || die "installed helper ownership or mode is unsafe: $destination"
  fi
  if [[ "$name" == pib-e2-ci-runner-privileged ]]; then
    bash -n "$source" || die "shell syntax check failed: $source"
  fi
  if [[ "$name" == pib-e2-validate-build-lock ]]; then
    check_python_syntax "$source" || die "Python syntax check failed: $source"
  fi
  temporary="$(mktemp "/usr/local/sbin/.${name}.XXXXXX")"
  install -o root -g root -m 0755 "$source" "$temporary"
  if ! cmp -s "$source" "$temporary"; then die "staged helper does not match source: $name"; fi
  if [[ "$name" == pib-e2-ci-runner-privileged ]]; then bash -n "$temporary"; fi
  if [[ "$name" == pib-e2-validate-build-lock ]]; then check_python_syntax "$temporary"; fi
  mv -f -- "$temporary" "$destination"
  temporary=''
  printf 'HOST_HELPER_UPDATED name=%s sha256=%s\n' "$name" "$(sha256sum "$destination" | awk '{print $1}')"
done
printf 'PIB_HOST_HELPERS_UPDATE=PASS root=%s partuuid=%s\n' "$root_source" "$actual_partuuid"

#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat >&2 <<'EOF'
Usage: sudo bash scripts/cleanup-failed-build-raw.sh --run-id RUN_ID --expected-root-partuuid PARTUUID

Removes only the common raw intermediate from a run that failed at
seed_image_preflight. Logs, immutable run inputs, and candidate files remain.
EOF
}
die() { printf 'PIB failed-raw cleanup refused: %s\n' "$*" >&2; exit 1; }

run_id=''
expected_partuuid=''
while (($#)); do
  case "$1" in
    --run-id)
      (($# >= 2)) || { usage; exit 2; }
      run_id=$2
      shift 2
      ;;
    --expected-root-partuuid)
      (($# >= 2)) || { usage; exit 2; }
      expected_partuuid=$2
      shift 2
      ;;
    --help|-h) usage; exit 0 ;;
    *) usage; die "unknown argument: $1" ;;
  esac
done

[[ "$run_id" =~ ^[0-9]{8}T[0-9]{6}Z-v[0-9]+\.[0-9]+\.[0-9]+-[0-9]+$ ]] || { usage; exit 2; }
[[ "$expected_partuuid" =~ ^[[:xdigit:]]{4,}-[[:xdigit:]-]+$ ]] || { usage; exit 2; }
[[ "$EUID" -eq 0 ]] || die 'run through sudo on the target Linux host'
[[ "$(uname -m)" == aarch64 ]] || die "expected ARM64 Linux, got $(uname -m)"
root_source="$(findmnt -nro SOURCE /)"
[[ "$root_source" == /dev/nvme0n1p2 ]] || die "root is $root_source, expected /dev/nvme0n1p2"
[[ -s /etc/pib-image-builder/root-partuuid ]] || die 'recorded runner PARTUUID is missing'
actual_partuuid="$(lsblk -nro PARTUUID "$root_source" | head -n 1)"
[[ "$actual_partuuid" == "$expected_partuuid" ]] || die "root PARTUUID is $actual_partuuid, expected $expected_partuuid"
[[ "$(tr -d '[:space:]' </etc/pib-image-builder/root-partuuid)" == "$actual_partuuid" ]] \
  || die 'recorded runner PARTUUID does not match the current NVMe root'

work_dir="/var/lib/pib-image-build/e2/work/$run_id"
run_dir="/var/lib/pib-image-build/e2/runs/$run_id"
logs_dir="/var/lib/pib-image-build/e2/logs/$run_id"
candidate_dir="/var/lib/pib-image-build/e2/candidate/$run_id"
lock_file="$run_dir/build-lock.json"
matrix_status="$logs_dir/matrix.status"
[[ -d "$work_dir" && ! -L "$work_dir" ]] || die "work directory is missing or unsafe: $work_dir"
[[ -f "$lock_file" && ! -L "$lock_file" ]] || die "run lock is missing or unsafe: $lock_file"
[[ -f "$matrix_status" && ! -L "$matrix_status" ]] || die "matrix status is missing or unsafe: $matrix_status"
grep -qx 'result=FAIL' "$matrix_status" || die 'run did not finish in failed state'
grep -Fxq "run_id=$run_id" "$matrix_status" || die 'matrix status run ID does not match'
grep -qx 'failed_stage=seed_image_preflight' "$matrix_status" || die 'only seed_image_preflight failures may be cleaned by this helper'
[[ ! -e "$logs_dir/seed.status" && ! -L "$logs_dir/seed.status" ]] || die 'seed status exists; preserve the raw for diagnosis'

version="$(python3 - "$lock_file" "$run_id" <<'PY'
import json
import sys
from pathlib import Path

lock = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
if lock.get("schema_version") != 1 or lock.get("run_id") != sys.argv[2]:
    raise SystemExit("build lock identity does not match the requested run")
print(lock.get("software_version", ""))
PY
)" || die 'build lock is malformed or has the wrong identity'
[[ "$version" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || die 'build lock version is malformed'
raw="$work_dir/$version-common.raw.img"
[[ -f "$raw" && ! -L "$raw" ]] || die "raw intermediate is missing or unsafe: $raw"

if [[ -e "$candidate_dir" || -L "$candidate_dir" ]]; then
  [[ -d "$candidate_dir" && ! -L "$candidate_dir" ]] || die 'candidate path is not a real directory'
  [[ -z "$(find "$candidate_dir" -mindepth 1 -maxdepth 1 -print -quit)" ]] \
    || die 'candidate output exists; preserve the run and its raw'
fi

if compgen -G "$logs_dir/build-*.status" >/dev/null; then
  if grep -qx 'result=PASS' "$logs_dir"/build-*.status 2>/dev/null; then
    die 'a variant build passed; preserve the raw and run artifacts'
  fi
fi

command -v losetup >/dev/null || die 'losetup is required to verify loop-device safety'
command -v fuser >/dev/null || die 'fuser is required to verify that no process is using the raw'
loop_users="$(losetup -j "$raw")" || die 'could not query loop-device associations'
[[ -z "$loop_users" ]] || die "raw is attached to a loop device: $loop_users"
if fuser -s "$raw"; then die 'a process is using the raw intermediate'; fi

printf 'REMOVING_ONLY=%s bytes=%s allocated_blocks=%s\n' \
  "$raw" "$(stat -c '%s' "$raw")" "$(stat -c '%b' "$raw")"
rm -- "$raw"
sync
printf 'REMOVED=%s\n' "$raw"
df -B1 --output=avail /
printf 'FAILED_RAW_CLEANUP=PASS run_id=%s\n' "$run_id"

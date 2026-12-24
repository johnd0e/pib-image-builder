#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat >&2 <<'EOF'
Usage: sudo bash scripts/cleanup-failed-build-raw.sh --run-id RUN_ID --expected-root-partuuid PARTUUID
       sudo bash scripts/cleanup-failed-build-raw.sh --mode unpublished-candidate --run-id RUN_ID --expected-root-partuuid PARTUUID
       Add --dry-run to validate and report the cleanup without deleting files.

The default mode removes only the common raw intermediate from a failed
seed_image_preflight or pimod_build stage. The unpublished-candidate mode
removes candidate outputs only when the run is absent from the Imager
publication index and release-ready markers. Logs and immutable inputs remain.
EOF
}
die() { printf 'PIB failed-raw cleanup refused: %s\n' "$*" >&2; exit 1; }

run_id=''
expected_partuuid=''
mode='failed-raw'
dry_run=false
while (($#)); do
  case "$1" in
    --mode)
      (($# >= 2)) || { usage; exit 2; }
      mode=$2
      shift 2
      ;;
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
    --dry-run) dry_run=true; shift ;;
    --help|-h) usage; exit 0 ;;
    *) usage; die "unknown argument: $1" ;;
  esac
done

[[ "$run_id" =~ ^[0-9]{8}T[0-9]{6}Z-v[0-9]+\.[0-9]+\.[0-9]+-[0-9]+$ ]] || { usage; exit 2; }
[[ "$expected_partuuid" =~ ^[[:xdigit:]]{4,}-[[:xdigit:]-]+$ ]] || { usage; exit 2; }
[[ "$mode" == failed-raw || "$mode" == unpublished-candidate ]] || { usage; exit 2; }
[[ "$EUID" -eq 0 ]] || die 'run through sudo on the target Linux host'
[[ -d /var/lib/pib-image-build/data/candidate && ! -L /var/lib/pib-image-build/data/candidate ]] \
  || die 'candidate storage root is missing or unsafe'
[[ "$(uname -m)" == aarch64 ]] || die "expected ARM64 Linux, got $(uname -m)"
root_source="$(findmnt -nro SOURCE /)"
[[ "$root_source" == /dev/nvme0n1p2 ]] || die "root is $root_source, expected /dev/nvme0n1p2"
[[ -s /etc/pib-image-builder/root-partuuid ]] || die 'recorded runner PARTUUID is missing'
actual_partuuid="$(lsblk -nro PARTUUID "$root_source" | head -n 1)"
[[ "$actual_partuuid" == "$expected_partuuid" ]] || die "root PARTUUID is $actual_partuuid, expected $expected_partuuid"
[[ "$(tr -d '[:space:]' </etc/pib-image-builder/root-partuuid)" == "$actual_partuuid" ]] \
  || die 'recorded runner PARTUUID does not match the current NVMe root'
exec 8>/run/lock/pib-image-build.lock
flock -n 8 || die 'an E2 image build is active; refusing cleanup'

run_dir="/home/pib/pib-image-stage/runs/$run_id"
logs_dir="/var/lib/pib-image-build/data/logs/$run_id"
candidate_dir="/var/lib/pib-image-build/data/candidate/$run_id"
lock_file="$run_dir/build-lock.json"
matrix_status="$logs_dir/matrix.status"
[[ -f "$lock_file" && ! -L "$lock_file" ]] || die "run lock is missing or unsafe: $lock_file"
[[ -f "$matrix_status" && ! -L "$matrix_status" ]] || die "matrix status is missing or unsafe: $matrix_status"
grep -Fxq "run_id=$run_id" "$matrix_status" || die 'matrix status run ID does not match'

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

publication_index='/home/pib/.local/state/pib-image-http/publications.json'
[[ -f "$publication_index" && ! -L "$publication_index" ]] \
  || die 'Imager publication index is missing or unsafe; cannot establish run protection'
python3 - "$publication_index" "$run_id" <<'PY' || die 'run is present in the Imager publication index or that index is invalid'
import json, sys
from pathlib import Path
data=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
releases=data.get('releases')
if not isinstance(releases, dict):
    raise SystemExit(1)
if data.get('current_run_id') == sys.argv[2] or sys.argv[2] in releases:
    raise SystemExit(1)
PY
release_markers='/home/pib/pib-image-stage/releases'
if [[ -e "$release_markers" || -L "$release_markers" ]]; then
  [[ -d "$release_markers" && ! -L "$release_markers" ]] || die 'release-marker directory is unsafe'
  while IFS= read -r -d '' marker; do
    [[ -f "$marker" && ! -L "$marker" ]] || die 'release marker is unsafe'
    marker_run_id="$(cat -- "$marker")" || die "could not read release marker: $marker"
    [[ "$marker_run_id" != "$run_id" ]] || die 'run is referenced by a release-ready marker'
  done < <(find "$release_markers" -mindepth 1 -maxdepth 1 -name '*.run' -print0)
fi
if [[ "$mode" == unpublished-candidate ]]; then
  [[ -d "$candidate_dir" && ! -L "$candidate_dir" ]] || die "candidate directory is missing or unsafe: $candidate_dir"
  candidate_root_real="$(realpath -e /var/lib/pib-image-build/data/candidate)" || die 'candidate storage root cannot be resolved'
  candidate_real="$(realpath -e "$candidate_dir")" || die 'candidate directory cannot be resolved'
  [[ "$candidate_real" == "$candidate_root_real/$run_id" ]] || die 'candidate directory resolves outside its expected run path'
  grep -qx 'result=PASS' "$matrix_status" || die 'candidate run did not finish with a PASS matrix status'
  if ! compgen -G "$logs_dir/build-*.status" >/dev/null \
    || ! grep -qx 'result=PASS' "$logs_dir"/build-*.status 2>/dev/null; then
    die 'candidate run has no successful variant build status'
  fi
  if find "$candidate_dir" -mindepth 1 \( -type l -o ! -type f \) -print -quit | grep -q .; then
    die 'candidate directory contains a symlink or non-regular entry'
  fi
  [[ -n "$(find "$candidate_dir" -mindepth 1 -maxdepth 1 -type f -print -quit)" ]] \
    || die 'candidate directory is empty'
  python3 - "$candidate_dir" "$logs_dir" "$run_id" "$version" <<'PY' || die 'candidate files do not match passing variant evidence'
import json, re, sys
from pathlib import Path
candidate, logs, run_id, version = map(Path, sys.argv[1:])
logs = Path(sys.argv[2])
run_id = sys.argv[3]
version = sys.argv[4]
statuses = sorted(logs.glob('build-*.status'))
if not statuses:
    raise SystemExit(1)
expected_files = set()
for status_path in statuses:
    fields = {}
    for line in status_path.read_text(encoding='utf-8').splitlines():
        if '=' in line:
            key, value = line.split('=', 1)
            fields[key] = value
    variant = fields.get('variant', '')
    if fields.get('result') != 'PASS' or fields.get('run_id') != run_id or fields.get('preflight') != 'PASS':
        raise SystemExit(1)
    if not re.fullmatch(r'pib[45](?:advanced|edu|museum)', variant):
        raise SystemExit(1)
    image = Path(fields.get('image', ''))
    if image.parent != candidate or image.is_symlink() or not image.is_file():
        raise SystemExit(1)
    manifest = Path(str(image) + '.manifest.json')
    image_sum = Path(str(image) + '.sha256')
    manifest_sum = Path(str(manifest) + '.sha256')
    if not all(path.is_file() and not path.is_symlink() for path in (manifest, image_sum, manifest_sum)):
        raise SystemExit(1)
    if not re.fullmatch(r'pib-' + re.escape(version) + r'-(?:smart-chats|direct-llm)-' + re.escape(variant) + r'\.img\.zst', image.name):
        raise SystemExit(1)
    evidence = json.loads(manifest.read_text(encoding='utf-8'))
    artifact = evidence.get('artifact', {})
    if evidence.get('run_id') != run_id or evidence.get('variant') != variant or evidence.get('preflight') != 'PASS':
        raise SystemExit(1)
    if artifact.get('path') != image.name or artifact.get('size_bytes') != image.stat().st_size:
        raise SystemExit(1)
    image_digest, image_path = image_sum.read_text(encoding='utf-8').split(None, 1)
    if image_digest != artifact.get('sha256') or image_path.strip() != str(image):
        raise SystemExit(1)
    manifest_digest, manifest_path = manifest_sum.read_text(encoding='utf-8').split(None, 1)
    import hashlib
    if manifest_digest != hashlib.sha256(manifest.read_bytes()).hexdigest() or manifest_path.strip() != str(manifest):
        raise SystemExit(1)
    expected_files.update((image.name, manifest.name, image_sum.name, manifest_sum.name))
actual_files = {path.name for path in candidate.iterdir()}
if actual_files != expected_files:
    raise SystemExit(1)
PY
  candidate_bytes="$(du -s -B1 "$candidate_dir" | awk '{print $1}')"
  if [[ "$dry_run" == true ]]; then
    printf 'CLEANUP_PLAN=PASS type=unpublished-candidate run_id=%s bytes=%s\n' "$run_id" "$candidate_bytes"
    exit 0
  fi
  printf 'REMOVING_UNPUBLISHED_CANDIDATE=%s bytes=%s\n' "$candidate_dir" "$candidate_bytes"
  rm -rf -- "$candidate_dir"
  sync
  printf 'REMOVED_CANDIDATE=%s\n' "$candidate_dir"
  df -B1 --output=avail /
  printf 'UNPUBLISHED_CANDIDATE_CLEANUP=PASS run_id=%s\n' "$run_id"
  exit 0
fi

work_dir="/var/lib/pib-image-build/data/work/$run_id"
[[ -d "$work_dir" && ! -L "$work_dir" ]] || die "work directory is missing or unsafe: $work_dir"
grep -qx 'result=FAIL' "$matrix_status" || die 'run did not finish in failed state'
failed_stage="$(sed -n 's/^failed_stage=//p' "$matrix_status")"
case "$failed_stage" in
  seed_image_preflight)
    [[ ! -e "$logs_dir/seed.status" && ! -L "$logs_dir/seed.status" ]] \
      || die 'seed status exists; preserve the raw for diagnosis'
    ;;
  pimod_build)
    if [[ -e "$logs_dir/seed.status" || -L "$logs_dir/seed.status" ]]; then
      [[ -f "$logs_dir/seed.status" && ! -L "$logs_dir/seed.status" ]] \
        && grep -qx 'result=PASS' "$logs_dir/seed.status" \
        || die 'existing seed status is unsafe or not passing'
    else
      # An initial PIMOD failure cannot have a passing seed status. Require
      # explicit failure evidence before considering its partial raw.
      [[ -f "$logs_dir/seed.log" && ! -L "$logs_dir/seed.log" ]] \
        && grep -Eq '^STAGE_END .* name=pimod_build command_exit=[1-9][0-9]* .*stage_exit=[1-9][0-9]*' "$logs_dir/seed.log" \
        || die 'PIMOD failure has no verified terminal stage evidence'
    fi
    ;;
  *) die "failed stage $failed_stage is not eligible for raw cleanup" ;;
esac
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

if [[ "$dry_run" == true ]]; then
  printf 'CLEANUP_PLAN=PASS type=failed-raw run_id=%s bytes=%s\n' "$run_id" "$(( $(stat -c '%b' "$raw") * 512 ))"
  exit 0
fi
printf 'REMOVING_ONLY=%s bytes=%s allocated_blocks=%s\n' \
  "$raw" "$(stat -c '%s' "$raw")" "$(stat -c '%b' "$raw")"
rm -- "$raw"
sync
printf 'REMOVED=%s\n' "$raw"
df -B1 --output=avail /
printf 'FAILED_RAW_CLEANUP=PASS run_id=%s\n' "$run_id"

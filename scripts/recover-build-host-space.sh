#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat <<'EOF'
Usage: sudo bash scripts/recover-build-host-space.sh --expected-root-partuuid PARTUUID --target-free-bytes BYTES [--delete-legacy-e2-images] [--apply]

Plans removal of E2 failed raw intermediates, unpublished run candidates and
unpublished legacy E2 image bundles. Without --apply it is read-only. Apply
refuses to start unless individually revalidated safe items can meet the
requested free-space target. E1 files, immutable inputs, logs, Docker layers,
published images and release-ready candidates are never selected.
EOF
}
die() { printf 'SPACE_RECOVERY_REFUSED: %s\n' "$*" >&2; exit 1; }

expected_partuuid=''
target_free_bytes=''
apply=false
delete_legacy=false
while (($#)); do
  case "$1" in
    --expected-root-partuuid)
      (($# >= 2)) || { usage >&2; exit 2; }
      expected_partuuid=$2; shift 2 ;;
    --target-free-bytes)
      (($# >= 2)) || { usage >&2; exit 2; }
      target_free_bytes=$2; shift 2 ;;
    --delete-legacy-e2-images) delete_legacy=true; shift ;;
    --apply) apply=true; shift ;;
    --help|-h) usage; exit 0 ;;
    *) usage >&2; die "unknown argument: $1" ;;
  esac
done

[[ "$EUID" -eq 0 ]] || die 'run through sudo on the target Linux host'
[[ "$expected_partuuid" =~ ^[[:xdigit:]]{4,}-[[:xdigit:]-]+$ ]] || { usage >&2; exit 2; }
[[ "$target_free_bytes" =~ ^[0-9]+$ && "$target_free_bytes" -gt 0 ]] || { usage >&2; exit 2; }
[[ "$(uname -m)" == aarch64 ]] || die "expected ARM64 Linux, got $(uname -m)"
root_source="$(findmnt -nro SOURCE /)"
[[ "$root_source" == /dev/nvme0n1p2 ]] || die "root is $root_source, expected /dev/nvme0n1p2"
actual_partuuid="$(lsblk -nro PARTUUID "$root_source" | head -n 1)"
[[ "$actual_partuuid" == "$expected_partuuid" ]] || die "root PARTUUID is $actual_partuuid, expected $expected_partuuid"
[[ -s /etc/pib-image-builder/root-partuuid ]] || die 'recorded runner PARTUUID is missing'
[[ "$(tr -d '[:space:]' </etc/pib-image-builder/root-partuuid)" == "$actual_partuuid" ]] \
  || die 'recorded runner PARTUUID does not match the current NVMe root'
readonly build_lock='/run/lock/pib-build-e2-image.lock'
[[ -f "$build_lock" && ! -L "$build_lock" ]] || die 'shared image-build lock is missing or unsafe'
[[ "$(stat -c '%U:%G:%a' "$build_lock")" == root:pib:660 ]] || die 'shared image-build lock has unsafe ownership or mode'

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
cleanup_helper="$script_dir/cleanup-failed-build-raw.sh"
[[ -f "$cleanup_helper" && ! -L "$cleanup_helper" && -r "$cleanup_helper" ]] || die 'guarded per-run cleanup helper is missing'
bash -n "$cleanup_helper" || die 'guarded per-run cleanup helper has invalid Bash syntax'
readonly work_root='/var/lib/pib-image-build/e2/work'
readonly candidate_root='/var/lib/pib-image-build/e2/candidate'
readonly publication_index='/home/pib/.local/state/pib-e2-image-http/publications.json'
[[ -d "$work_root" && ! -L "$work_root" ]] || die 'E2 work root is missing or unsafe'
[[ -d "$candidate_root" && ! -L "$candidate_root" ]] || die 'E2 candidate root is missing or unsafe'
[[ -f "$publication_index" && ! -L "$publication_index" ]] \
  || die 'Imager publication index is missing or unsafe; cannot establish which files are published'

declare -a kinds=() ids=() sizes=()
eligible_bytes=0
record_eligible() {
  local kind="$1" id="$2" bytes="$3"
  [[ "$bytes" =~ ^[0-9]+$ ]] || return 1
  kinds+=("$kind"); ids+=("$id"); sizes+=("$bytes")
  eligible_bytes=$((eligible_bytes + bytes))
}

printf 'SPACE_RECOVERY_MODE=%s root=%s partuuid=%s target_free_bytes=%s\n' \
  "$([[ "$apply" == true ]] && echo apply || echo plan)" "$root_source" "$actual_partuuid" "$target_free_bytes"
current_free="$(df -B1 --output=avail / | tail -n 1 | tr -d '[:space:]')"
[[ "$current_free" =~ ^[0-9]+$ ]] || die 'could not read current free bytes'
printf 'SPACE_RECOVERY_CURRENT_FREE_BYTES=%s\n' "$current_free"

# The cleanup helper performs the same status, image, publication, process,
# loop-device and shared-lock checks during planning and repeats them on apply.
while IFS= read -r -d '' run_dir; do
  run_id=${run_dir##*/}
  [[ "$run_id" =~ ^[0-9]{8}T[0-9]{6}Z-v[0-9]+\.[0-9]+\.[0-9]+-[0-9]+$ ]] || continue
  output=''
  if output="$(bash "$cleanup_helper" --dry-run --run-id "$run_id" --expected-root-partuuid "$actual_partuuid" 2>&1)"; then
    bytes="$(sed -n 's/^CLEANUP_PLAN=PASS type=failed-raw run_id=[^ ]* bytes=\([0-9][0-9]*\)$/\1/p' <<<"$output")"
    if [[ "$bytes" =~ ^[0-9]+$ ]]; then
      record_eligible failed-raw "$run_id" "$bytes"
      printf 'SPACE_RECOVERY_ELIGIBLE kind=failed-raw run_id=%s bytes=%s\n' "$run_id" "$bytes"
    fi
  else
    printf 'SPACE_RECOVERY_SKIP kind=failed-raw run_id=%s reason=%s\n' "$run_id" "$(tail -n 1 <<<"$output")"
  fi
done < <(find "$work_root" -mindepth 1 -maxdepth 1 -type d -print0 | sort -z)

while IFS= read -r -d '' run_dir; do
  run_id=${run_dir##*/}
  [[ "$run_id" =~ ^[0-9]{8}T[0-9]{6}Z-v[0-9]+\.[0-9]+\.[0-9]+-[0-9]+$ ]] || continue
  output=''
  if output="$(bash "$cleanup_helper" --dry-run --mode unpublished-candidate --run-id "$run_id" --expected-root-partuuid "$actual_partuuid" 2>&1)"; then
    bytes="$(sed -n 's/^CLEANUP_PLAN=PASS type=unpublished-candidate run_id=[^ ]* bytes=\([0-9][0-9]*\)$/\1/p' <<<"$output")"
    if [[ "$bytes" =~ ^[0-9]+$ ]]; then
      record_eligible run-candidate "$run_id" "$bytes"
      printf 'SPACE_RECOVERY_ELIGIBLE kind=run-candidate run_id=%s bytes=%s\n' "$run_id" "$bytes"
    fi
  else
    printf 'SPACE_RECOVERY_SKIP kind=run-candidate run_id=%s reason=%s\n' "$run_id" "$(tail -n 1 <<<"$output")"
  fi
done < <(find "$candidate_root" -mindepth 1 -maxdepth 1 -type d -print0 | sort -z)

# Legacy E2 image bundles live directly under candidate/. Keep these only when
# the always-on Imager index explicitly references the image. Bundle companions
# are limited to known generated evidence files; unexpected siblings are kept.
if [[ "$delete_legacy" == true ]]; then
while IFS= read -r -d '' image; do
  image_name=${image##*/}
  [[ -f "$image" && ! -L "$image" ]] || continue
  if python3 - "$publication_index" "$image_name" <<'PY'
import json, sys
from pathlib import Path
from urllib.parse import urlparse
data=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
if not isinstance(data.get('releases'), dict): raise SystemExit(2)
target=sys.argv[2]
def walk(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from walk(item)
    elif isinstance(value, list):
        for item in value: yield from walk(item)
    elif isinstance(value, str): yield value
for value in walk(data):
    if Path(urlparse(value).path).name == target: raise SystemExit(1)
PY
  then
    :
  else
    ref_status=$?
    [[ "$ref_status" == 1 ]] || die 'could not validate the Imager publication index'
    printf 'SPACE_RECOVERY_SKIP kind=legacy-image name=%s reason=referenced-by-publication-index\n' "$image_name"
    continue
  fi
  companions=()
  unsafe_sibling=false
  while IFS= read -r -d '' sibling; do
    [[ "$sibling" == "$image" ]] && continue
    suffix="${sibling#"$image"}"
    case "$suffix" in
      .sha256|.source.sha256|.manifest.tsv|.manifest.json|.provenance.txt)
        [[ -f "$sibling" && ! -L "$sibling" ]] || unsafe_sibling=true
        companions+=("$sibling") ;;
      *) unsafe_sibling=true ;;
    esac
  done < <(find "$candidate_root" -mindepth 1 -maxdepth 1 -name "$image_name.*" -print0)
  if [[ "$unsafe_sibling" == true ]]; then
    printf 'SPACE_RECOVERY_SKIP kind=legacy-image name=%s reason=unexpected-or-unsafe-companion\n' "$image_name"
    continue
  fi
  bytes="$(python3 - "$image" "${companions[@]}" <<'PY'
import os, sys
print(sum(os.stat(path, follow_symlinks=False).st_blocks * 512 for path in sys.argv[1:]))
PY
)"
  record_eligible legacy-image "$image_name" "$bytes"
  printf 'SPACE_RECOVERY_ELIGIBLE kind=legacy-image name=%s bytes=%s companions=%s\n' "$image_name" "$bytes" "${#companions[@]}"
done < <(find "$candidate_root" -mindepth 1 -maxdepth 1 -type f -name 'pib-blockly-e2-v*.img.zst' -print0 | sort -z)
else
  echo 'SPACE_RECOVERY_LEGACY_IMAGES=SKIPPED pass --delete-legacy-e2-images only after checking no release manifest refers to these files'
fi

selected_count=0
selected_bytes=0
for i in "${!kinds[@]}"; do
  (( current_free + selected_bytes >= target_free_bytes )) && break
  selected_count=$((selected_count + 1))
  selected_bytes=$((selected_bytes + sizes[$i]))
  printf 'SPACE_RECOVERY_SELECT kind=%s id=%s bytes=%s\n' "${kinds[$i]}" "${ids[$i]}" "${sizes[$i]}"
done
potential_free=$((current_free + eligible_bytes))
planned_free=$((current_free + selected_bytes))
printf 'SPACE_RECOVERY_SUMMARY eligible_bytes=%s selected_bytes=%s potential_free_bytes=%s planned_free_bytes=%s target_free_bytes=%s\n' \
  "$eligible_bytes" "$selected_bytes" "$potential_free" "$planned_free" "$target_free_bytes"

if (( planned_free < target_free_bytes )); then
  printf 'SPACE_RECOVERY_TARGET_UNREACHABLE safe_eligible_bytes=%s current_free_bytes=%s target_free_bytes=%s no_changes=YES\n' \
    "$eligible_bytes" "$current_free" "$target_free_bytes" >&2
  exit 4
fi
if [[ "$apply" != true ]]; then
  echo 'SPACE_RECOVERY_PLAN=PASS no_changes=YES'
  exit 0
fi

for ((i=0; i<selected_count; i++)); do
  (( selected_bytes > 0 )) || break
  (( current_free >= target_free_bytes )) && break
  kind=${kinds[$i]}; id=${ids[$i]}
  case "$kind" in
    failed-raw)
      bash "$cleanup_helper" --run-id "$id" --expected-root-partuuid "$actual_partuuid" ;;
    run-candidate)
      bash "$cleanup_helper" --mode unpublished-candidate --run-id "$id" --expected-root-partuuid "$actual_partuuid" ;;
    legacy-image)
      image="$candidate_root/$id"
      exec 9>"$build_lock"
      flock -n 9 || die 'an E2 image build started during legacy image cleanup'
      [[ -f "$image" && ! -L "$image" ]] || die "legacy image changed after planning: $id"
      python3 - "$publication_index" "$id" <<'PY' || die "legacy image became referenced in the publication index: $id"
import json, sys
from pathlib import Path
from urllib.parse import urlparse
data=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
if not isinstance(data.get('releases'), dict): raise SystemExit(1)
target=sys.argv[2]
def walk(value):
    if isinstance(value, dict):
        for key, item in value.items(): yield key; yield from walk(item)
    elif isinstance(value, list):
        for item in value: yield from walk(item)
    elif isinstance(value, str): yield value
if any(Path(urlparse(value).path).name == target for value in walk(data)): raise SystemExit(1)
PY
      image_name=${image##*/}
      mapfile -d '' bundle_files < <(find "$candidate_root" -mindepth 1 -maxdepth 1 -name "$image_name.*" -print0)
      for sibling in "${bundle_files[@]}"; do
        case "$sibling" in
          "$image".sha256|"$image".source.sha256|"$image".manifest.tsv|"$image".manifest.json|"$image".provenance.txt)
            [[ -f "$sibling" && ! -L "$sibling" ]] || die "legacy bundle companion changed: $sibling"
            ;;
          *) die "unexpected legacy bundle companion appeared: $sibling" ;;
        esac
      done
      for sibling in "${bundle_files[@]}"; do rm -- "$sibling"; done
      rm -- "$image"
      sync
      printf 'LEGACY_E2_IMAGE_BUNDLE_CLEANUP=PASS name=%s\n' "$id"
      exec 9>&-
      ;;
    *) die "unknown cleanup object type: $kind" ;;
  esac
  selected_bytes=$((selected_bytes - sizes[$i]))
  current_free="$(df -B1 --output=avail / | tail -n 1 | tr -d '[:space:]')"
  printf 'SPACE_RECOVERY_PROGRESS free_bytes=%s target_free_bytes=%s\n' "$current_free" "$target_free_bytes"
done

(( current_free >= target_free_bytes )) \
  || die "cleanup completed safely but free bytes $current_free remain below target $target_free_bytes"
printf 'SPACE_RECOVERY_APPLY=PASS free_bytes=%s target_free_bytes=%s\n' "$current_free" "$target_free_bytes"

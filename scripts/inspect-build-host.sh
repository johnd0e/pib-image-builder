#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  echo 'Usage: scripts/inspect-build-host.sh [--run-id RUN_ID]' >&2
  exit 2
}

run_id=''
while (($#)); do
  case "$1" in
    --run-id)
      (($# >= 2)) || usage
      run_id=$2
      shift 2
      ;;
    --help|-h) usage ;;
    *) usage ;;
  esac
done

if [[ -n "$run_id" && ! "$run_id" =~ ^[0-9]{8}T[0-9]{6}Z-v[0-9]+\.[0-9]+\.[0-9]+-[0-9]+$ ]]; then
  usage
fi

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
stage_root="$(python3 "$repo_root/scripts/host-settings.py" get stage_root)"
host_home="$(python3 "$repo_root/scripts/host-settings.py" get home)"
data_root="$(python3 "$repo_root/scripts/host-settings.py" get data_root)"
readonly wrapper='/usr/local/sbin/pib-build-control'
expected_wrapper="$(mktemp)"
trap 'rm -f -- "$expected_wrapper"' EXIT
python3 "$repo_root/scripts/host-settings.py" render-file "$repo_root/recipe/pib-build-control" "$expected_wrapper"

echo '== build host identity =='
date --iso-8601=seconds
uname -a
printf 'RUNNER_USER=%s\n' "$(id -un)"
root_source="$(findmnt -nro SOURCE /)"
root_partuuid="$(lsblk -nro PARTUUID "$root_source" | head -n 1)"
printf 'ROOT_DEVICE=%s\nROOT_PARTUUID=%s\n' "$root_source" "$root_partuuid"

echo '== virtual boot prerequisites =='
for tool in qemu-system-aarch64 qemu-img qemu-nbd zstd unzstd lsinitramfs unmkinitramfs; do
  if command -v "$tool" >/dev/null 2>&1; then
    printf 'BOOT_TOOL=%s path=%s\n' "$tool" "$(command -v "$tool")"
  else
    printf 'BOOT_TOOL=%s status=missing\n' "$tool"
  fi
done
if [[ -r /dev/kvm && -w /dev/kvm ]]; then
  echo 'BOOT_KVM=accessible'
else
  echo 'BOOT_KVM=unavailable'
fi
for path in /boot/vmlinuz* /boot/initrd* /boot/firmware/kernel*; do
  [[ ! -f "$path" ]] || printf 'BOOT_KERNEL_FILE=%s\n' "$path"
done

echo '== virtual boot kernel and base inventory =='
for config in /boot/config-"$(uname -r)" /boot/firmware/config.txt; do
  if [[ -r "$config" ]]; then
    printf 'BOOT_CONFIG=%s\n' "$config"
    grep -E '^CONFIG_(ARCH_VIRT|VIRTIO_BLK|VIRTIO_PCI|VIRTIO_NET|EXT4_FS|OVERLAY_FS)=' "$config" || true
  fi
done
if [[ -r /proc/config.gz ]]; then
  zcat /proc/config.gz | grep -E '^CONFIG_(ARCH_VIRT|VIRTIO_BLK|VIRTIO_PCI|VIRTIO_NET|EXT4_FS|OVERLAY_FS)=' || true
fi
for base in "$host_home" /srv/pib; do
  if [[ -d "$base" ]]; then
    find "$base" -maxdepth 5 -type f -name '*.qcow2' -printf 'BOOT_BASE=%p bytes=%s\n' 2>/dev/null | head -n 20 || true
  fi
done
for firmware in /usr/share/AAVMF/AAVMF_CODE.fd /usr/share/AAVMF/AAVMF_VARS.fd; do
  [[ ! -r "$firmware" ]] || printf 'BOOT_FIRMWARE=%s\n' "$firmware"
done

echo '== virtual boot kit prerequisites =='
for tool in apt-cache apt-get dpkg-deb depmod modprobe mkfs.ext4 cpio gzip; do
  if command -v "$tool" >/dev/null 2>&1; then
    printf 'BOOT_KIT_TOOL=%s path=%s\n' "$tool" "$(command -v "$tool")"
  else
    printf 'BOOT_KIT_TOOL=%s status=missing\n' "$tool"
  fi
done
apt-cache policy linux-image-arm64 linux-image-cloud-arm64 busybox-static 2>/dev/null || true
candidate="$(python3 "$repo_root/scripts/host-settings.py" get data_root)/candidate"
if [[ -d "$candidate" ]]; then
  find "$candidate" -maxdepth 2 -type f -name '*.img.zst' -printf 'BOOT_IMAGE=%p bytes=%s\n' | sort | tail -n 10
fi

echo '== latest virtual boot diagnostics =='
boot_base="$host_home/pib-image-boot-tests"
if [[ -d "$boot_base" ]]; then
  latest="$(find "$boot_base" -mindepth 1 -maxdepth 1 -type d -printf '%T@ %p\n' | sort -nr | head -n 1 | cut -d' ' -f2-)"
  if [[ -n "$latest" && -f "$latest/qemu.log" ]]; then
    echo 'BOOT_QEMU_LOG_BEGIN'
    tail -n 20 "$latest/qemu.log"
    echo 'BOOT_QEMU_LOG_END'
  fi
  if [[ -n "$latest" && -f "$latest/console.log" ]]; then
    echo 'BOOT_CONSOLE_MARKERS_BEGIN'
    # Old logs may contain unescaped delimiters. Stop at the first private block.
    awk '/^PIB_BOOT_PRIVATE_LOG_BEGIN/ { exit }
         !/^PIB_BOOT_PRIVATE_LINE / { print }' "$latest/console.log" |
      grep -E '^(PIB_BOOT_TEST=|.*(Kernel panic|Failed to execute /init|No working init|VFS: Unable to mount root|error: could not insert|qemu-system-aarch64:))' | tail -n 20 || true
    echo 'BOOT_CONSOLE_MARKERS_END'
  fi
fi

echo '== filesystem capacity =='
df -B1 --output=avail,size,target /

echo '== build and runner working-directory usage =='
for path in \
  "$data_root/work" \
  "$data_root/candidate" \
  "$data_root/logs" \
  "$stage_root/runs"; do
  if [[ -d "$path" ]]; then
    du -x -B1 --max-depth=1 "$path" 2>/dev/null | sort -n | tail -n 16 || printf 'DU_FAILED=%s\n' "$path"
  else
    printf 'ABSENT=%s\n' "$path"
  fi
done
while IFS= read -r runner_work; do
  [[ -n "$runner_work" ]] || continue
  du -x -B1 --max-depth=1 "$runner_work" 2>/dev/null | sort -n | tail -n 16 || printf 'DU_FAILED=%s\n' "$runner_work"
done < <(find "$host_home" -mindepth 1 -maxdepth 5 -type d -name _work -print 2>/dev/null || true)
http_state="$(python3 "$repo_root/scripts/host-settings.py" get http_state_root)"
publication_index="$http_state/publications.json"
if [[ -f "$publication_index" && ! -L "$publication_index" ]]; then
  python3 - "$publication_index" <<'PY'
import json
import sys
from pathlib import Path

state = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
releases = state.get("releases", {})
if not isinstance(releases, dict):
    raise SystemExit("Imager publication index has an invalid releases object")
print(f"IMAGER_CURRENT_RUN_ID={state.get('current_run_id', '')}")
catalog = state.get("current_catalog")
if isinstance(catalog, dict):
    print("IMAGER_CURRENT_CATALOG_SOURCES=" + json.dumps(catalog.get("sources", {}), sort_keys=True))
for run_id, publication in sorted(releases.items()):
    files = publication.get("files", {}) if isinstance(publication, dict) else {}
    print(f"IMAGER_PUBLISHED_RUN_ID={run_id} files={len(files) if isinstance(files, dict) else 0}")
PY
else
  echo 'IMAGER_PUBLICATION_INDEX=ABSENT'
fi

if [[ -n "$run_id" ]]; then
  version="${run_id#*-}"
  version="${version%-*}"
  echo "== matching build processes: $run_id =="
  ps -eo pid,ppid,stat,etime,pcpu,pmem,comm,args --sort=-pcpu \
    | awk -v run_id="$run_id" 'NR == 1 { print; next } (index($0, run_id) || $0 ~ /pib-build-worker|pimod|apt-get|dpkg|qemu|pib-first-boot/) && shown++ < 40 { print }'
  raw="$data_root/work/$run_id/$version-common.raw.img"
  if [[ -f "$raw" && ! -L "$raw" ]]; then
    echo '== active raw image allocation =='
    stat -c 'bytes=%s allocated_blocks=%b path=%n' "$raw"
    du -B1 "$raw"
  fi
fi

echo '== installed CI wrapper =='
if [[ -f "$wrapper" && ! -L "$wrapper" ]]; then
  installed_sha="$(sha256sum "$wrapper" | awk '{print $1}')"
  expected_sha="$(sha256sum "$expected_wrapper" | awk '{print $1}')"
  printf 'INSTALLED_WRAPPER_SHA256=%s\nEXPECTED_WRAPPER_SHA256=%s\n' "$installed_sha" "$expected_sha"
  if [[ "$installed_sha" == "$expected_sha" ]]; then
    echo 'CI_WRAPPER_SYNC=MATCH'
  else
    echo 'CI_WRAPPER_SYNC=STALE'
  fi
else
  echo 'CI_WRAPPER=ABSENT_OR_UNSAFE'
fi

echo '== trusted recipe snapshot =='
set +e
bash "$repo_root/scripts/check-trusted-recipe.sh"
trusted_exit=$?
set -e
printf 'TRUSTED_RECIPE_CHECK_EXIT=%s\n' "$trusted_exit"

echo '== guarded runner health check =='
set +e
sudo -n "$wrapper" check
check_exit=$?
set -e
printf 'RUNNER_HEALTH_EXIT=%s\n' "$check_exit"

if [[ -n "$run_id" ]]; then
  echo "== requested build status: $run_id =="
  set +e
  sudo -n "$wrapper" status "$run_id" all
  status_exit=$?
  set -e
  printf 'BUILD_STATUS_QUERY_EXIT=%s\n' "$status_exit"
  echo "== requested build log tail: $run_id =="
  set +e
  sudo -n "$wrapper" tail "$run_id"
  tail_exit=$?
  set -e
  printf 'BUILD_LOG_TAIL_EXIT=%s\n' "$tail_exit"
  log="$data_root/logs/$run_id/matrix.log"
  if [[ -f "$log" && ! -L "$log" ]]; then
    echo "== recent build log lines: $run_id =="
    tail -n 80 "$log"
  fi
fi

echo 'BUILD_HOST_INSPECTION=COMPLETE'

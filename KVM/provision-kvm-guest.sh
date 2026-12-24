#!/usr/bin/env bash
set -Eeuo pipefail

# Run once as root inside a dedicated Debian trixie ARM64 guest.
[[ $EUID -eq 0 ]] || { echo 'Run as root inside the disposable guest.' >&2; exit 1; }
[[ $(uname -m) == aarch64 ]] || { echo 'ARM64 guest required.' >&2; exit 1; }
[[ $(systemd-detect-virt --vm) =~ ^(kvm|qemu)$ ]] || { echo 'QEMU/KVM guest required.' >&2; exit 1; }
modprobe qemu_fw_cfg
marker=/sys/firmware/qemu_fw_cfg/by_name/opt/pib-build/guest/raw
[[ -f $marker && $(tr -d '\000\n' <"$marker") == 1 ]] || { echo 'Guest marker missing.' >&2; exit 1; }
. /etc/os-release
[[ $ID == debian && $VERSION_CODENAME == trixie ]] || { echo 'Debian trixie required.' >&2; exit 1; }
[[ $(findmnt -nro SOURCE /) =~ ^/dev/nvme[0-9]+n[0-9]+p[0-9]+$ ]] || { echo "Guest root must be an NVMe partition." >&2; exit 1; }
[[ ! -e /home/pib/pib-image-stage && ! -e /var/lib/pib-image-build/data ]] || { echo 'Guest contains build data; preserve it and use a clean base.' >&2; exit 1; }
here="$(cd -- "$(dirname -- "$0")" && pwd -P)"
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends \
  ca-certificates curl git python3 python3-yaml zstd xz-utils rsync util-linux fdisk \
  units psmisc kpartx parted dosfstools e2fsprogs qemu-user-static binfmt-support \
  qemu-user-binfmt udev tmux
# This account and Docker daemon exist only in the sealed guest.
if ! id pib >/dev/null 2>&1; then useradd -m -s /bin/bash pib; fi
install -d -m 0755 /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
chmod 0644 /etc/apt/keyrings/docker.asc
echo 'deb [arch=arm64 signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian trixie stable' >/etc/apt/sources.list.d/docker.list
apt-get update
apt-get install -y --no-install-recommends \
  docker-ce=5:29.10.1-1~debian.13~trixie \
  docker-ce-cli=5:29.10.1-1~debian.13~trixie \
  containerd.io=2.4.2-4~debian.13~trixie \
  docker-compose-plugin=5.8.1-1~debian.13~trixie
usermod -aG docker pib
systemctl disable --now docker.service docker.socket
pimod_commit=27a294976825366e1faca7df03deea0cc0a5efe8
pimod_dir=/usr/local/lib/pib-image-build/pimod
if [[ -e $pimod_dir ]]; then
  [[ $(git -C "$pimod_dir" rev-parse HEAD) == "$pimod_commit" ]] || { echo 'PIMOD pin mismatch.' >&2; exit 1; }
else
  install -d /usr/local/lib/pib-image-build
  git init -q "$pimod_dir"
  git -C "$pimod_dir" remote add origin https://github.com/Nature40/pimod.git
  git -C "$pimod_dir" fetch -q --depth 1 origin "$pimod_commit"
  git -C "$pimod_dir" checkout -q --detach FETCH_HEAD
  [[ $(git -C "$pimod_dir" rev-parse HEAD) == "$pimod_commit" ]]
  chmod 0755 "$pimod_dir/pimod.sh"
fi
shrink_commit=a5f9463c01607ab07402c7e75c9cfd4bb3a0e886
shrink_sha=71026f0c02ac099e588a3eb8f70760c1b680aa8ea3acde61a0141fbaeb68c777
install -d -m 0755 /usr/local/lib/pib-kvm-guest
root_device="$(findmnt -nro SOURCE /)"
root_partuuid="$(lsblk -dnro PARTUUID "$root_device")"
[[ "$root_partuuid" =~ ^[[:xdigit:]]+(-[[:xdigit:]]+)+$ ]] || { echo 'Guest root needs a PARTUUID.' >&2; exit 1; }
python3 - "$root_device" "$root_partuuid" <<'PYPROFILE'
import json
from pathlib import Path
import sys
path = Path("/usr/local/lib/pib-kvm-guest/host-profile.json")
layout = {"stage_root": "/home/pib/pib-image-stage",
          "cache_root": "/home/pib/pib-image-stage/cache/downloads",
          "data_root": "/var/lib/pib-image-build/data", "user": "pib", "group": "pib"}
path.write_text(json.dumps({"root_device": sys.argv[1], "root_partuuid": sys.argv[2], "layout": layout}))
path.chmod(0o644)
PYPROFILE
tmp="$(mktemp)"
trap 'rm -f -- "$tmp"' EXIT
curl -fsSL "https://raw.githubusercontent.com/Drewsif/PiShrink/$shrink_commit/pishrink.sh" -o "$tmp"
printf '%s  %s\n' "$shrink_sha" "$tmp" | sha256sum --check --status
install -m 0755 "$tmp" /usr/local/lib/pib-kvm-guest/pishrink-v26.03.16.sh
install -m 0755 "$here/kvm-guest.py" /usr/local/lib/pib-kvm-guest/kvm-guest.py
install -m 0644 "$here/pib-kvm-build.service" /etc/systemd/system/pib-kvm-build.service
systemctl daemon-reload
systemctl enable pib-kvm-build.service
echo 'PIB_KVM_GUEST_PROVISIONED=PASS'
echo 'Shut down this guest and seal its standalone qcow2 as the base image.'

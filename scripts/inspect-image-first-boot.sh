#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat <<'EOF'
Usage: bash scripts/inspect-image-first-boot.sh [--lines N] [--ollama-url URL]

Inspect the current image's first-boot state without modifying the device.
Run on the booted Pi. Some journals and status files may require sudo.
EOF
}

lines=80
ollama_url='http://127.0.0.1:11434'
while (($#)); do
  case "$1" in
    --lines)
      (($# >= 2)) || { usage >&2; exit 2; }
      lines=$2; shift 2 ;;
    --ollama-url)
      (($# >= 2)) || { usage >&2; exit 2; }
      ollama_url=${2%/}; shift 2 ;;
    --help|-h) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
  esac
done
[[ "$lines" =~ ^[1-9][0-9]{0,3}$ ]] || { echo 'Invalid --lines (1–9999).' >&2; exit 2; }
[[ "$ollama_url" =~ ^http://(127\.0\.0\.1|localhost)(:[0-9]{1,5})?$ ]] \
  || { echo 'Use a local HTTP Ollama base URL.' >&2; exit 2; }

echo '== identity and boot =='
date --iso-8601=seconds
hostname
findmnt -nro SOURCE,FSTYPE,OPTIONS /
cat /proc/sys/kernel/random/boot_id
systemd-analyze time 2>&1 || true

echo '== system state =='
systemctl is-system-running 2>&1 || true
systemctl --failed --no-legend 2>&1 || true
for unit in NetworkManager docker containerd ollama pib-e2-first-boot display-manager; do
  printf '%s: ' "$unit"
  systemctl show "$unit.service" -p LoadState -p ActiveState -p SubState -p ExecMainStatus --value 2>&1 \
    | paste -sd ' ' - || true
done

echo '== PIB first-boot state =='
for path in /var/lib/pib-e2-image/firstboot-complete /var/lib/pib-e2-image/firstboot-failed; do
  if [[ -r "$path" ]]; then printf 'PRESENT %s\n' "$path"; sed -n '1,20p' "$path"
  else printf 'ABSENT_OR_UNREADABLE %s\n' "$path"; fi
done
if [[ -r /var/lib/pib-e2-image/firstboot-network.txt ]]; then
  cat /var/lib/pib-e2-image/firstboot-network.txt
fi
if [[ -r /var/log/pib-e2-firstboot.log ]]; then tail -n "$lines" /var/log/pib-e2-firstboot.log
else echo 'FIRSTBOOT_LOG=ABSENT_OR_UNREADABLE'; fi

echo '== Ollama API/model state =='
if tags="$(curl -fsS --max-time 5 "$ollama_url/api/tags")"; then
  printf '%s' "$tags" | python3 -c 'import json,sys; d=json.load(sys.stdin); print("OLLAMA_API=READY"); [print("MODEL="+m.get("name","")) for m in d.get("models",[])]'
else
  echo 'OLLAMA_API=UNAVAILABLE'
fi

echo '== network state =='
nmcli radio all 2>&1 || true
nmcli -t -f DEVICE,TYPE,STATE device status 2>&1 || true
ip -br address 2>&1 || true
ip route 2>&1 || true

echo '== current boot service journal =='
journalctl -b -u ollama.service -u pib-e2-first-boot.service --no-pager -o short-monotonic -n "$lines" 2>&1 || true

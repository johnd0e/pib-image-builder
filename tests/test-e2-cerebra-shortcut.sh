#!/usr/bin/env bash
set -euo pipefail

finalize=recipe/pib-e2-finalize
preflight=recipe/pib-e2-image-preflight
grep -Fqx 'cat >/home/pib/Desktop/Cerebra.desktop <<'"'"'DESKTOP'"'"'' "$finalize"
grep -Fqx 'Exec=/home/pib/.local/bin/pib-cerebra-launch' "$finalize"
grep -Fq -- '--app="$url"' "$finalize"
grep -Fq -- '--password-store=basic' "$finalize"
if grep -Fq -- '--kiosk' "$finalize"; then
  echo 'Cerebra must use app mode.' >&2
  exit 1
fi
grep -Fq 'chmod 0755 /home/pib/.local/bin/pib-cerebra-launch /home/pib/Desktop/Cerebra.desktop' "$finalize"
grep -Fq 'Cerebra.desktop' "$preflight"
if grep -Fq '/home/pib/.config/autostart/pib-cerebra.desktop' "$finalize"; then
  echo 'Cerebra must not be added to desktop autostart.' >&2
  exit 1
fi
echo 'Cerebra app shortcut checks passed.'

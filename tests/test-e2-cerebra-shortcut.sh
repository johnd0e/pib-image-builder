#!/usr/bin/env bash
set -euo pipefail

finalize=recipe/pib-e2-finalize
preflight=recipe/pib-e2-image-preflight
grep -Fq 'Type=Link' "$finalize"
grep -Fqx 'URL=pib-cerebra://open' "$finalize"
grep -Fqx 'Exec=/home/pib/.local/bin/pib-cerebra-launch %u' "$finalize"
grep -Fqx 'MimeType=x-scheme-handler/pib-cerebra;' "$finalize"
grep -Fq 'chmod 0644 /home/pib/Desktop/Cerebra.desktop' "$finalize"
grep -Fq -- '--app="$url"' "$finalize"
grep -Fq -- '--password-store=basic' "$finalize"
grep -Fq -- '--start-maximized' "$finalize"
grep -Fq 'x-scheme-handler/pib-cerebra=pib-cerebra.desktop' "$preflight"
if grep -Fq '/home/pib/.config/autostart/pib-cerebra.desktop' "$finalize"; then
  echo 'Cerebra must not be added to desktop autostart.' >&2
  exit 1
fi
# Exercise the exact MIME registration code used by the image finalizer.
temporary=$(mktemp -d)
trap 'rm -rf -- "$temporary"' EXIT
sed -n "/<<'PY_MIME'/,/^PY_MIME$/p" "$finalize" | sed '1d;$d' >"$temporary/register.py"
printf '%s\n' '[Default Applications]' 'text/plain=editor.desktop' \
  'x-scheme-handler/pib-cerebra=old.desktop' '[Added Associations]' 'text/plain=editor.desktop' >"$temporary/mimeapps.list"
python3 "$temporary/register.py" "$temporary/mimeapps.list"
cp "$temporary/mimeapps.list" "$temporary/first"
python3 "$temporary/register.py" "$temporary/mimeapps.list"
cmp "$temporary/first" "$temporary/mimeapps.list"
grep -qx 'text/plain=editor.desktop' "$temporary/mimeapps.list"
grep -qx 'x-scheme-handler/pib-cerebra=pib-cerebra.desktop' "$temporary/mimeapps.list"
python3 "$temporary/register.py" "$temporary/new.list"
grep -qx 'x-scheme-handler/pib-cerebra=pib-cerebra.desktop' "$temporary/new.list"
echo 'Cerebra app shortcut checks passed.'

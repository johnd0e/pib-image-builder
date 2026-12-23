#!/usr/bin/env bash
set -Eeuo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
mkdir "$tmp/bin"
export PATH="$tmp/bin:$PATH" PROBE_STATE="$tmp/state"
cat >"$tmp/bin/systemctl" <<'EOF'
#!/usr/bin/env bash
echo "$*" >>"$PROBE_STATE.systemctl"
EOF
cat >"$tmp/bin/curl" <<'EOF'
#!/usr/bin/env bash
count=0
[[ ! -f "$PROBE_STATE" ]] || read -r count <"$PROBE_STATE"
count=$((count + 1))
echo "$count" >"$PROBE_STATE"
if [[ "${PROBE_MODE:-ready}" == never || "$count" -lt 3 ]]; then exit 7; fi
printf 'HTTP/1.0 200 OK\r\nX-PIB-Catalog-Format: 2\r\n'
EOF
printf '#!/usr/bin/env bash\nexit 0\n' >"$tmp/bin/sleep"
chmod +x "$tmp/bin/"*
bash "$root/scripts/restart-image-http.sh" | grep -Fx 'IMAGE_HTTP_READY=PASS attempt=3'
grep -Fx 'restart pib-e2-image-http.service' "$PROBE_STATE.systemctl"
rm "$PROBE_STATE"
if PROBE_MODE=never bash "$root/scripts/restart-image-http.sh" >"$tmp/output" 2>&1; then
  echo 'Expected readiness failure' >&2
  exit 1
fi
grep -F 'IMAGE_HTTP_READY=FAIL' "$tmp/output"
[[ "$(cat "$PROBE_STATE")" == 20 ]]
echo 'IMAGE_HTTP_READINESS_TEST=PASS'

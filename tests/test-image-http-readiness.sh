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
cat >"$tmp/bin/python3" <<'EOF'
#!/usr/bin/env bash
case "$2" in
  check-http-storage) exit 0 ;;
  http-port) [[ "${FAIL_PORT:-}" != true ]] || exit 1; echo 9123 ;;
  *) exit 1 ;;
esac
EOF
cat >"$tmp/bin/curl" <<'EOF'
#!/usr/bin/env bash
[[ "$*" == *"http://127.0.0.1:9123/healthz"* ]] || exit 2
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
grep -Fx 'restart pib-image-http.service' "$PROBE_STATE.systemctl"
rm "$PROBE_STATE.systemctl"
if FAIL_PORT=true bash "$root/scripts/restart-image-http.sh" >"$tmp/output" 2>&1; then
  echo 'Expected invalid port failure' >&2
  exit 1
fi
if grep -q '^restart ' "$PROBE_STATE.systemctl"; then
  echo 'Service restarted before port validation' >&2
  exit 1
fi
rm "$PROBE_STATE"
if PROBE_MODE=never bash "$root/scripts/restart-image-http.sh" >"$tmp/output" 2>&1; then
  echo 'Expected readiness failure' >&2
  exit 1
fi
grep -F 'IMAGE_HTTP_READY=FAIL' "$tmp/output"
[[ "$(cat "$PROBE_STATE")" == 20 ]]
echo 'IMAGE_HTTP_READINESS_TEST=PASS'

#!/usr/bin/env bash
set -Eeuo pipefail

if (($#)); then
  echo 'Usage: sudo bash scripts/restart-image-http.sh' >&2
  exit 2
fi

project="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
python3 "$project/scripts/host-settings.py" check-http-storage
systemctl daemon-reload
systemctl restart pib-image-http.service
http_port="$(python3 "$project/scripts/host-settings.py" http-port)"
for attempt in {1..20}; do
  if headers="$(curl --fail --silent --connect-timeout 1 --max-time 2 \
    --dump-header - --output /dev/null "http://127.0.0.1:$http_port/healthz" 2>/dev/null)" \
    && grep -iq '^X-PIB-Catalog-Format: 2' <<<"$headers"; then
    printf 'IMAGE_HTTP_READY=PASS attempt=%s\n' "$attempt"
    exit 0
  fi
  if ((attempt < 20)); then sleep 1; fi
done
echo 'IMAGE_HTTP_READY=FAIL service did not return the expected catalog format' >&2
systemctl status pib-image-http.service --no-pager --full >&2 || true
exit 1

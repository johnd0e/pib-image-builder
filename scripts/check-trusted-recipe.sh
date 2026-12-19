#!/usr/bin/env bash
set -Eeuo pipefail

project="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
selector=/usr/local/libexec/pib-e2-trusted-recipe
[[ -f "$selector" && ! -L "$selector" && "$(stat -c '%U:%G:%a' "$selector")" == root:root:755 ]] \
  || { echo 'HOST_PREFLIGHT_FAIL trusted recipe selector is missing or unsafe' >&2; exit 1; }
temporary="$(mktemp -d)"
trap 'rm -rf -- "$temporary"' EXIT
python3 "$project/scripts/host-settings.py" render-tree "$project/recipe" "$temporary/recipe"
python3 - "$temporary" <<'PY'
import hashlib
import json
from pathlib import Path
import sys

root = Path(sys.argv[1])
files = [{"path": "recipe/" + item.name, "sha256": hashlib.sha256(item.read_bytes()).hexdigest()}
         for item in sorted((root / "recipe").iterdir()) if item.is_file()]
(root / "manifest.json").write_text(json.dumps({"files": files}), encoding="utf-8")
PY
if ! "$selector" select "$temporary/manifest.json" >/dev/null; then
  echo 'HOST_PREFLIGHT_FAIL trusted recipe is stale; refresh host helpers from the trusted checkout.' >&2
  exit 1
fi
echo 'HOST_TRUSTED_RECIPE=PASS'

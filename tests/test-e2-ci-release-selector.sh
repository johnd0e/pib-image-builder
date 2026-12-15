#!/bin/bash
set -euo pipefail

recipe_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../recipe" && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
releases="$tmp/releases"
runs="$tmp/runs"
mkdir -p "$releases" "$runs/20261210T100000Z-v0.7.20-1234" "$runs/20261210T100001Z-v0.7.20-1235"
run_id=20261210T100000Z-v0.7.20-1234
prepared_run_id=20261210T100001Z-v0.7.20-1235
run_dir="$runs/$run_id"
for fixture_run_id in "$run_id" "$prepared_run_id"; do
  fixture_run_dir="$runs/$fixture_run_id"
  cat >"$fixture_run_dir/build-lock.json" <<EOF
{"schema_version":1,"state":"prepared","run_id":"$run_id","software_version":"v0.7.20","release_match":"same_tag_in_both_repositories","variants":["pib4advanced","pib4edu","pib5advanced","pib5edu","pib5museum"],"sources":{"pib-backend":{"tag":"v0.7.20"},"cerebra":{"tag":"v0.7.20"}}}
EOF
  python3 - "$fixture_run_dir/build-lock.json" "$fixture_run_id" <<'PY'
import json, sys
from pathlib import Path
path = Path(sys.argv[1])
lock = json.loads(path.read_text(encoding="utf-8"))
lock["run_id"] = sys.argv[2]
path.write_text(json.dumps(lock), encoding="utf-8")
PY
  (cd "$fixture_run_dir" && sha256sum build-lock.json > build-lock.json.sha256)
done
printf '%s\n' "$run_id" >"$releases/v0.7.20.run"
printf '%s\n' "$run_id" >"$releases/v0.7.20.prepared.run"

actual="$(bash "$recipe_dir/pib-e2-resolve-release-run" v0.7.20 "$releases" "$runs")"
[[ "$actual" == "$run_id" ]]
prepared_actual="$(bash "$recipe_dir/pib-e2-resolve-release-prepared-run" v0.7.20 "$releases" "$runs")"
[[ "$prepared_actual" == "$run_id" ]]
printf '%s\n' "$prepared_run_id" >"$releases/v0.7.20.prepared.run"
recovered_actual="$(bash "$recipe_dir/../scripts/resolve-release-recovery.sh" v0.7.20 "$releases" "$runs")"
[[ "$recovered_actual" == "$run_id" ]] || { echo 'Release-ready run must take precedence over a prepared-only marker.' >&2; exit 1; }
rm "$releases/v0.7.20.run"
recovered_actual="$(bash "$recipe_dir/../scripts/resolve-release-recovery.sh" v0.7.20 "$releases" "$runs")"
[[ "$recovered_actual" == "$prepared_run_id" ]] || { echo 'Prepared marker must be selected when release-ready marker is absent.' >&2; exit 1; }
rm "$releases/v0.7.20.prepared.run"
recovered_actual="$(bash "$recipe_dir/../scripts/resolve-release-recovery.sh" v0.7.20 "$releases" "$runs")"
[[ -z "$recovered_actual" ]] || { echo 'Missing release markers must request fresh preparation.' >&2; exit 1; }
printf '%s\n' "$run_id" >"$releases/v0.7.20.run"
printf '%s\n' "$run_id" >"$releases/v0.7.20.prepared.run"

# Release tags automatically build only pib5edu, so a valid release-ready run may contain that one variant.
python3 - "$run_dir/build-lock.json" <<'PY'
import json, sys
from pathlib import Path
path = Path(sys.argv[1])
lock = json.loads(path.read_text(encoding="utf-8"))
lock["variants"] = ["pib5edu"]
path.write_text(json.dumps(lock), encoding="utf-8")
PY
(cd "$run_dir" && sha256sum build-lock.json > build-lock.json.sha256)
[[ "$(bash "$recipe_dir/pib-e2-resolve-release-run" v0.7.20 "$releases" "$runs")" == "$run_id" ]]

python3 - "$run_dir/build-lock.json" <<'PY'
import json, sys
from pathlib import Path
path = Path(sys.argv[1])
lock = json.loads(path.read_text(encoding="utf-8"))
lock["variants"] = ["pib5advanced"]
path.write_text(json.dumps(lock), encoding="utf-8")
PY
(cd "$run_dir" && sha256sum build-lock.json > build-lock.json.sha256)
if bash "$recipe_dir/pib-e2-resolve-release-run" v0.7.20 "$releases" "$runs" >/dev/null 2>&1; then
  echo 'Release tag without pib5edu was accepted.' >&2
  exit 1
fi
if bash "$recipe_dir/pib-e2-resolve-release-prepared-run" v0.7.20 "$releases" "$runs" >/dev/null 2>&1; then
  echo 'Prepared release marker without pib5edu was accepted.' >&2
  exit 1
fi

if bash "$recipe_dir/pib-e2-resolve-release-run" v0.7.21 "$releases" "$runs" >/dev/null 2>&1; then
  echo 'Missing release marker was accepted.' >&2
  exit 1
fi
if bash "$recipe_dir/pib-e2-resolve-release-prepared-run" v0.7.21 "$releases" "$runs" >/dev/null 2>&1; then
  echo 'Missing prepared release marker was accepted.' >&2
  exit 1
fi

printf '%s\n' "$run_id" >"$releases/v0.7.21.run"
if bash "$recipe_dir/pib-e2-resolve-release-run" v0.7.21 "$releases" "$runs" >/dev/null 2>&1; then
  echo 'Mismatched marker version was accepted.' >&2
  exit 1
fi
printf '%s\n' "$run_id" >"$releases/v0.7.21.prepared.run"
if bash "$recipe_dir/pib-e2-resolve-release-prepared-run" v0.7.21 "$releases" "$runs" >/dev/null 2>&1; then
  echo 'Mismatched prepared marker version was accepted.' >&2
  exit 1
fi

echo 'E2 CI release selector checks passed.'

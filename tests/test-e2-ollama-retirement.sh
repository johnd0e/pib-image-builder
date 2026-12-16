#!/usr/bin/env bash
set -Eeuo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
script="$root/recipe/pib-e2-acquire-ollama"
awk "/^current_stage='resolve_ollama_policy'/ { copy=1 } copy { print }" "$script" >"$tmp/discovery.sh"
[[ -s "$tmp/discovery.sh" ]]
mkdir -p "$tmp/backend/tests/unit" "$tmp/backend/setup/ollama" "$tmp/run"
git -C "$tmp/backend" init -q
cat >"$tmp/backend/tests/unit/test_qwen_removal_retirement.py" <<'EVIDENCE'
"""fresh setup skips Ollama/Qwen"""
assert not (REPO_ROOT / "setup/ollama/Modelfile").exists()
EVIDENCE
git -C "$tmp/backend" add tests/unit/test_qwen_removal_retirement.py
write_lock() {
  printf '%s\n' '{"schema_version":1,"state":"base-os-prepared","run_id":"test","software_version":"v0.7.22","sources":{"pib-backend":{"commit":"test-commit"}}}' >"$tmp/run/build-lock.json"
}
discover() (
  run_dir="$tmp/run"
  backend="$tmp/backend"
  lock_file="$run_dir/build-lock.json"
  die() { echo "$*" >&2; exit 1; }
  source "$tmp/discovery.sh"
)
write_lock
discover >"$tmp/output"
python3 - "$tmp/run" <<'PYTEST'
import hashlib, json, sys
from pathlib import Path
run = Path(sys.argv[1])
lock = json.loads((run / "build-lock.json").read_text())
raw = (run / "ollama.json").read_bytes()
manifest = json.loads(raw)
assert lock["state"] == "ollama-prepared"
assert lock["ollama"]["status"] == manifest["status"] == "retired"
assert lock["ollama"]["manifest_sha256"] == hashlib.sha256(raw).hexdigest()
assert manifest["source_commit"] == "test-commit"
assert not (run / "inputs").exists()
PYTEST
write_lock
rm "$tmp/run/ollama.json"
printf 'FROM example:latest\n' >"$tmp/backend/setup/ollama/Modelfile"
if discover >"$tmp/output" 2>&1; then
  echo 'A release requiring Ollama must be refused.' >&2
  exit 1
fi
rm "$tmp/backend/setup/ollama/Modelfile" "$tmp/backend/tests/unit/test_qwen_removal_retirement.py"
if discover >"$tmp/output" 2>&1; then
  echo 'Unknown upstream policy must be refused.' >&2
  exit 1
fi
if grep -Eq 'adduser.*ollama|/var/lib/ollama' "$root/recipe/pib-e2-os-packages"; then
  echo 'Retired Ollama must not create an OS account or data directory.' >&2
  exit 1
fi
echo 'E2_OLLAMA_DISCOVERY_TEST=PASS'

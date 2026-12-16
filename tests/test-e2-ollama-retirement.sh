#!/usr/bin/env bash
set -Eeuo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
script="$root/recipe/pib-e2-acquire-ollama"
# Exercise the exact discovery branch without requiring ARM64 or network access.
awk '/^if \[\[ ! -e "\$modelfile"/ {copy=1} /^model="\$\(python3/ {copy=0} copy {print}' "$script" >"$tmp/discovery.sh"
[[ -s "$tmp/discovery.sh" ]]
mkdir -p "$tmp/backend/tests/unit" "$tmp/backend/setup/ollama" "$tmp/run"
git -C "$tmp/backend" init -q
cat >"$tmp/backend/tests/unit/test_qwen_removal_retirement.py" <<'EVIDENCE'
"""fresh setup skips Ollama/Qwen"""
assert not (REPO_ROOT / "setup/ollama/Modelfile").exists()
EVIDENCE
git -C "$tmp/backend" add tests/unit/test_qwen_removal_retirement.py
cat >"$tmp/run/build-lock.json" <<'LOCK'
{"state":"base-os-prepared","run_id":"test","software_version":"v0.7.22","sources":{"pib-backend":{"commit":"test-commit"}}}
LOCK
run_dir="$tmp/run" backend="$tmp/backend" lock_file="$tmp/run/build-lock.json" modelfile="$tmp/backend/setup/ollama/Modelfile" \
  bash "$tmp/discovery.sh" >"$tmp/output"
python3 - "$tmp/run" <<'PY'
import hashlib, json, sys
from pathlib import Path
run = Path(sys.argv[1])
lock = json.loads((run / "build-lock.json").read_text())
manifest_bytes = (run / "ollama.json").read_bytes()
manifest = json.loads(manifest_bytes)
assert lock["state"] == "ollama-prepared"
assert lock["ollama"]["status"] == manifest["status"] == "retired"
assert lock["ollama"]["manifest_sha256"] == hashlib.sha256(manifest_bytes).hexdigest()
assert manifest["source_commit"] == "test-commit"
assert not (run / "inputs").exists()
PY
rm "$tmp/backend/tests/unit/test_qwen_removal_retirement.py"
touch "$tmp/backend/setup/ollama/Modelfile"
printf 'FROM example:latest\n' >"$tmp/backend/setup/ollama/Modelfile"
run_dir="$tmp/run" backend="$tmp/backend" lock_file="$tmp/run/build-lock.json" modelfile="$tmp/backend/setup/ollama/Modelfile" \
  bash "$tmp/discovery.sh"
echo 'E2_OLLAMA_DISCOVERY_TEST=PASS'

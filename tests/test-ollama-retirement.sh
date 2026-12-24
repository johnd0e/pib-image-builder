#!/usr/bin/env bash
set -Eeuo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
script="$root/recipe/pib-acquire-ollama"
awk "/^current_stage='resolve_ollama_policy'/ { copy=1 } copy { print }" "$script" >"$tmp/discovery.sh"
[[ -s "$tmp/discovery.sh" ]]
mkdir -p "$tmp/backend/setup/ollama" "$tmp/run"
git -C "$tmp/backend" init -q
printf '# installer fixture\n' >"$tmp/backend/setup/setup-pib.sh"
git -C "$tmp/backend" add setup/setup-pib.sh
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
rm "$tmp/backend/setup/ollama/Modelfile"
printf '%s\n' 'run_step "Install Ollama qwen-fast" install_ollama_qwen_fast' >"$tmp/backend/setup/setup-pib.sh"
if discover >"$tmp/output" 2>&1; then
  echo 'An active Ollama step without a Modelfile must be refused.' >&2
  exit 1
fi
printf '# installer fixture\n' >"$tmp/backend/setup/setup-pib.sh"
if (grep() { return 2; }; discover) >"$tmp/output" 2>&1; then
  echo 'A grep error must be refused.' >&2
  exit 1
fi
grep -Fq 'could not inspect upstream installer' "$tmp/output"
rm "$tmp/backend/setup/setup-pib.sh"
if discover >"$tmp/output" 2>&1; then
  echo 'Unknown upstream policy must be refused.' >&2
  exit 1
fi
if grep -Eq 'adduser.*ollama|/var/lib/ollama' "$root/recipe/pib-os-packages"; then
  echo 'Retired Ollama must not create an OS account or data directory.' >&2
  exit 1
fi
echo 'PIB_IMAGE_OLLAMA_DISCOVERY_TEST=PASS'

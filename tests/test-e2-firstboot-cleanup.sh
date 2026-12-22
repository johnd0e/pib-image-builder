#!/usr/bin/env bash
set -Eeuo pipefail
repo_root="$(cd -- "$(dirname -- "$0")/.." && pwd -P)"
script="$repo_root/recipe/pib-e2-first-boot"
fixture="$(mktemp -d)"
trap 'rm -rf -- "$fixture"' EXIT

# Check the actual cleanup function against an isolated archive.
sed -n '/^cleanup_startup_archive() {/,/^}/p' "$script" >"$fixture/cleanup.sh"
grep -q '^cleanup_startup_archive()' "$fixture/cleanup.sh"
source "$fixture/cleanup.sh"
archive="$fixture/containers.tar"
printf 'test' >"$archive"
cleanup_startup_archive
[[ ! -e "$archive" ]]
cleanup_startup_archive
[[ ! -e "$archive" ]]

# Verify cleanup follows readiness checks and the durable completion marker.
python3 - "$script" <<'PYTHON'
from pathlib import Path
import sys
text = Path(sys.argv[1]).read_text()
complete = text.index('| write_state_atomically "$state/firstboot-complete"')
cleanup = text.index("\ncleanup_startup_archive\n")
assert text.index("wait_for 'Flask API") < text.index("\nsync\n") < complete < cleanup
assert text.index('rm -f -- "$archive"') < text.index('sync -f "${archive%/*}"')
assert text.index('[[ -s "$archive" ]]') < text.index('| write_state_atomically "$repair_journal"')
assert text.index('docker load --input "$archive"') < cleanup
PYTHON
printf 'First-boot cleanup checks passed.\n'

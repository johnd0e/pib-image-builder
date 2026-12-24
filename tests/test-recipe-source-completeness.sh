#!/usr/bin/env bash
set -Eeuo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
python3 - "$repo_root" <<'PY'
import re
import sys
from pathlib import Path

root = Path(sys.argv[1])
recipe = root / "recipe"
finalizer = (recipe / "pib-e2-finalize-inputs").read_text(encoding="utf-8")
apps = (recipe / "pib-e2-build-apps").read_text(encoding="utf-8")
runner_check = (recipe / "pib-e2-check-runner").read_text(encoding="utf-8")
host_preflight = (root / "scripts" / "check-build-host.sh").read_text(encoding="utf-8")
match = re.search(r"^files=\(\n(.*?)^\)", finalizer, re.M | re.S)
if not match:
    raise SystemExit("could not find the immutable recipe file list")
names = set(re.findall(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*$", match.group(1), re.M))
if not names:
    raise SystemExit("immutable recipe file list is empty")
missing = sorted(name for name in names if not (recipe / name).is_file())
if missing:
    raise SystemExit("finalizer references missing checked-in recipe files: " + ", ".join(missing))

template = (recipe / "pib-blockly-e2-locked.Pifile").read_text(encoding="utf-8")
root_mode = template.find("RUN chmod 0755 /")
first_apt = template.find("bootstrap-update apt-get update")
if root_mode < 0 or first_apt < 0 or root_mode > first_apt:
    raise SystemExit("locked Pifile must make the image root searchable before its first APT operation")
if "Persistent build-lock tmpfiles rule" not in runner_check or "Shared E2 build lock" not in runner_check:
    raise SystemExit("runner preflight must verify the cross-boot shared build lock before any image build")
if "21474836480" in runner_check or "allow-low-space-for-cleanup" in runner_check or "minimum_cleanup_space_bytes" in host_preflight:
    raise SystemExit("cleanup preflight must not use an arbitrary free-space floor")
if "107374182400" not in runner_check or "cleanup-raw \"$run_id\"" not in host_preflight:
    raise SystemExit("normal capacity must be enforced after explicit guarded cleanup")
if "python3 -m pip install --break-system-packages --ignore-installed --no-cache-dir \\\n  --retries 10 --resume-retries 10 --timeout 120 \\" not in apps:
    raise SystemExit("application Python installs must retry both connection failures and incomplete downloads")
references = set(re.findall(r"@@RECIPE_DIR@@/([A-Za-z0-9][A-Za-z0-9._-]*)", template))
unlocked = sorted(references - names)
if unlocked:
    raise SystemExit("locked Pifile references files not frozen by finalizer: " + ", ".join(unlocked))
print(f"E2_RECIPE_SOURCE_COMPLETENESS_PASS files={len(names)} locked_pifile_refs={len(references)}")
PY

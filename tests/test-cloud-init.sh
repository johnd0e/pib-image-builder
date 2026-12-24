#!/usr/bin/env bash
set -Eeuo pipefail
repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
python3 - "$repo_root" <<'PYTHON'
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

root = Path(sys.argv[1])
source = (root / "recipe/pib-e2-configure-base").read_text()
start = source.index("# Raspberry Pi OS Trixie can list")
snippet = source[start:].split("<<'PYTHON'\n", 1)[1].split("\nPYTHON", 1)[0]
with tempfile.TemporaryDirectory() as temporary:
    config = Path(temporary) / "cloud.cfg"
    config.write_text("cloud_final_modules:\n  - scripts_user\n  - netplan_nm_patch\n  - final_message\nother: netplan_nm_patch\n")
    code = snippet.replace("'/etc/cloud/cloud.cfg'", repr(str(config)))
    subprocess.run([sys.executable, "-c", code], check=True)
    first = config.read_text()
    assert yaml.safe_load(first) == {
        "cloud_final_modules": ["scripts_user", "final_message"],
        "other": "netplan_nm_patch",
    }
    subprocess.run([sys.executable, "-c", code], check=True)
    assert config.read_text() == first
print("Cloud-init module cleanup checks passed.")
PYTHON

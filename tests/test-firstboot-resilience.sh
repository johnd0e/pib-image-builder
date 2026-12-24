#!/usr/bin/env bash
set -Eeuo pipefail
repo_root="$(cd -- "$(dirname -- "$0")/.." && pwd -P)"
python3 "$repo_root/tests/test-firstboot-resilience.py"

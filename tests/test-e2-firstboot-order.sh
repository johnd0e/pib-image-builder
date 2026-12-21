#!/usr/bin/env bash
set -Eeuo pipefail
repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
python3 - "$repo_root" <<'PYTHON'
from pathlib import Path
import sys
root = Path(sys.argv[1])
unit = (root / "recipe/pib-e2-first-boot.service").read_text().splitlines()
assert "WantedBy=cloud-init.target" in unit
assert "WantedBy=multi-user.target" not in unit
after = next(line for line in unit if line.startswith("After=")).split("=", 1)[1].split()
wants = next(line for line in unit if line.startswith("Wants=")).split("=", 1)[1].split()
assert "cloud-final.service" in after and "cloud-init.target" not in after
assert "cloud-init.target" not in wants
assert "docker.service" in after and "docker.service" in wants
parity = (root / "recipe/pib-e2-install-parity-services").read_text()
assert "line = 'WantedBy=cloud-init.target'" in parity
print("First-boot unit ordering checks passed.")
PYTHON

# Exercise systemd's actual transaction ordering where available.
if ! command -v systemd-analyze >/dev/null 2>&1; then
  echo 'systemd-analyze unavailable; transaction fixture skipped.'
  exit 0
fi
fixture="$(mktemp -d)"
trap 'rm -rf -- "$fixture"' EXIT
cat >"$fixture/multi-user.target" <<'UNIT'
[Unit]
Description=Fixture multi-user
Wants=cloud-init.target
Before=cloud-init.target
UNIT
cat >"$fixture/cloud-init.target" <<'UNIT'
[Unit]
Description=Fixture cloud-init
After=multi-user.target
Wants=cloud-final.service
UNIT
cat >"$fixture/cloud-final.service" <<'UNIT'
[Unit]
Description=Fixture cloud-final
After=multi-user.target
[Service]
Type=oneshot
ExecStart=/bin/true
UNIT
for unit in docker.service docker_cleaner.service pib-e2-wifi-radio-first-boot.service; do
  printf '[Unit]\nDescription=Fixture %s\n[Service]\nType=oneshot\nExecStart=/bin/true\n' "$unit" >"$fixture/$unit"
done
cp "$repo_root/recipe/pib-e2-first-boot.service" "$fixture/pib-e2-first-boot.service"
sed -i 's|^ExecStart=.*|ExecStart=/bin/true|' "$fixture/pib-e2-first-boot.service"
mkdir "$fixture/cloud-init.target.wants"
ln -s ../pib-e2-first-boot.service "$fixture/cloud-init.target.wants/pib-e2-first-boot.service"
cat >"$fixture/pib-deployment-recovery.service" <<'UNIT'
[Unit]
Description=Fixture deployment recovery
After=pib-e2-first-boot.service docker.service
[Service]
Type=oneshot
ExecStart=/bin/true
UNIT
ln -s ../pib-deployment-recovery.service "$fixture/cloud-init.target.wants/pib-deployment-recovery.service"
if ! SYSTEMD_UNIT_PATH="$fixture:" systemd-analyze verify --man=no "$fixture/multi-user.target" "$fixture/cloud-init.target" "$fixture/pib-e2-first-boot.service" >"$fixture/verify.log" 2>&1; then
  cat "$fixture/verify.log" >&2
  exit 1
fi
if grep -qi 'ordering cycle' "$fixture/verify.log"; then
  cat "$fixture/verify.log" >&2
  exit 1
fi
# Recreate the old multi-user installation and require systemd to detect its cycle.
rm -- "$fixture/cloud-init.target.wants/pib-e2-first-boot.service" "$fixture/cloud-init.target.wants/pib-deployment-recovery.service"
mkdir "$fixture/multi-user.target.wants"
ln -s ../pib-e2-first-boot.service "$fixture/multi-user.target.wants/pib-e2-first-boot.service"
sed -i 's/cloud-final.service/cloud-init.target/' "$fixture/pib-e2-first-boot.service"
SYSTEMD_UNIT_PATH="$fixture:" systemd-analyze verify --man=no "$fixture/multi-user.target" >"$fixture/old.log" 2>&1 || true
grep -qi 'ordering cycle' "$fixture/old.log" || {
  echo 'The old first-boot ordering cycle was not detected.' >&2
  cat "$fixture/old.log" >&2
  exit 1
}
echo 'Systemd transaction ordering checks passed.'

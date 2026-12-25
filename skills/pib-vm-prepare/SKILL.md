---
name: pib-vm-prepare
description: Prepare and verify an ARM64 KVM host for disposable PIB image boot tests.
---

# Prepare the boot-test environment

1. Read [the boot-test guide](../../docs/image-boot-test.md). Identify the ARM64 host,
   checkout and private job parent. Use the existing builder runner where available.
2. Run `python3 scripts/boot-test-check-host.py --job-parent JOB_PARENT` on the host.
   Require `BOOT_HOST=PASS`. Report missing tools, KVM permissions or space.
3. For a new host, have the operator install the Debian packages listed in the
   guide and grant the runner access to /dev/kvm. Recheck after changes.
4. The boot runner creates its kernel kit and disposable disk automatically.
   No persistent guest, physical SD card, or host Docker reconfiguration is needed.
   Continue with [the boot-test skill](../pib-vm-boot-test/SKILL.md).

---
name: pib-vm-boot-test
description: Run and verify a built PIB image's first boot on a disposable ARM64 KVM guest.
---

# Test a built image

- Identify the immutable build run and the image variant. For a local run, obtain the exact compressed image and its expected SHA-256. Verify host readiness with the [preparation skill](../pib-vm-prepare/SKILL.md).
- Follow the [boot-test guide](../../docs/image-boot-test.md) to dispatch **Test PIB image boot**. Supply the variant to select the intended candidate. For a local run, use `python3 scripts/boot-test-run.py --image IMAGE --sha256 EXPECTED_SHA256 --job NEW_JOB --timeout 3300` with a new private job directory.
- Follow the run to completion. Record the candidate, test mode, and terminal result. Require successful completion and `PIB_BOOT_TEST=PASS` for VM acceptance. Use diagnostic mode to capture startup state and report its result separately. Use the guide for the scope of VM acceptance.
- On failure, review the workflow result and the private `console.log` and `qemu.log` when available. Preserve the logs and use the guide's cleanup procedure for stopped jobs. Confirm the original run has ended before starting a retry.

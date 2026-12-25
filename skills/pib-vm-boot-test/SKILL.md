---
name: pib-vm-boot-test
description: Run and verify a built PIB image's first boot on a disposable ARM64 KVM guest.
---

# Test a built image

1. Follow [the boot-test guide](../../docs/image-boot-test.md). Identify the exact
   candidate image and build run. Check host readiness with the
   [preparation skill](../pib-vm-prepare/SKILL.md).
2. On the builder, run `python3 scripts/boot-test-run.py --image IMAGE --sha256 EXPECTED_SHA256 --job NEW_JOB
   --timeout 3300`, or dispatch **Test PIB image boot** for the immutable run ID.
   Use a new private job directory. Follow the run to its terminal result.
3. Require `PIB_BOOT_TEST=PASS`. This checks the first-boot completion marker,
   service status and the local Cerebra HTTP endpoint. Diagnostic mode only
   captures state and does not establish a pass.
4. On failure inspect the private console.log and qemu.log, plus the workflow
   result. Do not retry a still-running job. Preserve logs, clean stopped
   temporary files through the documented cleanup path, and report the exact
   candidate and result. The source image remains unchanged.

---
name: pib-vm-prepare
description: Check an ARM64 KVM host before running disposable PIB image boot tests.
---

# Prepare the boot-test host

- Use the builder's ARM64 Linux runner when available. Identify the checkout, the account that will run QEMU, and a private job parent.
- Follow the [boot-test guide](../../docs/image-boot-test.md) for host packages, KVM access, package repositories, and storage. Create the private job parent if needed.
- From the checkout, run `python3 scripts/boot-test-check-host.py --job-parent JOB_PARENT` as the account that will run the test.
- Continue to the [boot-test skill](../pib-vm-boot-test/SKILL.md) after the checker exits successfully with `BOOT_HOST=PASS`. For a failure, report the failed checks, resolve them using the guide, and rerun the checker under the same account.

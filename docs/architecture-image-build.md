# ADR: Build on the official Desktop image

## Decision

Patch a verified official Raspberry Pi OS Desktop ARM64 image with PIMOD and
the versioned E2 recipe. Preserve the Pi boot layout and Desktop base. Prepare
shared application assets and container archives during the build; load the
archives and start the pinned Compose profile on first boot without pulling
or building. Keep device identity and operator credentials outside the shared
image.

The implementation is in `recipe/pib-blockly-e2-locked.Pifile`,
`recipe/pib-e2-acquire-*`, `recipe/pib-e2-build-apps`,
`recipe/pib-e2-first-boot` and `recipe/pib-e2-image-preflight`. Run locks
record source commits and input identities. See [recipe maintenance](maintaining-image-recipe.md)
and [installer parity](installer-parity.md).

## Alternatives

| Route | Assessment |
| --- | --- |
| Official Desktop + PIMOD | Chosen. Retains the upstream boot and Desktop base while expressing modifications as a repeatable recipe. Physical E1 boots and subsequent E2 builds demonstrate feasibility; individual clean offline acceptance results still require their own evidence. PIMOD needs loop mounts, QEMU/chroot support and a prepared build host. |
| VM install and disk export | Could reuse more of the live installer and prepopulate runtime state. A generic ARM64 guest or emulated board does not by itself prove Pi 5 boot portability. First prove a clean exported Desktop disk boots on physical Pi 5 with a marker. Treat acceleration and export portability as separate questions. |
| Complete offline installer | Could move more work to first boot. Requires a complete local dependency closure and increases first-boot work. Revisit if essential steps cannot safely run during image construction. No full alternative acceptance is claimed. |
| Physical install and capture | Can provide a useful reference for runtime state. Capturing a configured machine also requires sanitation of identity, credentials and transient state; it is not the maintained reproducible build path. |
| pi-gen / rpi-image-gen | Both are candidates for a more fundamental OS build. They require maintaining or validating Desktop and boot-profile parity. No replacement build has been established by the historical investigation. |
| Docker store preseed | Could reduce first-boot import time, but couples the image to Docker/containerd storage format and versions. Local archives are the current approach. Compare identical images, Docker versions, storage backends, disk size and measured readiness before changing it. |

## Evidence and reconsideration

The historical E1 experiment booted on a physical Pi 5 but initially lacked
the Docker CLI, so it did not prove full offline acceptance. Later E2
investigations exposed OCI identity and model-access defects; repaired cards
are evidence of recovery, not clean acceptance. The old Ollama experiments
do not establish a current dependency: recent upstream releases retired it.
See [dependency lifecycle](dependency-lifecycle-policy.md).

Reconsider the decision when measured first-boot time, an unworkable chroot
operation, or an upstream Desktop/boot change creates a concrete blocker.
Compare alternatives on the same release, variant, hardware and storage.
Record image hashes, source revisions, first and second offline boot results,
readiness time and any intervention. Keep hypotheses separate from observed
results; a static preflight is not a hardware boot test.

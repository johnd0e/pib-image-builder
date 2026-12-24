# Image builder and standard PIB installer

## Maintaining this record

Use the [recipe maintenance guide](maintaining-image-recipe.md) and
[release parity skill](../skills/pib-release-parity/SKILL.md) for each upstream
version, including releases that need no recipe change or image build.

1. Review the backend installer, its invoked helpers, the paired Cerebra source,
   and the relevant Compose profiles, units and assets against the locked
   Pifile and recipe. Update the reviewed baseline below in place with the
   full commits and the result. Record the exact build pins when they differ
   and review any source differences.
2. Keep each active adaptation with its reason and an evidence link. Keep
   unresolved gaps with the check that would close them. Remove resolved gaps,
   superseded decisions and per-release step tables. Use Git history for
   earlier comparisons and the linked guides for procedures.
3. State what the review, preflight or device test actually establishes.
   Tie candidate-specific evidence to the build and source revisions.

## Latest upstream review

The recorded source review covers the v0.7.25 default Docker installation on
Raspberry Pi OS Trixie/ARM64, including Smart Chats and direct LLM. Use the
reviewed `main` commits as the starting point for the next upstream comparison.

| Repository | Reviewed `main` commit | Commit tagged `v0.7.25` |
| --- | --- | --- |
| pib-backend | [d60b3218c059e62e17505860d2bffc3fb5fb5239](https://github.com/pib-rocks/pib-backend/commit/d60b3218c059e62e17505860d2bffc3fb5fb5239) | [16209dac2376a25826f019adbfe55acd0b6ef053](https://github.com/pib-rocks/pib-backend/commit/16209dac2376a25826f019adbfe55acd0b6ef053) |
| Cerebra | [67b32827c74a23023bc0a83b6268d44410a1cadd](https://github.com/pib-rocks/cerebra/commit/67b32827c74a23023bc0a83b6268d44410a1cadd) | [4c7ecb10d5ca6727f5475169564c1c45f02be3b9](https://github.com/pib-rocks/cerebra/commit/4c7ecb10d5ca6727f5475169564c1c45f02be3b9) |

Each reviewed commit has the same source tree as its release tag. Existing
recipe paths cover the Cerebra launcher, the `pib4edu` model alias and the
revised WirePlumber configuration. Compose startup runs the pinned database
seed, and the selected application sources carry the joint, Blockly and
Hermes changes. The comparison found no additional recipe change. Each build
lock records the exact commits and assets used for that image.

## Deliberate differences and adaptations

- **Build inputs and profiles.** Freeze the hardware variant and Smart Chats
  choice in the build. Resolve and stage the corresponding source, Compose
  images and assets before flash so the device can start offline. Acquire
  models through the pinned installer, including its robot-model bundle alias.
  Both voice model payloads are required for an image even though the live
  installer can continue after a Whisper provisioning failure.
  [Asset acquisition](../recipe/pib-e2-acquire-assets),
  [recipe maintenance](maintaining-image-recipe.md).
- **System settings and network.** Use the pinned helpers for persistent
  settings, full KMS and ROS setup. Apply APT retries and timeouts in the build
  and let the target's IPv6 routes determine IPv4 preference at first boot.
  Initialize host-IP files to loopback so offline startup can proceed. The
  NetworkManager dispatcher refreshes them when network state changes. Leave
  Wi-Fi credentials to device provisioning.
  [App setup](../recipe/pib-e2-build-apps),
  [host-IP dispatcher](../recipe/99-pib-e2-update-ip),
  [device identity](device-identity.md).
- **Power.** Omit `avoid_warnings=2` and `force_turbo=1` to preserve under-voltage
  diagnostics and avoid raising power demand. [App setup](../recipe/pib-e2-build-apps).
- **Updates and recovery.** Stage the pinned update, cleanup and display units
  with scoped privileges for the update watchdog. First boot writes the two
  revision records used by the update API. When the pinned release supplies
  recovery support, first boot also records the resolved Compose deployment
  and enables recovery after readiness.
  [Service installation](../recipe/pib-e2-install-parity-services),
  [first-boot implementation](../recipe/pib-e2-first-boot).
- **Desktop.** Use a non-executable Cerebra link and URI handler to avoid the
  PCManFM launch prompt. Prefer the pinned installer launcher when the backend
  provides it, with the embedded fallback for older source. Keep a separate
  readiness-triggered Hardware IDs launcher in the desktop session. Set
  generic browser defaults for an empty or Chromium/browser-choice default on
  first boot. The Chromium basic password store mirrors the installer for
  Trixie compatibility and carries a credential-protection trade-off.
  [Recipe maintenance](maintaining-image-recipe.md#steps-added-or-adapted-for-an-image),
  [finalizer](../recipe/pib-e2-finalize).
- **Package scope.** Follow the default Docker installer's package scope by
  refreshing APT metadata and installing required packages without a general
  OS upgrade. The host Node.js toolchain installed
  by the live installer is outside the runtime scope of these prebuilt
  containers. Releases requiring local Ollama/Qwen fall outside the supported
  image scope. [OS package setup](../recipe/pib-e2-os-packages),
  [dependency policy](dependency-lifecycle-policy.md).

## Primary group for installer services

The recipe assigns `pib` as the primary group after creating or renaming the
UID 1000 account. This avoids inherited base-image groups conflicting with
upstream service units that specify `Group=pib`. Image preflight checks the
account and group. [Base configuration](../recipe/pib-e2-configure-base),
[image preflight](../recipe/pib-e2-image-preflight).

## Cloud-init compatibility on Trixie

The recipe removes the unsupported `netplan_nm_patch` entry from the final
module list to prevent degraded cloud-init status on affected base images.
Preflight checks the parsed list and Raspberry Pi NoCloud seed configuration.
Verify Imager network customization on the target.
[Base configuration](../recipe/pib-e2-configure-base),
[image preflight](../recipe/pib-e2-image-preflight).

## Installation image size

Stage the pinned ARM64 container images as a single local archive and defer
import to first boot. This avoids distributing the same images as both an
archive and imported layers. The target needs space for both during import.
The image starts Compose with `--no-build --pull never` and removes the
temporary archive after recording readiness.
[First-boot operator guide](first-boot.md),
[first-boot implementation](../recipe/pib-e2-first-boot).

## Open gaps

- **Base watchdog.** The standard installer disables an existing
  `watchdog.service`. The image has no matching explicit action. Inspect the
  selected base and candidate for an enabled legacy daemon before deciding
  whether the recipe needs an adaptation.
  [Reviewed installer](https://github.com/pib-rocks/pib-backend/blob/d60b3218c059e62e17505860d2bffc3fb5fb5239/setup/setup-pib.sh#L1589-L1616).
- **Build reproducibility.** `marimo>=0.10.0` allows different versions to
  resolve. Smart Chats builds fetch a mutable Hermes installer URL and record
  the script hash as provenance. Reproducible resolution requires immutable
  inputs for the script, resulting CLI and Python dependencies.
  [App setup](../recipe/pib-e2-build-apps),
  [dependency policy](dependency-lifecycle-policy.md).

## Validation limits

Source review establishes what the pinned code implements. Preflight checks
the disk layout, files, service configuration and image-specific contracts.
First-boot readiness adds observations from the running deployment. It checks
service startup and includes the vendored Blockly source check and, for a
configured SQLite URI, the database file and mode check. Confirming a
database write requires a separate functional check.
[Image preflight](../recipe/pib-e2-image-preflight),
[first-boot implementation](../recipe/pib-e2-first-boot).

On disposable hardware, compare a clean image and a standard installation
with matched revisions, variant and profile. Verify an initial and repeat boot
offline, Imager network customization and host-IP updates, desktop links and
browser defaults, update/recovery and display services, and actual motion,
OAK USB access, audio, voice and power behavior. Record the run ID, image hash,
source commits, hardware, software profile and any manual changes. A repair
on a flashed card provides evidence for that repaired deployment only.
[First-boot operator guide](first-boot.md),
[recipe maintenance](maintaining-image-recipe.md#when-the-upstream-installer-changes).

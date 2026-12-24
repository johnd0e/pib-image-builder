# Maintaining the image recipe from the PIB installer

The [architecture decision](architecture-image-build.md) explains the chosen
build route and the evidence needed to reconsider it.

## Current process

The selected `pib-backend` release is the reference for installation behavior. The matching Cerebra release supplies the frontend. The image recipe is maintained in this repository; no tool currently translates `setup-pib.sh` into a Pifile automatically.

1. `pib-e2-resolve-version` resolves the release tags to commits and records them in the run lock. Preparation fetches the source trees and input assets.
2. `pib-e2-acquire-assets` invokes the pinned `setup/setup-pib.sh --models` and the selected hardware variant's robot-model installer. Container images and the base OS are acquired separately.
3. `pib-blockly-e2-locked.Pifile` defines the image build order. The renderer fills in paths from the prepared run. `pib-e2-os-packages`, `pib-e2-configure-base`, `pib-e2-build-apps`, and `pib-e2-finalize` perform the build-time work. The app helper sources selected upstream helpers for ROS and display settings and adapts operations that need a live system.
4. `pib-e2-first-boot` loads the prepared container images and starts the offline profile. Preflight checks the resulting image. The lock, recipe manifest and build plan record the selected inputs and recipe hashes.

## Principles for installer parity

Use the selected standard installer's functions and helpers wherever they can
run safely in the image build or on the target. Source definition-only helpers
when available. Adapt live operations explicitly, and defer decisions that
depend on the robot's network or session until the target is running.

Compare the recipe with the installer and its invoked helpers when selecting
a release. Record intentional differences and unresolved gaps in the
[parity document](installer-parity.md). Add image-specific checks only when
there is a demonstrated need. Routine comparison does not require duplicating
installer checks in preflight or first boot.

The current build plan records the recipe and selected policies. A general declarative dependency resolver remains [backlog work](backlog.md).

## Steps added or adapted for an image

See [installer parity and reasons for differences](installer-parity.md) for
the decision record and acceptance boundaries.

The ordinary installer configures a running Pi. The image builder also owns the disk image lifecycle and prepares an offline first boot. The following table records the current mapping.

| Image step | Difference from the running installer | Owner |
| --- | --- | --- |
| Resolve and freeze inputs | Pin backend and Cerebra commits, base OS, container identities, assets and recipe hashes for an immutable run. | `pib-e2-resolve-version`, `pib-e2-acquire-*`, `pib-e2-finalize-inputs` |
| Build the root filesystem | Apply the Pifile to the base disk image with PIMOD and a private mount namespace. Install OS packages and configure the offline filesystem, adapting live-system operations. | `pib-blockly-e2-locked.Pifile`, `pib-e2-os-packages`, `pib-e2-configure-base`, `pib-e2-build-apps` |
| Configure Chromium and Cerebra | Install Chromium through APT and mirror the installer's `--password-store=basic` desktop override for Trixie. Install the non-executable PR-2449 desktop link and user-local URI handler targeting /usr/local/bin/pib-cerebra, a symlink to the selected backend launcher or the embedded PR-2449 fallback. Keep the image-specific readiness launcher for Hardware IDs. App mode does not guarantee kiosk fullscreen. | `pib-e2-os-packages`, `pib-e2-finalize`, `pib-e2-image-preflight` |
| Prepare offline startup | Stage container archives, model assets, service units and first-boot logic. On the device, load and verify the pinned images, start Compose without pulling or building, and check readiness. | `pib-e2-acquire-containers`, `pib-e2-finalize`, `pib-e2-first-boot` |
| Validate the disk | Check filesystem integrity, partitions, configuration, services and variant-specific settings. Shrink the common image and validate each selected variant. | `pib-build-e2-locked-variants`, `pib-e2-image-preflight`, PiShrink |
| Publish the artifact | Compress the image, record checksums and provenance, publish the verified image to the LAN catalog and generate the Imager manifest. A release workflow uploads the manifest without replacing release notes. | `pib-build-e2-locked-variants`, `.github/workflows/pib-image-builder.yml` |

The finalizer uses the selected backend's Cerebra launcher when its installer defines and calls the desktop shortcut step and the launcher is present. It checks the launcher with Bash before installing it. Older backend releases use the embedded PR-2449 launcher. The build log records the selected source. This capability check supports shallow checkouts and cherry-picked implementations.

The image recipe provides a manual Cerebra shortcut and opens System / Hardware IDs once after successful first startup in the PIB desktop session. The Chromium basic password-store setting mirrors the installer.

For each upstream change, identify whether it affects ordinary installation behavior, an image-only step, or both. Preserve the image-only safeguards when updating the upstream mapping.

## When the upstream installer changes

Use the [PIB release parity skill](../skills/pib-release-parity/SKILL.md) when
reviewing a new release and updating the recipe.

1. Compare the last documented installer review with the current upstream Git
   revisions, even if no image has been built. Resolve main and the latest
   release tags for backend and Cerebra. Review the exact build pins too when
   they differ from main. Start with `setup/setup-pib.sh`, follow changed
   sourced or invoked helpers, then inspect Compose files, package lists,
   service units and variant-specific assets. For example, in a backend clone
   run `git diff OLD_COMMIT NEW_COMMIT -- setup docker-compose.yaml`.
2. Map each relevant change to its owner in the image builder. Update acquisition for changed assets, the OS or app helper for installation changes, and first-boot logic for runtime changes. Preserve hardware-variant behavior and the offline first-boot contract.
3. Classify dependencies as required, disabled or retired. Remove obsolete installation, data, service and readiness paths. Follow the [dependency lifecycle policy](dependency-lifecycle-policy.md). Add a focused adapter only for a demonstrated incompatibility. Record the upstream revision and evidence when a decision depends on them.
4. Add or adjust focused tests for changed behavior and run the applicable checks from [portable builder validation](portable-builder-validation.md). Check shell syntax and LF-only bytes for changed Bash files. Review the diff for unexpected side effects.
5. On the dedicated build host, prepare the new release or fork a prepared run after a recipe-only fix. Inspect the build, preflight and publication results. A fork keeps the old source inputs and freezes the current recipe; use a new version preparation when source inputs change. Record any unresolved physical acceptance checks separately.

Do not run the full interactive installer on a production Pi to infer its behavior. Review the pinned source and its helpers first, then validate the image in the dedicated build environment. Changes to the installer that do not affect the image profile need no builder change; record the reason in the change description.

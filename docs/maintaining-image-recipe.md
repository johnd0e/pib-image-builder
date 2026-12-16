# Maintaining the image recipe from the PIB installer

## Current process

The selected `pib-backend` release is the reference for installation behavior. The matching Cerebra release supplies the frontend. The image recipe is maintained in this repository; no tool currently translates `setup-pib.sh` into a Pifile automatically.

1. `pib-e2-resolve-version` resolves the release tags to commits and records them in the run lock. Preparation fetches the source trees and input assets.
2. `pib-e2-acquire-assets` invokes the pinned `setup/setup-pib.sh --models` and the selected hardware variant's robot-model installer. Container images and the base OS are acquired separately.
3. `pib-blockly-e2-locked.Pifile` defines the image build order. The renderer fills in paths from the prepared run. `pib-e2-os-packages`, `pib-e2-configure-base`, `pib-e2-build-apps`, and `pib-e2-finalize` perform the build-time work. The app helper sources selected upstream helpers for ROS and display settings and adapts operations that need a live system.
4. `pib-e2-first-boot` loads the prepared container images and starts the offline profile. Preflight checks the resulting image. The lock, recipe manifest and build plan record the selected inputs and recipe hashes.

The current build plan records the recipe and selected policies. A general declarative dependency resolver remains [backlog work](backlog.md).

## When the upstream installer changes

1. Compare the old and new pinned backend tags and the corresponding Cerebra tags. Start with `setup/setup-pib.sh`, follow changed sourced or invoked helpers, then inspect Compose files, package lists, service units and variant-specific assets. For example, in a backend clone run `git diff OLD_TAG NEW_TAG -- setup docker-compose.yaml`.
2. Map each relevant change to its owner in the image builder. Update acquisition for changed assets, the OS or app helper for installation changes, and first-boot logic for runtime changes. Preserve hardware-variant behavior and the offline first-boot contract.
3. Classify dependencies as required, disabled or retired. Remove obsolete installation, data, service and readiness paths. Follow the [dependency lifecycle policy](dependency-lifecycle-policy.md). Add a focused adapter only for a demonstrated incompatibility. Record the upstream revision and evidence when a decision depends on them.
4. Add or adjust focused tests for changed behavior and run the applicable `tests/test-e2-*.sh` checks and `tests/test-workflow-dispatch.sh`. Check shell syntax and LF-only bytes for changed Bash files. Review the diff for unexpected side effects.
5. On the dedicated build host, prepare the new release or fork a prepared run after a recipe-only fix. Inspect the build, preflight and publication results. A fork keeps the old source inputs and freezes the current recipe; use a new version preparation when source inputs change. Record any unresolved physical acceptance checks separately.

Do not run the full interactive installer on a production Pi to infer its behavior. Review the pinned source and its helpers first, then validate the image in the dedicated build environment. Changes to the installer that do not affect the image profile need no builder change; record the reason in the change description.

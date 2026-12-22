# Image builder and standard PIB installer

## Scope

The reference is the selected backend release's `setup/setup-pib.sh`, its
invoked helpers and Compose configuration, together with the paired Cerebra
release. Compare the pinned revisions in each build lock. Inspect the built
candidate and perform physical acceptance separately.

## Primary group for installer services

The pinned installer services specify `Group=pib`. Raspberry Pi OS can
provide an existing UID 1000 account with a different primary group. The
image recipe creates the `pib` group when needed and assigns it as the
primary group of `pib` after account creation or renaming. Image preflight
checks the account and group IDs before accepting the image.

## Cloud-init compatibility on Trixie

Cloud-init reports degraded status when its final-module list names a module
the base image does not provide. The recipe removes the unsupported
`netplan_nm_patch` entry, and preflight checks the parsed list. Other
cloud-init modules and the Raspberry Pi NoCloud configuration remain in
place. Verify Imager network customization during physical acceptance.

## Installation image size

The build stages the pinned ARM64 Docker images as one local archive at
`/opt/pib-e2/oci/containers.tar` and defers importing them until first boot.
This keeps a populated Docker image store out of the installation image and
avoids shipping the same images both as an archive and as imported layers.
The Pi imports the archive offline and starts the pinned Compose profiles
without pulling images or building them. The target needs free space for the
imported layers while the archive is still present.

See the [first-boot operator guide](first-boot.md) for on-device progress,
diagnostic commands, and recovery steps.

## First-boot display

The desktop autostarts an LXTerminal window while first boot is incomplete.
It presents the current startup step, elapsed time, imported image count, and
the last imported image in a readable form. The timer continues while the first
large image is loading. The full technical log remains in
/var/log/pib-e2-firstboot.log. The window closes eight seconds after readiness
and waits for Enter on failure. The display requires the PIB desktop session.
Headless boots continue logging normally.

After all readiness checks pass, first boot records completion and removes
the temporary containers.tar archive from /opt/pib-e2/oci. The OCI manifest
and build evidence remain. Failed attempts retain the archive for retry.
Interrupted cleanup is retried on the next boot.

## First-boot recovery

See the [first-boot operator guide](first-boot.md#recover-from-failure) for diagnosis, retry behavior, and recovery steps. The image's first-boot service checks the local image IDs and platforms and probes whether Docker can create containers from them. It journals repairable missing layers before reimporting from the pinned archive, so a later attempt can resume an interrupted repair. The completion marker is written atomically after flushing imported data. Deployment recovery waits for that marker, and first boot can run again to finish archive cleanup if interrupted.

## Deliberate differences and adaptations

| Area | Image behavior and reason | Source / verification |
| --- | --- | --- |
| Offline first boot | Resolve and stage source, assets and ARM64 container images during the build. Load and verify the local images and start Compose without pulling or building. The regular installer can use the network on the target. | `recipe/pib-e2-acquire-containers`, `recipe/pib-e2-first-boot`, image preflight and lock manifests |
| Hardware and profiles | Freeze the selected variant and Smart Chats setting in the run. Apply the corresponding service and asset selection. The installer selects these on a live device. | `recipe/pib-e2-select-variants`, `recipe/pib-e2-first-boot`, build lock |
| System integration | Install version-matched update, cleanup and display units, udev rules and audio settings during image construction. Adapt live-session operations to first boot or user session. | `recipe/pib-e2-build-apps`, `recipe/pib-e2-configure-base`, `recipe/pib-e2-finalize` |
| Privileges | Avoid leaving a broad passwordless installer sudo rule in the image. Install only the required scoped permissions. | `recipe/pib-e2-configure-base`, `recipe/pib-e2-image-preflight` |
| Power | Omit `avoid_warnings=2` and `force_turbo=1` even where an installer uses them. Power warnings help diagnose inadequate supply, and forcing turbo can increase power demand. | Check display settings in `recipe/pib-e2-build-apps` and boot configuration in preflight |
| Desktop | Supply the Cerebra desktop shortcut with Chromium app mode. App mode does not guarantee kiosk fullscreen. Chromium's basic password store is a compatibility choice with a credential-protection trade-off. | `recipe/pib-e2-finalize`, `recipe/pib-e2-os-packages`, `tests/test-e2-cerebra-shortcut.sh` |
| Network identity | Keep Wi-Fi available and leave user credentials to first-boot customization. A reusable image must not contain operator Wi-Fi credentials. | `recipe/pib-e2-enable-wifi-radio-first-boot`, first-boot service |
| Retired dependencies | Follow the selected upstream release. Omit the local Ollama/Qwen runtime and model when the selected release does not require them. Check the release evidence and expected absence. | [Dependency lifecycle policy](dependency-lifecycle-policy.md), `recipe/pib-e2-acquire-ollama`, `recipe/pib-e2-image-preflight` |
| Build lifecycle | Create, shrink, validate, compress and publish a disk image with provenance and a LAN Imager manifest. The ordinary installer configures an existing running system. | `recipe/pib-build-e2-locked-variants`, `scripts/create-release-manifest.py` |

## Runtime integration parity

These are source-level mappings. A passing image preflight and an offline
hardware boot provide different kinds of evidence.

| Integration | Why and how the image handles it | Check |
| --- | --- | --- |
| Updates and Docker cleanup | The live installer enables cleanup, update watchdog/check and display units. The image installs the release-matched units and helpers and enables them offline. Deployment recovery is conditional on the upstream files being available. | `recipe/pib-e2-configure-base`, `recipe/pib-e2-image-preflight`; verify unit behavior on the device. |
| Marimo | Preserve the notebook service and install its Python dependency during construction so first boot needs no package download. The current package constraint is `marimo>=0.10.0`, so exact build-time resolution may vary. | `recipe/pib-e2-build-apps`, `recipe/pib-e2-first-boot`; first boot waits on port 2718. |
| Smart Chats and voice | The installer offers direct LLM mode. The image freezes the selected Smart Chats profile, installs Hermes only when enabled and selects Compose profiles accordingly. The pinned voice health check runs after containers start and skips absent voice services. | `recipe/pib-e2-build-apps`, `recipe/pib-e2-first-boot`; verify each selected profile. |
| Audio | Copy the release's WirePlumber volume and ReSpeaker configuration into the target user's home. Live audio settings require a user session and connected hardware. | `recipe/pib-e2-build-apps`, `recipe/pib-e2-audio-defaults`, `recipe/pib-e2-audio-defaults.service`; verify actual audio on hardware. |
| OAK and Tinkerforge | Stage the upstream USB access rule and install Tinkerforge packages during image construction. Device access and audio/display behavior require attached hardware for acceptance. | `recipe/pib-e2-os-packages`, `recipe/pib-e2-image-preflight`; check the OAK udev rule. |
| Desktop assets | Copy the animated eyes and PIB data link and provide a Cerebra shortcut. The recipe also opens System / Hardware IDs once after first-start readiness in the PIB desktop session. | `recipe/pib-e2-finalize`, `tests/test-e2-cerebra-shortcut.sh`; verify the desktop session on hardware. |

## Source comparison and open gaps

The comparison against backend `v0.7.24` covers the default Docker installation
path and the locked image recipe. The build lock identifies the actual commits
used for each image.

| Installer behavior | Image handling |
| --- | --- |
| Wi-Fi power saving, IPv4 precedence and audio OOM protection | The build invokes the pinned installer's persistent settings functions. Live interface and systemd reload operations are deferred to normal boot. |
| OS package updates | Refresh APT metadata and install required packages in `recipe/pib-e2-os-packages`, following the default Docker installer without a general OS upgrade. The legacy local installer has a separate upgrade step. |
| APT network resilience | The build installs retries and timeouts without forcing IPv4. First boot invokes the pinned helper again using the target's actual IPv6 routes. |
| Vendored Blockly | The installer checks `custom-blocks.ts`. Compare the pinned source and payload during recipe maintenance. |
| Database permissions | The installer checks the configured SQLite file in the running Flask container. The image waits for Flask readiness. The two checks provide different evidence. |

The recipe sources the pinned ROS and display helpers, installs the matching
service units, and starts the pinned Compose profiles after importing local
images. It avoids live desktop and audio operations during construction.
Source comparison identifies missing actions without duplicating installer
checks in image preflight or first boot.

Physical acceptance should compare effective settings and service behavior on
a standard installation and an image of the same release and hardware
variant. Record the image hash, source commits and any manual changes.

## Validation limits

Static preflight establishes file and configuration contracts. It does not
prove peripheral behavior, desktop readiness, power stability or successful
offline boot. Live acceptance must record the image hash, run ID, source
commits, hardware and any manual repairs. Build-time package resolution can
still vary; see the dependency lifecycle policy for reproducibility limits.

## Updating the comparison

1. Compare pinned upstream installer revisions and invoked helpers, Compose
   files and variant assets.
2. Map each relevant change to acquisition, image configuration or first boot.
   Record the reason for an intentional difference and its evidence.
3. Run focused tests and image preflight. Record physical acceptance separately.
   Use [the recipe maintenance guide](maintaining-image-recipe.md) for the full
   change procedure.

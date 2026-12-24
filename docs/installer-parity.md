# Image builder and standard PIB installer

## Latest upstream review — v0.7.24 to v0.7.25

Reviewed the backend from
[e1e3e241](https://github.com/pib-rocks/pib-backend/commit/e1e3e241f07d4b47c78c7fa77fcef66e74341435)
to [d60b3218](https://github.com/pib-rocks/pib-backend/commit/d60b3218c059e62e17505860d2bffc3fb5fb5239).
The previous documented installer audit names v0.7.24. For Cerebra, the
comparison uses its matching v0.7.24 tag
[54d9afbe](https://github.com/pib-rocks/cerebra/commit/54d9afbe00350e208e0126d8ab6c3c44c6cb26b8)
and [67b32827](https://github.com/pib-rocks/cerebra/commit/67b32827c74a23023bc0a83b6268d44410a1cadd).
The earlier audit did not record a Cerebra commit, so the matching tag is the
comparison baseline. Both current main trees match their v0.7.25 tags. This is
a source review independent of image build or release publication.

| Change | Image recipe disposition |
| --- | --- |
| Cerebra desktop shortcut and launcher | `pib-e2-finalize` already detects and copies the selected backend launcher, registers the non-executable link and preserves the separate Hardware IDs readiness launcher. The embedded fallback remains for source trees without the helper. |
| Robot model for pib4edu | The installer aliases its bundle to pib5edu and reads the bundle's pinned hash. `pib-e2-acquire-assets` already resolves aliases and calls the pinned installer with `PIB_ROBOT_MODEL_SKIP_DB=1` for each variant. |
| Joint bindings and motor parameters | The new backend includes pib4edu bindings and updated left-arm parameters. The pinned Compose command runs `seed_db` on startup, which now also reconciles existing databases. No separate image-side seed is required. |
| ReSpeaker and HDMI matching | The updated POSIX-compatible WirePlumber configuration is copied from the pinned backend by `pib-e2-build-apps`. |
| Hermes profile handling | The model parsing and profile-cloning fixes are in the pinned backend client. They require the updated backend code, with no additional image configuration identified. |
| Blockly and Cerebra generator changes | The changed joint directions are application code supplied by the selected backend and Cerebra revisions. No separate recipe copy is maintained. |

No additional recipe adaptation was identified for this delta. The existing
alias and launcher tests cover the relevant selection paths. Static review
does not establish physical joint motion, audio matching or desktop behavior
on a robot. Validate those separately with the selected image and hardware.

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

## Source audit: default Docker setup at v0.7.24

Compared [setup-pib.sh](https://github.com/pib-rocks/pib-backend/blob/e1e3e241f07d4b47c78c7fa77fcef66e74341435/setup/setup-pib.sh),
[docker_install.sh](https://github.com/pib-rocks/pib-backend/blob/e1e3e241f07d4b47c78c7fa77fcef66e74341435/setup/installation_scripts/docker_install.sh)
and their invoked helpers with the locked Pifile, recipe helpers and first-boot
script. This is a source review of the default Docker path, including the
Smart Chats and direct-LLM branches. The lock remains authoritative for other
releases. Hardware acceptance is still required.

### Intentional adaptations

| Area | Comparison and reason |
| --- | --- |
| Desktop | `move_setup_files` writes Cerebra.html and PIB data links. `pib-e2-finalize` supplies the data link and a Cerebra URI shortcut using a registered Chromium app handler. It starts maximized with window borders and opens System / Hardware IDs once after readiness. The non-executable Type=Link avoids PCManFM's application-launch prompt. Its user-local URI handler invokes /usr/local/bin/pib-cerebra, a symlink to the launcher under /usr/local/lib/pib-e2, copied from the selected backend when available or supplied by the embedded PR-2449 fallback; a physical click was confirmed on the repaired robots. Hardware IDs retains the image-specific readiness launcher. |
| Account | The installer units specify `Group=pib`. `pib-e2-configure-base` creates and assigns that group after the base image's account is renamed. This prevents inherited `pi` group names from breaking the units. |
| Package updates | The default Docker path installs required packages after refreshing APT metadata. The recipe no longer runs a general `apt-get upgrade`; the legacy local path has its own upgrade. |
| Offline startup | The installer pulls or builds Compose images on the device. The recipe stages ARM64 images and source, then imports and verifies them at first boot with pulls and builds disabled. The archive is removed after readiness. |
| Host settings | The recipe sources the pinned `set_system_settings.sh` definitions for persistent settings and defers route-dependent APT settings to first boot. It avoids live interface and service operations inside the image. Power-warning suppression and forced turbo remain omitted as described above. |
| Service recovery | The image installs the pinned units, adapts deployment recovery to wait for first-boot completion, and records the resolved Compose configuration after readiness. The live installer starts services on the running host. |
| Hardware and audio | The build freezes the variant, stages model assets and installs Tinkerforge and udev rules. WirePlumber files are staged in the user's home; live audio application requires a user session and hardware. |
| Smart Chats | Both paths support direct LLM mode. The image installs Hermes only for the enabled profile and defers provider credentials to the operator. |

### Follow-up findings

| Finding | Evidence and disposition |
| --- | --- |
| Update command | finalize links `/usr/local/bin/update-pib` to the pinned installer command. |
| Database permissions | First boot checks the configured SQLite file and reports its mode in the running Flask container, matching the installer. This check does not prove a write succeeds. |
| Browser default | finalize selects Chromium when registered as a Debian alternative. First boot sets the XDG browser handler for empty or browser-choice defaults, preserving other choices. |
| API revision facts | First boot writes the backend and Cerebra revision JSON files after readiness. The channel is release for a matching exact tag and unknown otherwise. |
| Vendored Blockly | First boot checks the same required source file as the installer. |
| Hermes view | First boot runs the pinned `check-view` when Smart Chats is enabled. |
| Host Node.js | The image uses prebuilt containers and does not explicitly provision the host Node.js toolchain used for development and tests. |
| Hermes version selection | Both paths fetch the upstream installer. The image records its script hash but does not pin the installer or resulting CLI to an immutable release. The dependency policy remains open. |

Static review does not establish a successful boot, service recovery, browser
association or peripheral operation. Verify those on a disposable device using
the same release and hardware profile as the standard installation.

## Step coverage at v0.7.24

The following maps the active Raspberry Pi OS Trixie/ARM64 Docker path at
backend e1e3e241 to the image. Step names refer to setup/setup-pib.sh and
setup/installation_scripts/docker_install.sh at the linked revision above.
“Mapped” describes source-level coverage. It does not imply hardware acceptance.

| Installer step | Image stage and assessment |
| --- | --- |
| Generate locale en_US.UTF-8 | configure-base generates the locale and sets LANG; check LC_ALL at runtime if required. |
| Configure host network resilience | build-apps applies persistent Wi-Fi power-save and IPv4 precedence settings and APT retry/timeouts. First boot resolves the target IPv6 route for APT. The live helper also reloads NetworkManager and changes the active Wi-Fi interface when available. |
| Remove unused default software | Ubuntu Noble only; not applicable to Pi OS. |
| Disable power notifications | Pi only. build-apps calls the pinned display settings; the image deliberately omits avoid_warnings=2 and force_turbo=1. The installer also disables an existing watchdog daemon; no equivalent explicit action was found. Check the base image for an enabled watchdog. |
| Install system packages | os-packages installs Git, curl, GPG, SSH and YAML. The installer also installs host Node.js when absent. The image does not explicitly install the NodeSource toolchain. This affects host development and tests, not prebuilt container startup. No general apt-get upgrade in the Docker path. |
| Install Chromium | os-packages installs Chromium; finalize writes the password-store desktop override. Installer also selects the x-www-browser alternative when registered and sets HTML/HTTP/HTTPS defaults only for an empty or browser-choice default. The recipe selects the registered alternative and sets browser-choice XDG defaults on first boot. The Cerebra handler is separate. |
| Clone repositories | prepare-payload stages the locked backend and Cerebra checkouts, including Git metadata. The installer resolves paired tags and records installed revision facts after cloning. The recipe records image provenance and writes .update/pib-backend.revision.json and .update/cerebra.revision.json after readiness. |
| Provision curated OAK models | acquire-assets runs the pinned setup --models with a verified release asset when supported and stages the model store. Provisioning is common to variants. |
| Provision whisper model | acquire-assets invokes the same --models path with a local destination and downloads enabled at build time. The installer treats failure as nonfatal; image preparation requires its selected payload. |
| Provision supertone model | The same acquisition stages the pinned model into the voice data tree. Installer aborts on failure. |
| Install Ollama qwen-fast | The installer can skip by variant; current supported image locks require the retired dependency policy. Releases requiring Ollama are rejected. This is a scope restriction, not general installer parity. |
| Install pib Python packages | build-apps installs the pinned SDK and editable capability/MCP/memory packages in system Python. Compare import behavior with the running services on hardware. |
| Put ~/.local/bin on PATH | build-apps writes the profile.d entry. |
| Install Hermes CLI | build-apps installs and configures Hermes only with Smart Chats enabled. Direct LLM skips it. The upstream installer URL remains mutable; the fetched script hash is recorded. |
| Install Luxonis udev rules | install-parity-services writes the USB vendor rule. Attached-device access requires hardware verification. |
| Seed minimal Home Assistant config | finalize installs the pinned configuration into the persistent homeassistant directory. |
| Install ROS 2 Jazzy | build-apps sources ros_jazzy_install.sh as root on the Trixie/ARM64 image. It installs the Rospian key/repository and ROS base when absent, configures bashrc, installs individual colcon/ament packages and builds datatypes in the user's overlay. Existing ROS skips base installation but rebuilds datatypes. Other distributions/architectures are outside this image path. Verify bashrc ownership and sourcing in the target shell. |
| Install setup files | finalize copies the eyes animation and data link and creates a Cerebra URI link and handler with a maximized Chromium app window retaining window borders. A separate desktop autostart opens System / Hardware IDs once after readiness. The installer creates Cerebra.html and links setup/update-pib.sh as /usr/local/bin/update-pib. The recipe creates the same update command link in finalize. |
| Set up pib Marimo service | build-apps installs Marimo and creates notebooks; install-parity-services installs/enables the pinned unit; first-boot waits for its HTTP endpoint. Installer additionally tests import as pib. |
| Install DB browser | os-packages installs sqlitebrowser. |
| Install Tinkerforge | os-packages installs the signing key, repository, packages, brickd configuration and CPU/Nice override; finalize enables brickd. Installer restarts the running service. |
| Set up IP dispatcher | finalize installs 99-pib-e2-update-ip and initializes both IP files to loopback. Dispatcher refreshes them on network events. The live installer immediately requires a routable IPv4 address. Confirm refresh after networking starts, including offline boot. |
| Adjust system settings | build-apps sources the pinned helper and applies full KMS/display settings, Wi-Fi power-save configuration, IPv4 precedence and PipeWire OOM drop-ins. Live systemctl/nmcli/iw actions are omitted in the chroot. First boot resolves APT IPv4 preference using actual routes; finalize enables SSH. GNOME settings are Ubuntu-only. The installer's Chromium password-store override is staged in finalize. |
| Install WirePlumber volume drop-in | build-apps copies the pinned file to the user's WirePlumber directory. |
| Install WirePlumber ReSpeaker mic array drop-in | build-apps copies the second pinned file. |
| Set default output volume | The user audio-defaults service applies volume and attempts the ReSpeaker profile when the desktop audio session is available. Actual sink and microphone behavior needs hardware verification. |
| Install Cerebra locally | Legacy local path only; not applicable to the Docker image. |
| Docker: Install Docker Engine | os-packages installs pinned Docker/Compose packages. configure-base selects the classic image store for offline import. The live installer skips installation when Docker exists. |
| Docker: Add user pib to docker group | configure-base adds pib to docker and sets its primary group to pib. |
| Docker: Verify vendored pib-blockly | The installer checks the vendored source. The first-boot stage checks the same required source file in the locked checkout. |
| Docker: Set up Hermes view service | Smart Chats only. install-parity-services installs/enables the pinned service; the enabled unit is wanted by docker.service and runs before Docker. The installer also runs apply.sh check-view. First boot runs the pinned check-view after readiness. |
| Docker: Build and start containers | acquire-containers resolves backend profile all and optional hermes plus Cerebra Compose images; first-boot imports and starts them with matching profiles, --no-build and --pull never. Hardware variant and Smart Chats are exported for startup. Registry failure/local-build fallback is intentionally unavailable offline. The image records resolved deployment configuration after readiness. |
| Docker: Set up Docker cleaner service | install-parity-services installs/enables docker_cleaner.service; first boot orders it around startup. Live installer starts it immediately. |
| Docker: Set up update watchdog helper | install-parity-services installs the helper and validates its scoped sudoers rule. |
| Docker: Set up host-side update service | install-parity-services installs update service/path/check units, marker and optional recovery helper/unit. First boot records Compose configuration and enables recovery after readiness. |
| Docker: Set up host-side display web service | install-parity-services installs/enables the display service/path. The live installer starts the path immediately. |
| Docker: Open database permissions | The installer tests the configured database file's existence in the Flask container and reports stat; despite its name it does not chmod the file. Image first boot waits for Flask HTTP readiness. Neither check proves a write succeeds. Verify on a disposable deployment. |
| Verify voice assistant | first-boot runs the pinned voice_healthcheck.sh, including its absent-service handling. |
| Install robot model | acquire-assets runs the pinned robot model installer for the selected variants and stages verified model assets. |
| Clean up | Live installer removes its temporary broad sudo rule; image never grants that rule. Offline first boot removes the OCI archive only after successful readiness. The legacy source deletion does not apply. |

### Helper branches and limits

The default installer selects pib5edu and enables Smart Chats. Its variant
resolver also accepts pib4edu, pib4advanced, pib5advanced and pib5museum.
The image selects a variant per output and sets /etc/pib_hardware_variant;
Smart Chats is frozen in the build lock and /etc/pib_smart_chats.
Both Compose configurations are resolved with the selected release. Verify
hardware-specific behavior on each supported device. The image's direct-LLM
profile omits the Hermes CLI, service and Compose profile.

The system-settings helper enables SSH, reloads systemd, applies persistent
network/audio settings, and conditionally handles Pi display, Trixie browser
and Ubuntu GNOME settings. The image performs persistent operations offline
and enables SSH for boot. Live reloads are unnecessary before the target boots.
The helper preserves full KMS, repairs FKMS if found, or appends KMS if absent.
The image intentionally keeps power warnings and avoids forced turbo.
APT hardening only forces IPv4 when no default IPv6 route exists.

The ROS helper skips unsupported OS/architecture, reuses an existing ROS base,
and always builds the datatype overlay. The image invokes it during construction.
System package availability and unpinned external installers can change.
The standard installer's legacy mode, models-only/verify-only and display-repair
commands are separate operator entry points, not default Docker installation
steps. Image construction uses the models-only entry point for asset staging.

The browser handler in finalize registers only the pib-cerebra URI scheme.
It does not set the generic browser alternative or HTML/HTTP/HTTPS defaults.
The x-www-browser desktop override passes the basic password-store option to
whatever alternative is selected. Verify the alternative and XDG defaults on
a fresh desktop session. The shortcut invokes Chromium explicitly.

The revision-file writer is in [setup-pib.sh, lines 765–905](https://github.com/pib-rocks/pib-backend/blob/e1e3e241f07d4b47c78c7fa77fcef66e74341435/setup/setup-pib.sh#L765-L905). Its clone step calls the writer. The image's first-boot deployment record serves recovery and does not itself write those two API files.

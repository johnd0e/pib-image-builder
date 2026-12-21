# Build host setup

## Read-only SD inspection

The legacy SD inspection helper currently requires an NVMe-root host. For build provisioning, see [Portable host and shared cache](portable-builder.md) for storage identity, account selection and migration. Identify the intended card's 32-character
CID before using `recipe/pib-e2-inspect-sd-firstboot`. The helper checks the
root device and CID, refuses an already mounted root partition, and mounts the
card read-only with journal replay disabled. It unmounts on exit and deletes
its own script. Copy it to a unique temporary path on the host before running
it. Never execute it from the repository checkout. Run it with the expected
CID and enter the host's sudo password only at the terminal prompt. Inspect
the output and exit status. This inspection does not prove a successful boot.

## Supported scope

The registration scripts support Linux x86-64 and ARM64. That does not mean every such machine can build a PIB image. The current PIB recipe requires a dedicated ARM64 Raspberry Pi OS/Debian host with sufficient capacity and root-level loop, mount, QEMU/binfmt, Docker and image-shrink tooling.

Before registering a runner, provision the host with the versioned PIB E2 build recipe and inputs. The build host must have:

- a supported ARM64 Linux installation and a dedicated non-root runner account;
- a persistent Linux filesystem with at least 100 GiB free for the current recipe;
- Docker Engine, QEMU user emulation/binfmt, loop-control, `losetup`, `kpartx`, `parted`, `e2fsprogs`, `zstd`, `rsync`, `tmux`, Python 3 and Git;
- the pinned PIMOD and PiShrink versions, persistent build logs/candidate directories, and the root-owned PIB CI privilege wrapper and narrowly scoped sudoers entry. The workflow stores prepared inputs on the configured stage storage and can acquire them for a release or manual version build;
- outbound HTTPS to GitHub and the upstream asset registries.

The runner must use the account selected during bootstrap. Its primary group controls access to the shared lock. The account must be able to access Docker and the privileged wrapper. Do not solve this by granting unrestricted passwordless sudo. Use the wrapper's allowlisted commands and verify its sudoers file with `visudo -c`.

## Verify the build host

Run the canonical root-level health check after bootstrap and after changing runner host tools:

```bash
sudo -n /usr/local/sbin/pib-e2-ci-runner-privileged check
```

If the Pi is not reachable over SSH from the operator workstation but its Actions runner is online, run **Actions → Inspect PIB image build host → Run workflow** from the repository's default branch. The workflow rejects dispatches from other refs so pull-request code is never executed on the self-hosted machine. This read-only workflow reports root-device identity, available disk space, the largest per-run entries in persistent build directories and the runner `_work` directories, published Imager run IDs, the installed CI-wrapper hash, and the guarded health-check result. An optional immutable run ID adds its status and log tail. It does not repair, clean, or build anything.

The command is permitted by the narrow sudoers rule and verifies the configured root/PARTUUID, disk space, pinned build tools, Docker and loop access, sudoers/wrapper permissions, and the Imager HTTP service health. A successful check ends with `RUNNER_CHECK=PASS`. Run it through this wrapper; do not invoke `pib-e2-check-runner` directly as the build account, because direct non-root invocation can report false failures for root-only tools and `/usr/sbin` commands.

## Provisioning sequence

1. Clone this repository on the target Pi. Run `sudo bash scripts/bootstrap-pib-e2-host.sh --expected-root-partuuid PARTUUID --authorized-keys /absolute/path/to/image-public-keys` with the exact PARTUUID reported for the mounted root device. See [portable host setup](portable-builder.md) for overrides and migration. The bootstrap copies the versioned recipe into an unused staging path and installs the pinned build tools, constrained privilege wrapper, sudoers policy and systemd services. It installs a systemd-tmpfiles rule for the shared `/run/lock/pib-build-e2-image.lock` sentinel and creates it immediately; the rule recreates the lock file on every boot before runner jobs run. The file is shared by the root build worker and the configured account's staging, fork, publication and cleanup operations, so rebooting does not disable those commands and tmux state is not used as the build lock. It refuses to overwrite a staged recipe or use an unexpected root device/PARTUUID. It does not create an immutable prepared run or register the GitHub runner; those remain separate steps. Check for `PIB_E2_HOST_BOOTSTRAP=PASS` and record free bytes, tool pins, wrapper policy and prepared-run IDs.
2. Log in as the dedicated non-root runner account. Confirm the build directories and toolchain are on persistent storage, not a removable card or ephemeral workspace.
3. Register a **new** runner with `scripts/register-runner.sh`, a unique name, and the label `pib-e2-image-builder`. Keep any existing runner's registration directory and service intact.
4. Confirm the new runner is online in the target repository and that its custom label is present. Confirm the existing runner still appears separately.
5. Add or verify the repository's `pib-image-builder` Actions environment and restrict release publishing to trusted maintainers. Do not use the runner for pull-request jobs from untrusted branches.
6. Publish a stable `vX.Y.Z` release when ready. The workflow prepares matching inputs and builds `pib5edu` in separate six-hour jobs. After input preparation passes, it stores an immutable `$version.prepared.run` mapping so a later workflow rerun can reuse those inputs if the build job fails. The `$version.run` release-ready marker is still written only after the image build passes. The build job publishes the candidate to the Imager LAN catalog and uploads a click-open Raspberry Pi Imager manifest to the release without editing the release description. On reruns it removes only older manifest assets generated by this workflow after the replacement uploads successfully. For a test with an already existing release, use manual dispatch and leave `publish_manifest` disabled until the candidate is verified.

## Prepare, resume, fork, or build an immutable run

Run the public repository's operator entry point from its checkout on the build host as the configured build account. It refreshes the configured stage's `recipe` directory from this checkout atomically while holding a shared lock that excludes an active image build, refuses to replace it while an interactive preparation/fork/variant tmux session is active, and then attaches to the selected operation's tmux session:

```bash
bash scripts/prepare-run.sh prepare --version vX.Y.Z --variant pib5edu
bash scripts/prepare-run.sh prepare --version vX.Y.Z --variant pib5advanced
bash scripts/prepare-run.sh resume RUN_ID
bash scripts/prepare-run.sh fork RUN_ID
bash scripts/prepare-run.sh build RUN_ID --variant pib5edu
```

`prepare` defaults to `pib5edu` if no variant is supplied; use `--all` to prepare all supported variants, or add `--direct-llm` to select that frozen profile. To prepare a stable release run manually before publishing its tag, prepare a run containing `pib5edu`, wait for `E2_INPUT_PREPARATION_PASS`, then mark it for release with:

```bash
stage="$(python3 scripts/host-settings.py get stage_root)"
bash "$stage/recipe/pib-e2-mark-release-ready" RUN_ID
```

The marker is immutable per version: the helper refuses to replace an existing release selection with another run. The Actions release workflow creates the marker itself after successfully preparing and building a new stable release run. Manual Actions dispatch can prepare inputs by version, build from an existing run ID, or use `fork_run_id` to create a fresh immutable run from prepared inputs before building. The fork uses hard links for inputs and source trees within the same run storage, avoiding another download or a second copy of those large files; the requested variant must exist in the source run's locked variant set. It freezes the currently staged recipe into the new run, while the source run's recipe remains unchanged. Use `resume` for an incomplete preparation and `fork` when a prepared run must use a changed recipe. For public GHCR images, if Docker exhausts its retries, acquisition uses a process-local IPv4 downloader. It resumes partial blobs with HTTP Range, verifies each declared size and SHA-256, checks linux/arm64, and streams a tagged OCI archive to Docker load. The Docker daemon and host network settings are unchanged. Partial downloads remain in the shared cache for resumption; verified blobs are retained for reuse until pruned. Container acquisition retries each Docker pull up to four attempts, waiting 15, 30 and 60 seconds between failures. A persistent failure ends acquisition with the image reference and exit code in the log. `pib-e2-build-apps` asks pip to retry network operations up to ten times, resume interrupted downloads up to ten times, and use a 120-second network timeout; a persistent upstream or network failure still fails the build stage. A retry of an existing prepared run keeps its frozen recipe, so use a fork after a recipe fix. `scripts/prepare-run.sh prepare --ci --version VERSION --variant NAME` and `scripts/prepare-run.sh fork --ci RUN_ID` run their workers directly so Actions captures streamed progress and errors; the normal operator commands still use tmux. Fresh preparation and build can take several hours and require outbound access to the pinned source and asset registries.

## Always-on Imager LAN service

The host bootstrap enables `pib-e2-image-http.service` at boot and starts it immediately. It listens on TCP port `8765`; `/healthz` is a health probe and `/os-list.json` is the current Raspberry Pi Imager catalog. The service serves only requests from private IP addresses and reads verified candidate files from the build host. It has no client authentication, so keep the port on a trusted LAN and do not expose or forward it to the public Internet.

Publishing the same run again may refresh its catalog display name and description only when the image path, download URL, compressed and extracted hashes and sizes, and target platform are unchanged. A candidate identity change for an already published run is refused.

Every successful workflow build first checks this local service and publishes the verified candidate to its catalog. The catalog and release manifest use Raspberry Pi Imager's `cloudinit-rpi` customization format. The image preflight requires Raspberry Pi's cloud-init integration, NoCloud datasource and `/boot/firmware` seed path; `pib-e2-first-boot.service` is wanted by `cloud-init.target` and runs after `cloud-final.service`. This avoids the ordering cycle caused by placing the service under `multi-user.target`, which cloud-init itself starts after. Stable release builds do this for `pib5edu`; manual dispatch does it for the selected variant or `all`. The release asset is a single `.rpi-imager-manifest` with direct LAN URLs; download it and open it in Raspberry Pi Imager 2.x from a device on the same LAN. To publish manually outside Actions, use:

```bash
stage="$(python3 scripts/host-settings.py get stage_root)"
/usr/bin/python3 "$stage/recipe/pib-e2-ci-image-http-server" publish RUN_ID pib5edu
```

Use `all` instead of a variant only when all supported variants are present and passed in that prepared run. The command verifies each candidate and prints the LAN `os-list.json` URL and versioned catalog URL. The server remains running independently of that command. Check it with `systemctl status pib-e2-image-http.service --no-pager --full` and `curl --fail http://127.0.0.1:8765/healthz`.

## Refresh the installed CI helpers

When a repository update changes the guarded host wrapper or its build-lock validator, refresh only those root-owned files from the checked-out version:

```bash
sudo bash scripts/update-pib-e2-host-helpers.sh --expected-root-partuuid PARTUUID
```

Use the PARTUUID of the currently mounted root device. The helper verifies the ARM64 host, root device, recorded PARTUUID, source files, installed ownership/modes, and syntax before atomically replacing the managed helpers under `/usr/local/sbin`. It also installs `/etc/tmpfiles.d/pib-e2-build-lock.conf` and ensures `/run/lock/pib-build-e2-image.lock` uses the configured build account's primary group with mode `0660`. It does not change run inputs, image artifacts, runner credentials, or sudoers policy. Review its output for `PIB_HOST_HELPERS_UPDATE=PASS` before dispatching a workflow.

Each workflow build compares the installed root-owned wrapper, validator, health checker, raw-cleanup helper and persistent lock rule with the checked-out revision before it prepares inputs. A mismatch stops the job immediately. Refresh stale host files with the host-helper update command, then rerun the host inspection.

## Recover space from failed build runs

Before a preparation job downloads inputs, it resolves the requested variant, compares installed root helpers and the tmpfiles rule with the checkout, and verifies the shared-lock mode. It waits up to ten minutes for the exclusive build lock, with a heartbeat. The exclusive probe waits for builds and preparation/fork workers; it prevents a queued job from treating another operation's temporary disk usage as a permanent capacity failure. If the lock remains busy, the job exits before cleanup or preparation and can be retried after the active operation is inspected. If cleanup was requested with a new version or fork, a fork's complete immutable inputs are checked first; then the narrowly scoped root helper removes only named, independently verified failed raw files under the exclusive shared build lock. Cleanup has no arbitrary free-space threshold and does not require the unrelated Docker or Imager HTTP health checks. The normal health check still requires 100 GiB free after cleanup and before any input downloads. The build job independently verifies the selected prepared run and receives its own six-hour Actions budget; the detached worker receives the actual remaining build budget, capped at six hours. The workflow does not assume an unmeasured duration for a variant or variant matrix. A mismatch, invalid fork source, unsafe or ineligible raw, or failed check stops before work starts. Refresh stale helpers through the documented host update command, then rerun the read-only host inspection and health check.

To reclaim eligible failed raw files as part of a new immutable build, pass their exact run IDs to the manual workflow. Use either `version` or `fork_run_id`; a frozen existing `run_id` cannot be changed to include maintenance instructions:

```bash
: "${PREPARED_SOURCE_RUN_ID:?set the prepared source run ID}"
: "${FAILED_RAW_RUN_IDS:?set verified failed raw run IDs, comma-separated}"
scripts/dispatch-build.sh \
  --fork-run-id "$PREPARED_SOURCE_RUN_ID" \
  --variant pib5edu \
  --cleanup-failed-raw-run-ids "$FAILED_RAW_RUN_IDS"
```

Set these variables to the prepared source run and exact run IDs independently verified to have failed at `seed_image_preflight` or `pimod_build`. For a PIMOD failure, cleanup requires a passing seed status or, when no seed status exists, an explicit failed PIMOD stage in the seed log. It refuses runs with candidate output, a passing variant status, an attached loop device, or a process using the raw. Never include an active run or a run with output that should be preserved.

The IDs are supplied only to the workflow preflight and are cleaned before input preparation starts. The root-owned runner wrapper invokes the installed copy of [`cleanup-failed-build-raw.sh`](../scripts/cleanup-failed-build-raw.sh) for each ID; the helper verifies the run status, eligible failed stage, raw path, absence of candidate output, active process and loop attachment, and holds the exclusive shared build lock while deleting exactly that raw. Logs, inputs, and candidate directories remain. If any check refuses a run, the workflow stops before downloading inputs. The list is optional; omit it when no failed raw cleanup is needed.

For a one-time space recovery, use [`recover-build-host-space.sh`](../scripts/recover-build-host-space.sh) with `--expected-root-partuuid PARTUUID --target-free-bytes BYTES` as root. It prints a plan and makes no deletions by default. Review every selection before adding `--apply`. The planner validates failed raw files and unpublished run candidates through the guarded cleanup helper. It refuses to apply a plan that cannot reach the requested target. Logs and immutable inputs remain.

Legacy image bundles are excluded unless `--delete-legacy-e2-images` is supplied. Before using that option, independently verify that no external release manifest references the bundles. The local publication index cannot establish that fact. To repair only the shared lock and its persistent rule, use `update-pib-e2-host-helpers.sh --expected-root-partuuid PARTUUID --lock-only` through sudo.

## Limits and failure handling

The host bootstrap provisions the pinned build tools, recipe helpers, constrained privilege path and Imager LAN service on a compatible ARM64 host with a selected non-root account. It does not configure a GitHub runner registration. A matching immutable run can be prepared manually or by the Actions workflow. The release manifest uses the Pi's private LAN address; reserve that address in DHCP or update/reissue the manifest if the address changes. Never run two image builds concurrently against one prepared-run store unless the build wrapper's lock has been verified to serialize them.

If the runner service fails, inspect `systemctl status` and `journalctl -u <unit>`. Do not repeatedly re-register or remove runner credentials to fix a service-start failure. A configured runner can be started again with its generated `svc.sh` after resolving the systemd error.

CI image builds run in a transient root-owned systemd service, one unit per immutable run ID. The privilege wrapper writes a start marker before launching the unit with `systemd-run --collect`; systemd removes the transient unit after it exits, so CI does not leave a growing set of tmux sessions. The worker writes its exit code atomically before exiting, and Actions polls the unit and run status. If the unit stops without an exit marker, status reports a terminal `FAIL:125` with the unit's systemd state and result, instead of returning `RUNNING` forever or starting a duplicate. The workflow cancels only a worker it launched itself. Preparation and build are independent six-hour Actions jobs. The build job starts its worker deadline before checkout, reserves five minutes for Imager/release publication, and gives the detached unit only the remaining build budget (capped at six hours). Host preflight and each CI-side lock wait have a ten-minute cap and heartbeat progress; these caps limit how long a busy runner is occupied and are operational queue policies, not worker-lifecycle guarantees. If the detached worker reaches its lock-wait cap before acquiring the recipe-stage or image-build lock, it has not changed image state: it records a retryable `LOCK_BUSY` result, and a workflow rerun may start the same prepared run again. Other worker failures remain terminal and require a new immutable run after the cause is resolved. Recipe staging, input preparation, fork, and build use a consistent lock order: recipe-stage lock first, shared build lock second; the image worker holds the recipe lock and exclusive build lock before its first image-state write. This prevents a staged recipe replacement from racing with a worker and avoids relying on stale tmux shells as lock state. Fork sources are validated before requested failed-raw cleanup. The shared build lock also covers Imager publication-index mutation and guarded candidate cleanup, preventing concurrent publication updates from losing entries and candidates from being deleted while published. Image-preflight checks emit named `PREFLIGHT_CHECK` PASS/FAIL lines so a stage failure identifies the exact condition that did not match.

### Mount isolation and systemd worker startup

PIMOD recursively binds the host's /sys into its image chroot and recursively
unmounts the chroot during teardown. The build runs PIMOD in a private mount
namespace so teardown cannot propagate back to the host. Runner preflight
requires a cgroup v2 mount at /sys/fs/cgroup and the unshare tool. If systemd
reports a cgroup creation failure, inspect the host mount with
`findmnt --mountpoint /sys/fs/cgroup` and the unit journal. A missing host
cgroup mount requires host recovery before retrying. Arrange a controlled
reboot with the operator and verify the mount and runner health afterward.
Do not start repeated builds while the mount is missing.

On the current Debian/systemd 257 host, setting `TimeoutStartSec=0` on a transient `Type=exec` build unit caused an immediate startup timeout in a reproduced user-unit probe. The wrapper leaves the startup timeout at the systemd default and sets `--expand-environment=no` so Bash receives its own variable expressions unchanged. The separate `RuntimeMaxSec` still bounds the worker. After changing the wrapper, update the installed root helper and run the privilege-wrapper tests before retrying with a fresh fork of the prepared inputs.

The wrapper separates the worker invocation from exit-code capture with a shell command separator. A regression test executes the generated shell command with success, failure and lock-busy stubs, checking the recorded status and retry marker. This covers argument quoting and exit handling before any image work starts.

### Recover publication access for a completed image

The root build worker gives the candidate directory group `pib` with mode
`0750` and the compressed image mode `0640`. The LAN service and manifest
generator run as `pib` and need to read these files. If an older completed run
has root-only image access, refresh the installed CI helper first, then run:

```bash
sudo -n /usr/local/sbin/pib-e2-ci-runner-privileged repair-publication "$RUN_ID" "$VARIANT"
```

The helper holds the shared build lock, checks the matching PASS status and
provenance, and verifies the full image SHA-256 before changing access on the
verified files. It does not rebuild or modify the image content. Retry the
workflow with the same prepared run ID and variant to resume publication.

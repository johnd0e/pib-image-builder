# Build host setup

## Supported scope

The registration scripts support Linux x86-64 and ARM64. That does not mean every such machine can build a PIB image. The current PIB recipe is tested against a dedicated ARM64 Raspberry Pi OS/Debian host with the required NVMe capacity and root-level loop, mount, QEMU/binfmt, Docker and image-shrink tooling.

Before registering a runner, provision the host with the versioned PIB E2 build recipe and inputs. The build host must have:

- a supported ARM64 Linux installation and a dedicated non-root runner account;
- a persistent Linux filesystem with at least 100 GiB free for the current recipe;
- Docker Engine, QEMU user emulation/binfmt, loop-control, `losetup`, `kpartx`, `parted`, `e2fsprogs`, `zstd`, `rsync`, `tmux`, Python 3 and Git;
- the pinned PIMOD and PiShrink versions, an immutable prepared run, build logs/candidate directories, and the root-owned PIB CI privilege wrapper and narrowly scoped sudoers entry;
- outbound HTTPS to GitHub and the upstream asset registries.

The runner account must be the existing `pib` account for the current recipe, and it must be able to access the Docker daemon and the privileged wrapper. Do not solve this by granting unrestricted passwordless sudo. Use the wrapper's allowlisted commands and verify its sudoers file with `visudo -c`.

## Provisioning sequence

1. Clone this repository on the target Pi. Run `sudo bash scripts/bootstrap-pib-e2-host.sh --expected-root-partuuid PARTUUID` with the exact PARTUUID reported by `lsblk -nro PARTUUID /dev/nvme0n1p2`. The bootstrap copies the versioned recipe into an unused staging path and installs pinned build tools, the constrained privilege wrapper and required services. It refuses to overwrite a staged recipe or use an unexpected root device/PARTUUID. Then record free bytes, tool pins, wrapper policy and prepared-run IDs.
2. Log in as the dedicated non-root runner account. Confirm the build directories and toolchain are on persistent storage, not a removable card or ephemeral workspace.
3. Register a **new** runner with `scripts/register-runner.sh`, a unique name, and the label `pib-e2-image-builder`. Keep any existing runner's registration directory and service intact.
4. Confirm the new runner is online in the target repository and that its custom label is present. Confirm the existing runner still appears separately.
5. Add or verify the repository's `pib-image-builder` Actions environment and restrict release publishing to trusted maintainers. Do not use the runner for pull-request jobs from untrusted branches.
6. Publish a controlled stable release tag only after the prepared run with that matching software version is available on the host. For a test with an already existing release, use manual dispatch and leave `publish_manifest` disabled until the candidate is verified.

## Refresh the installed CI helpers

When a repository update changes the guarded host wrapper or its build-lock validator, refresh only those root-owned files from the checked-out version:

```bash
sudo bash scripts/update-pib-e2-host-helpers.sh --expected-root-partuuid PARTUUID
```

Use the PARTUUID of the currently mounted NVMe root. The helper verifies the ARM64 host, root device, recorded PARTUUID, source files, installed ownership/modes, and syntax before atomically replacing the two managed files under `/usr/local/sbin`. It does not change run inputs, image artifacts, runner credentials, or sudoers policy. Review its output for `PIB_HOST_HELPERS_UPDATE=PASS` before dispatching a workflow.

## Limits and failure handling

This setup is not a clean-host installer for all PIB dependencies yet. It registers a GitHub runner and describes the required build host. The versioned PIB bootstrap and recipe must provision the actual build environment first. Never run two image builds concurrently against one prepared-run store unless the build wrapper's lock has been verified to serialize them.

If the runner service fails, inspect `systemctl status` and `journalctl -u <unit>`. Do not repeatedly re-register or remove runner credentials to fix a service-start failure. A configured runner can be started again with its generated `svc.sh` after resolving the systemd error.

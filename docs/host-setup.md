# Build host setup

## Supported scope

The registration scripts support Linux x86-64 and ARM64. That does not mean every such machine can build a PIB image. The current PIB recipe is tested against a dedicated ARM64 Raspberry Pi OS/Debian host with the required NVMe capacity and root-level loop, mount, QEMU/binfmt, Docker and image-shrink tooling.

Before registering a runner, provision the host with the versioned PIB E2 build recipe and inputs. The build host must have:

- a supported ARM64 Linux installation and a dedicated non-root runner account;
- a persistent Linux filesystem with at least 100 GiB free for the current recipe;
- Docker Engine, QEMU user emulation/binfmt, loop-control, `losetup`, `kpartx`, `parted`, `e2fsprogs`, `zstd`, `rsync`, `tmux`, Python 3 and Git;
- the pinned PIMOD and PiShrink versions, persistent build logs/candidate directories, and the root-owned PIB CI privilege wrapper and narrowly scoped sudoers entry. The workflow stores prepared inputs on the NVMe and can acquire them for a release or manual version build;
- outbound HTTPS to GitHub and the upstream asset registries.

The runner account must be the existing `pib` account for the current recipe, and it must be able to access the Docker daemon and the privileged wrapper. Do not solve this by granting unrestricted passwordless sudo. Use the wrapper's allowlisted commands and verify its sudoers file with `visudo -c`.

## Provisioning sequence

1. Clone this repository on the target Pi. Run `sudo bash scripts/bootstrap-pib-e2-host.sh --expected-root-partuuid PARTUUID` with the exact PARTUUID reported by `lsblk -nro PARTUUID /dev/nvme0n1p2`. The bootstrap copies the versioned recipe into an unused staging path and installs the pinned build tools, constrained privilege wrapper, sudoers policy and systemd services. It refuses to overwrite a staged recipe or use an unexpected root device/PARTUUID. It does not create an immutable prepared run or register the GitHub runner; those remain separate steps. Check for `PIB_E2_HOST_BOOTSTRAP=PASS` and record free bytes, tool pins, wrapper policy and prepared-run IDs.
2. Log in as the dedicated non-root runner account. Confirm the build directories and toolchain are on persistent storage, not a removable card or ephemeral workspace.
3. Register a **new** runner with `scripts/register-runner.sh`, a unique name, and the label `pib-e2-image-builder`. Keep any existing runner's registration directory and service intact.
4. Confirm the new runner is online in the target repository and that its custom label is present. Confirm the existing runner still appears separately.
5. Add or verify the repository's `pib-image-builder` Actions environment and restrict release publishing to trusted maintainers. Do not use the runner for pull-request jobs from untrusted branches.
6. Publish a stable `vX.Y.Z` release when ready. The workflow automatically prepares matching inputs if no valid release marker exists, then builds `pib5edu`, publishes it to the Imager LAN catalog, and uploads the JSON manifest without editing the release description. For a test with an already existing release, use manual dispatch and leave `publish_manifest` disabled until the candidate is verified.

## Prepare, resume, fork, or build an immutable run

Run the public repository's operator entry point from its checkout on the build host as user `pib`. It refreshes `/home/pib/e2-stage/recipe` from this checkout atomically, refuses to replace it while a known E2 tmux build/preparation session is active, and then attaches to the selected operation's tmux session:

```bash
bash scripts/prepare-run.sh prepare --version vX.Y.Z --variant pib5edu
bash scripts/prepare-run.sh prepare --version vX.Y.Z --variant pib5advanced
bash scripts/prepare-run.sh resume RUN_ID
bash scripts/prepare-run.sh fork RUN_ID
bash scripts/prepare-run.sh build RUN_ID --variant pib5edu
```

`prepare` defaults to `pib5edu` if no variant is supplied; use `--all` to prepare all supported variants, or add `--direct-llm` to select that frozen profile. To prepare a stable release run manually before publishing its tag, prepare a run containing `pib5edu`, wait for `E2_INPUT_PREPARATION_PASS`, then mark it for release with:

```bash
bash /home/pib/e2-stage/recipe/pib-e2-mark-release-ready RUN_ID
```

The marker is immutable per version: the helper refuses to replace an existing release selection with another run. The Actions release workflow creates the marker itself after successfully preparing and building a new stable release run. Manual Actions dispatch can prepare inputs by version or build from an existing run ID. `scripts/prepare-run.sh prepare --ci --version VERSION --variant NAME` runs the preparation worker directly so Actions captures streamed progress and errors; the normal operator command still uses tmux. Fresh preparation and build can take several hours and require outbound access to the pinned source and asset registries. Use `resume` for an incomplete preparation and `fork` only to retry a prepared run with a changed build recipe.

## Always-on Imager LAN service

The host bootstrap enables `pib-e2-image-http.service` at boot and starts it immediately. It listens on TCP port `8765`; `/healthz` is a health probe and `/os-list.json` is the current Raspberry Pi Imager catalog. The service serves only requests from private IP addresses and reads verified candidate files from the build host. It has no client authentication, so keep the port on a trusted LAN and do not expose or forward it to the public Internet.

Publishing the same run again may refresh its catalog display name and description only when the image path, download URL, compressed and extracted hashes and sizes, and target platform are unchanged. A candidate identity change for an already published run is refused.

Every successful workflow build first checks this local service and publishes the verified candidate to its catalog. The resulting direct LAN download URL and the catalog URL are written into the JSON manifest. Stable release builds do this for `pib5edu`; manual dispatch does it for the selected variant or `all`. To publish manually outside Actions, use:

```bash
sudo -u pib -- /usr/bin/python3 /home/pib/e2-stage/recipe/pib-e2-ci-image-http-server publish RUN_ID pib5edu
```

Use `all` instead of a variant only when all supported variants are present and passed in that prepared run. The command verifies each candidate and prints the LAN `os-list.json` URL and versioned catalog URL. The server remains running independently of that command. Check it with `systemctl status pib-e2-image-http.service --no-pager --full` and `curl --fail http://127.0.0.1:8765/healthz`.

## Refresh the installed CI helpers

When a repository update changes the guarded host wrapper or its build-lock validator, refresh only those root-owned files from the checked-out version:

```bash
sudo bash scripts/update-pib-e2-host-helpers.sh --expected-root-partuuid PARTUUID
```

Use the PARTUUID of the currently mounted NVMe root. The helper verifies the ARM64 host, root device, recorded PARTUUID, source files, installed ownership/modes, and syntax before atomically replacing the two managed files under `/usr/local/sbin`. It does not change run inputs, image artifacts, runner credentials, or sudoers policy. Review its output for `PIB_HOST_HELPERS_UPDATE=PASS` before dispatching a workflow.

## Limits and failure handling

The host bootstrap provisions the pinned build tools, recipe helpers, constrained privilege path and Imager LAN service on an already provisioned Pi with the required `pib` account and NVMe root. It does not configure a GitHub runner registration. A matching immutable run can be prepared manually or by the Actions workflow. Never run two image builds concurrently against one prepared-run store unless the build wrapper's lock has been verified to serialize them.

If the runner service fails, inspect `systemctl status` and `journalctl -u <unit>`. Do not repeatedly re-register or remove runner credentials to fix a service-start failure. A configured runner can be started again with its generated `svc.sh` after resolving the systemd error.

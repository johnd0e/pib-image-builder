# Deploy a PIB image builder

Use an ARM64 Debian or Raspberry Pi OS trixie machine booted with systemd. The
root device must be a directly identifiable local block device with a PARTUUID.
Use local ext4, XFS or Btrfs storage for the stage, cache and build data. The build
data filesystem needs at least 100 GiB free before preparing a build. Allow extra
space for multiple variants, the shared cache and Docker storage.

You need an existing non-root Linux account, administrative sudo access during
provisioning, Git, Python 3, util-linux and outbound HTTPS. Clone a trusted
revision from the repository you intend to use. Examples assume the selected
build account is also the sudo caller.

## Check and provision the host

Run the following on the target machine from the checkout. Verify that the
reported device and PARTUUID belong to the intended host. Use a file containing
the Ed25519 public keys that should be authorized inside the new image.

```bash
root_device="$(findmnt -nro SOURCE /)"
lsblk -dnro NAME,FSTYPE,PARTUUID "$root_device"
root_partuuid="$(lsblk -dnro PARTUUID "$root_device")"
image_keys=/absolute/path/to/image-public-keys
python3 scripts/host-settings.py preflight --user "$(id -un)" \
  --partuuid "$root_partuuid" --keys "$image_keys"

sudo bash scripts/bootstrap-pib-e2-host.sh \
  --expected-root-partuuid "$root_partuuid" --authorized-keys "$image_keys"
```

Defaults place the stage under the build account's home, the shared cache in the
stage's cache directory and image data in `/var/lib/pib-image-build/e2`. To place
these on different persistent mounts, mount the filesystems first and pass
`--stage`, `--cache` and `--data` to preflight and the corresponding
`--stage-root`, `--cache-root` and `--data-root` to bootstrap. Select another
existing account with `--user` on both commands. Use simple absolute Linux paths
without spaces or symbolic links. See [storage and cache configuration](portable-builder.md).

Preflight reports missing installable tools separately. A missing
`/dev/loop-control` is a warning because the loop module may become available
after host setup. The post-bootstrap health check requires the loop control
device and checks the installed toolchain, Docker and Imager service. The
first build exercises actual mounts and loop operations.

Wait for `PIB_PORTABLE_BOOTSTRAP=PASS`. Start a new login session as the
configured build account to pick up Docker group membership. Then check the
installed host and initialize the image password interactively.

```bash
python3 scripts/host-settings.py show
bash scripts/check-build-host.sh
curl -fsS http://127.0.0.1:8765/healthz
stage="$(python3 scripts/host-settings.py get stage_root)"
bash "$stage/recipe/pib-e2-set-build-password"
```

Look for `RUNNER_CHECK=PASS`. Keep port 8765 on the trusted LAN. Check the
host guide for [helper updates](host-setup.md#refresh-the-installed-ci-helpers)
and the [migration procedure](portable-builder.md#existing-hosts-and-rollback)
when provisioning an existing installation.

## Restart the image HTTP service

After updating the staged recipe, run the following command as an administrator.
It waits for the health endpoint to return catalog format 2 before reporting
success. A running systemd unit alone does not establish HTTP readiness.

```bash
sudo bash scripts/restart-image-http.sh
```

## Build directly on the ARM64 host

As the configured build account, prepare inputs for a version with matching
backend and Cerebra tags. Preparation attaches to tmux. Record the immutable
run ID from the `E2_INPUT_PREPARATION_PASS` line.

```bash
bash scripts/prepare-run.sh prepare --version vX.Y.Z --variant pib5edu
run_id=RUN_ID
bash scripts/build-image.sh "$run_id" pib5edu
```

The build command uses the installed wrapper through `sudo -n` to start or
follow a root-owned systemd worker. The worker can continue after the calling
terminal disconnects. Run the same command with the same run ID and variant
to follow an active worker or read its recorded result. Keep one build active
at a time. The host preflight requires 100 GiB free on the build data
filesystem. The worker requires 45 GiB for the seed and 30 GiB for a variant.
See [runner operations](runner-operations.md#direct-worker-progress-and-recovery)
for status and failure recovery.

Before building with changed recipe files, drain active workers and have an
administrator refresh the trusted recipe snapshot from the updated trusted
checkout. Prepare or fork a run with that recipe. Routine builds for new
versions reuse the installed snapshot when the recipe is unchanged. See
[host maintenance](portable-builder.md#host-setup).

A passing build verifies image preflight and leaves the compressed image and
checksum sidecars under the configured `data_root/candidate/RUN_ID`. Run
`sha256sum --check` with the image sidecar on the host. A physical boot is a
separate acceptance check.

### Publish a candidate to LAN Imager

When LAN publication is requested, publish the candidate and record the
catalog URL printed in `IMAGER_OS_MANIFEST_URL`.

```bash
stage="$(python3 scripts/host-settings.py get stage_root)"
python3 "$stage/recipe/pib-e2-ci-image-http-server" publish "$run_id" pib5edu
catalog_url='http://BUILDER_LAN_IP:8765/os-list.json'
curl -fsS "$catalog_url" >/dev/null &&
  PIB_E2_IMAGER_BASE_URL="${catalog_url%/os-list.json}" \
  python3 scripts/create-release-manifest.py "$run_id" pib5edu
```

The generator prints the `.rpi-imager-manifest` path. Copy it to an Imager 2.x
workstation on the same LAN, check that its direct image URL is reachable, and
open the manifest in Imager to inspect the selection.

## First image through GitHub Actions

Register the runner as the selected build account using a unique runner name.
The operator enters the short-lived token at the registration prompt.

```bash
bash scripts/register-runner.sh --url https://github.com/OWNER/REPOSITORY \
  --name pib-builder-host --labels pib-e2-image-builder
```

Verify the local service and the runner's name, labels and online state in the
selected repository. In repository settings, add or verify the
`pib-image-builder` Actions environment and restrict release publishing to
trusted maintainers as described in the [host setup guide](host-setup.md#provisioning-sequence).
Keep the self-hosted runner restricted to trusted workflow code. Follow the [runner guide](runner-operations.md) for
registration details. Dispatch the first build through the configured
repository's default branch. The helper resolves that branch automatically.

```bash
bash scripts/dispatch-build.sh --repo OWNER/REPOSITORY \
  --version vX.Y.Z --variant pib5edu
```

Follow preparation, build and Imager publication through the workflow summary.
Check the terminal result, build preflight and manifest output. Verify the
candidate checksum and open the emitted manifest on a LAN workstation as above.
The [workflow guide](../skills/pib-image-builder-workflow/SKILL.md) covers
inspection, recovery and release upload.

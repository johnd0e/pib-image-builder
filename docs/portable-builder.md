# Portable build host and shared cache

## Host setup

Use a dedicated ARM64 Debian or Raspberry Pi OS trixie host with a directly identifiable
local block root filesystem, a PARTUUID, Docker, loop/mount support and sufficient
space for the 100 GiB free-space gate. Other architectures remain unvalidated.
Python 3, findmnt and lsblk must already be available. The bootstrap installs the required packages and pinned tools. It requires root
and changes system services, sudoers and Docker group membership.

Identify the mounted root and its PARTUUID first:

```bash
root_device="$(findmnt -nro SOURCE /)"
lsblk -o NAME,TYPE,SIZE,FSTYPE,PARTUUID,MOUNTPOINTS "$root_device"
```

A read-only preflight can be run before installation. Select the account explicitly
when invoking it without sudo.

```bash
python3 scripts/host-settings.py preflight --user NAME \
  --partuuid PARTUUID --keys /absolute/path/to/image-public-keys
```

From a trusted checkout, as the intended build account:

```bash
sudo bash scripts/bootstrap-pib-e2-host.sh \
  --expected-root-partuuid PARTUUID \
  --authorized-keys /absolute/path/to/image-public-keys
```

The account is the sudo caller. Use `--user NAME` for direct root invocation
or to select another existing non-root account. The default stage is
`HOME/e2-stage`, the cache is `STAGE/cache/downloads`, and the build data root
is `/var/lib/pib-image-build/e2`. Override them with `--stage-root`,
`--cache-root` and `--data-root`. Paths must be absolute, contain simple
ASCII path characters and have no symlink components. Existing directories must
belong to the selected account. Mount separate storage before bootstrap.
The authorized-keys input is a public-key file for the **image** account.
Only Ed25519 public keys are accepted and revalidated before image creation.

Resolved settings are stored in root-owned `/etc/pib-image-builder/host.json`.
Privileged workers use root-owned recipe snapshots under
`/usr/local/lib/pib-image-builder/recipes`. The stage remains writable by the
build account. Image contents retain their `/home/pib` paths. Verify setup with:

```bash
python3 scripts/host-settings.py show
python3 scripts/host-settings.py check-storage
sudo -n /usr/local/sbin/pib-e2-ci-runner-privileged check
bash scripts/check-build-host.sh
```

Routine version builds use the installed wrapper through `sudo -n`. The host
preflight checks the root-owned recipe snapshot. After changing any
recipe file, drain active workers and run
`sudo bash scripts/update-pib-e2-host-helpers.sh --expected-root-partuuid PARTUUID`
from the trusted checkout before preparing or forking a run with the new recipe. CI cannot install privileged
code from a writable checkout.

Set the image account password interactively as the build account before the
first build. This stores a password hash in the stage directory.

```bash
stage="$(python3 scripts/host-settings.py get stage_root)"
bash "$stage/recipe/pib-e2-set-build-password"
```

Register the dedicated Actions runner separately using the configured account.
A new login may be needed after Docker group membership changes.

## Shared cache

The cache stores SHA-256 verified objects, metadata, partial transfers and
model trees outside immutable runs. Downloads with published hashes are
serialized per digest. For OS archives without a published compressed hash,
the first transfer is verified against the official extracted-image digest
and size; subsequent transfers reuse the observed archive by that identity.
The extracted image is verified again. Tagged GHCR images use the shared store
for verified OCI blobs. Other registry pulls use the Docker daemon cache.
Supported pinned Whisper, Supertone and robot archives use the shared store.
Older installers without the required pin interface retain their own download
behavior. Target-image package installation and build-time package managers may
still access their registries.

```bash
bash scripts/pib-cache.sh inspect
bash scripts/pib-cache.sh prune --older-than-days 30
bash scripts/pib-cache.sh prune --max-size-bytes 53687091200 --apply
bash scripts/pib-cache.sh prune --target-free-bytes 107374182400 --partial-older-than-days 7
bash scripts/pib-cache.sh clear
```

Prune and clear preview by default. Add `--apply` to perform the reviewed
operation. Policies use recorded last use and evict oldest eligible entries
first. Active entries are skipped; hard-linked blocks may remain allocated.
The reported free-space target may remain unmet. Run directories, logs,
publication records and candidate images are outside the cache.

Automatic cleanup is disabled by default. At initial bootstrap, optional
`--cache-max-age-days`, `--cache-max-size-bytes`,
`--cache-target-free-bytes` and `--cache-partial-age-days` set positive
integer limits. Cleanup runs before preparation downloads. Changing installed
settings requires a drained host and the migration procedure below.

For a dedicated 8 GiB host, the initial operating policy is one build at a time,
20 GiB of cache, 30 days of retention, and 7 days for partial transfers. Set
`--cache-max-age-days 30 --cache-max-size-bytes 21474836480`
and `--cache-target-free-bytes 118111600640 --cache-partial-age-days 7` at
bootstrap. The free-space target is 110 GiB and applies to the cache filesystem.
The build still enforces its own space checks. Cleanup skips locked entries and
never removes runs or published images.

Build workers enable systemd CPU and memory accounting. Their exit log includes
`E2_RESOURCE_USAGE` with the worker cgroup peak, CPU usage, Docker memory at exit,
and filesystem free space. Docker memory is a point-in-time measurement. Measure
its service cgroup separately when assessing peak host memory. Leave hard memory
limits unset until cold and warm runs establish a safe limit.
## Existing hosts and rollback

1. Stop scheduling new jobs and drain active workers. Record the current
   account, root PARTUUID, stage and data paths, publication index, release
   markers and lock inode. Back up the existing root-owned helpers, sudoers,
   systemd unit, tmpfiles rule and settings to a root-owned backup directory.
For legacy hosts using the default paths, `scripts/migrate-legacy-build-host.sh` can perform the guarded migration from a trusted root-owned copy. It requires the root PARTUUID, build user and image public-key file. It backs up installed helpers and installs the pinned PiShrink before updating the helpers.

2. Keep the existing stage and data paths when migrating. Preserve runs and
   publication files. Install the new settings and helpers from a trusted
   checkout during the maintenance window. The bootstrap refuses to replace
   a different existing staged recipe. If this happens, the new host settings
   have been installed. Create the configured cache directory as the build account if it is absent, then stage the new recipe as that account with
   `bash scripts/prepare-run.sh stage`, then refresh the root helpers with
   `sudo bash scripts/update-pib-e2-host-helpers.sh --expected-root-partuuid PARTUUID`.
   Rerun bootstrap with the same arguments and verify the health check.
3. Inspect the publication index and prepared run IDs again. Resume scheduling
   only after the wrapper, service and storage checks pass. The stage lock
   precedes the image-build lock. Never replace or delete an active lock inode.
4. To roll back, drain workers again, restore the backed-up settings, helpers
   and service definitions together, and verify lock ownership and health
   before resuming. Keep the cache and immutable runs until the restored
   environment has been checked.

Clean-host provisioning and cold/warm image builds require a disposable
compatible ARM64 host. Physical boot acceptance requires separate authorization.

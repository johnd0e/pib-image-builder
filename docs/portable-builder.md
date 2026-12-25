# Portable build host and shared cache

## Host setup

Use a dedicated ARM64 Debian or Raspberry Pi OS trixie host booted with
systemd. You need administrative sudo access during provisioning, an
existing non-root build account, Git, Python 3, util-linux and outbound
HTTPS to GitHub and the pinned upstream asset registries. The account will
run the builder and any registered runner. Its primary group controls
shared lock access. Bootstrap installs the pinned build tools and Docker,
configures the narrow sudoers rule, adds the build account to the Docker
group and enables the Imager LAN service.

Use local block storage for the root filesystem and local ext4, XFS or
Btrfs for stage, cache and build data. Mount separate storage before
preflight and supply the expected block devices explicitly. The defaults are
`HOME/pib-image-stage` for the build account, `STAGE/cache/downloads` and
`/var/lib/pib-image-build/data`. HTTP state defaults to
`HOME/.local/state/pib-image-http`. Use dedicated, simple absolute paths with no
symlink components. Existing directories must belong to the build account.
Stage and data must be disjoint, as must cache and data. A cache inside
stage must be under its `cache` directory. The data filesystem needs at
least 100 GiB free before bootstrap. Allow extra capacity for multiple
variants, the shared cache and Docker storage.

From the trusted checkout, identify the mounted root and confirm its
PARTUUID against the intended host:

```bash
root_device="$(findmnt -nro SOURCE /)"
lsblk -dnro NAME,FSTYPE,PARTUUID "$root_device"
root_partuuid="$(lsblk -dnro PARTUUID "$root_device")"
```

Provide a regular file with the Ed25519 public keys that should be authorized
for the **image** account. Run preflight as the intended build account in
this example:

```bash
image_keys=/absolute/path/to/image-public-keys
# Set these to the devices provisioned for each filesystem.
stage_device=/dev/REPLACE_STAGE
cache_device=/dev/REPLACE_CACHE
data_device=/dev/REPLACE_DATA
python3 scripts/host-settings.py preflight --user "$(id -un)" \
  --partuuid "$root_partuuid" --keys "$image_keys" \
  --stage-device "$stage_device" --cache-device "$cache_device" --data-device "$data_device"
```

Preflight resolves the account, root identity, key file and storage paths.
It checks OS, architecture, systemd, filesystem types, build data capacity
and pre-bootstrap tools. It reports installable tools separately and
warns if `/dev/loop-control` is missing. Require `HOST_PREFLIGHT=PASS`
and verify the reported `HOST_STORAGE` devices. The
[installed host check](host-setup.md#verify-the-build-host) checks the
installed tools and Docker OCI import. Actual image mounts and loop
attachment are exercised by a build.

After preflight succeeds, bootstrap the host with the same settings:

```bash
sudo bash scripts/bootstrap-pib-image-builder.sh \
  --expected-root-partuuid "$root_partuuid" --authorized-keys "$image_keys" \
  --stage-device "$stage_device" --cache-device "$cache_device" --data-device "$data_device"
```

Bootstrap repeats preflight. It uses the sudo caller unless `--user NAME`
selects a different existing non-root account. Pass the same `--user NAME`
to preflight. For custom storage, use `--stage`, `--cache` and `--data` at
preflight, and the corresponding `--stage-root`, `--cache-root` and
`--data-root` during bootstrap. The [cache flags](#shared-cache) can
also be passed to both. Use `--http-state` in preflight and `--http-state-root` at bootstrap to select a publication state directory.
The HTTP state device defaults to the root device. If the state is on a separate
filesystem, pass `--http-device /dev/DEVICE` to both commands after mounting it.
For existing settings without an HTTP device, verify the mounted filesystem
with `findmnt -nro SOURCE --target PATH` using the existing publication directory.
Export the upgraded settings with `export-upgraded-config --http-device /dev/DEVICE`.
The export checks the device and never changes the installed configuration.

Require `PIB_PORTABLE_BOOTSTRAP=PASS`. Bootstrap records resolved settings
in root-owned `/etc/pib-image-builder/host.json` and installs a trusted
recipe snapshot under `/usr/local/lib/pib-image-builder/recipes`.
The stage remains writable by the build account. Image contents retain
their `/home/pib` paths.

Start a new login session as the configured build account to load Docker
group membership. Review `python3 scripts/host-settings.py show` and run
the [installed host checks](host-setup.md#verify-the-build-host). Then set
the image account's password interactively. The helper stores its hash in
the stage.

```bash
stage="$(python3 scripts/host-settings.py get stage_root)"
bash "$stage/recipe/pib-set-build-password"
```

[Runner registration](runner-operations.md#register-an-additional-runner)
is a separate step. Use the configured build account.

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
settings requires a drained host and a [planned migration](#changing-portable-settings).

For a dedicated 8 GiB host, the initial operating policy is one build at a time,
20 GiB of cache, 30 days of retention, and 7 days for partial transfers. Set
`--cache-max-age-days 30 --cache-max-size-bytes 21474836480`
and `--cache-target-free-bytes 118111600640 --cache-partial-age-days 7` at
bootstrap. The free-space target is 110 GiB and applies to the cache filesystem.
The build still enforces its own space checks. Cleanup skips locked entries and
never removes runs or published images.

Build workers enable systemd CPU and memory accounting. Their exit log includes
`PIB_IMAGE_RESOURCE_USAGE` with the worker cgroup peak, CPU usage, Docker memory at exit,
and filesystem free space. Docker memory is a point-in-time measurement. Measure
its service cgroup separately when assessing peak host memory. Leave hard memory
limits unset until cold and warm runs establish a safe limit.

## Existing hosts and rollback

Back up settings, the trusted selector and recipe snapshots, root-owned helpers, sudoers, systemd and tmpfiles definitions in a root-owned backup directory. Record the account, root PARTUUID, storage paths, publication index, release markers and lock inode.

### Maintenance window and service transition

Disable affected workflows and external triggers, including tag pushes and manual publication. Pause manual preparation, builds, flash and cleanup. Inspect queued jobs, approval waits and release uploads. Drain or cancel work and verify detached preparation and build units have exited. Check processes, open files and nonblocking lock probes in the normal lock order. Stop the idle runner and HTTP service, then back up the publication index. Keep admission closed if writers remain.

Preserve effective storage paths, including implicit defaults. Verify filesystem identities, lock ownership and inode, and retained artifact checksums. Install the reviewed host configuration and rendered tmpfiles rule; refresh helpers and sudoers with the trusted selector and snapshot in place. Validate sudoers and systemd units. The HTTP unit is installed separately from helper refresh. Preserve its enablement and reviewed drop-ins; use an explicit port Environment setting for a custom port, with no EnvironmentFile. Restart it through the documented service helper and check health, feed, icon and artifact.

Align the runner label with all workflow routes before reopening admission. Use a fresh local canary and verify the host and publication index. An Actions canary publishes to the LAN even when release upload is disabled; obtain authorization for LAN publication before dispatch. For rollback, freeze and drain again, restore the saved configuration, helpers, selector, snapshots, sudoers, tmpfiles and HTTP unit together, then restore matching workflow routing and runner label. Verify host health and a fresh canary before reopening. Preserve valid publication records and immutable inputs. Do not reuse pre-transition jobs or replace active lock inodes.

## Changing portable settings

Bootstrap accepts existing settings only when the newly resolved
`host.json` is byte-for-byte identical. The refresh command reads existing
settings.
Passing different account, path or cache-policy flags to an installed host
therefore requires a planned migration. Use the maintenance window and
backup above. Plan for storage and ownership changes, re-render the
affected helpers and service definitions together, and verify run and
publication paths before resuming work. For a rebuilt host, choose the new
settings during first bootstrap. For one-off cache cleanup with the
current settings, use the [shared cache commands](#shared-cache).

Use [disposable host acceptance](portable-builder-acceptance.md) to verify
clean provisioning and cold/warm builds. Physical boot acceptance requires
separate authorization.

See [build optimizations](build-optimizations.md) for active safeguards and pending rollout gates.

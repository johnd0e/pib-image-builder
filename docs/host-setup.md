# Build host checks and maintenance

For a new host, follow the [provisioning sequence](#provisioning-sequence).
Use the procedures below to check an installed host, refresh privileged
helpers, recover disk space, maintain the LAN service or inspect an SD card.

## Provisioning sequence

Use [portable host setup](portable-builder.md#host-setup) to select the
account and storage, run preflight and bootstrap the host. Then follow the
[first deployment guide](deploy-builder.md#check-and-provision-the-host) to
prepare and verify a first image. See the [release workflow](release-workflow.md)
for the stable tag trigger and manifest upload rules.

## Verify the build host

After bootstrap, a tool or storage change, or a Docker configuration change,
run these checks as the configured build account from the trusted checkout:

```bash
python3 scripts/host-settings.py check-storage
sudo -n /usr/local/sbin/pib-build-control check
bash scripts/check-build-host.sh
```

- `check-storage` checks the recorded stage, cache, data and HTTP state filesystem devices
  and rejects symlinks in their paths.
- The guarded `check` verifies installed host readiness. It checks the
  configured root and PARTUUID, storage guards, build data capacity, cgroup v2,
  `unshare`, pinned tools, Docker, the loop control device, the constrained
  sudoers policy, the persistent build lock and the enabled, active Imager service. The
  Docker OCI probe loads and removes a uniquely named small image. On the
  tested Docker Engine, the containerd image store accepted it and classic
  overlay2 rejected it. Require `RUNNER_CHECK=PASS`. Use the wrapper so checks
  that require root use the intended permissions. A build exercises actual
  loop attachment, mounts and image preflight.
- `check-build-host.sh` adds rendered checkout-to-install comparisons for the
  wrapper, validator, health checker, raw cleanup helper and tmpfiles rule,
  and checks that the rendered recipe has a matching trusted snapshot. It
  checks lock ownership and mode, waits for an exclusive lock probe with a
  heartbeat, and runs guarded health. Expect `BUILD_HOST_PREFLIGHT=PASS`.
  With no cleanup options it performs no build or cleanup. See
  [failed raw cleanup](#recover-space-from-failed-build-runs) for the optional
  preparation checks and capacity override.

When direct access is unavailable and the runner is online, run
**Actions → Inspect PIB image build host → Run workflow** on the default
branch. The report includes the root device and PARTUUID, capacity of `/`,
disk usage in build and runner directories, current and versioned Imager
publication records, wrapper synchronization, trusted recipe selection and
guarded health. Supply a stable-version immutable `run_id` to include worker
status and recent logs. The guarded health result reports the build data
filesystem capacity, which can differ from capacity of `/`. Read
`CI_WRAPPER_SYNC=MATCH`, `TRUSTED_RECIPE_CHECK_EXIT=0` and
`RUNNER_HEALTH_EXIT=0` with `RUNNER_CHECK=PASS`. The completion marker means
the diagnostic finished. The workflow reports the individual check results
and performs the OCI probe, with no build, repair or cleanup. Use the full
checkout-based preflight before relying on all helper comparisons or lock
availability.

## Refresh the installed CI helpers

Drain preparation and build workers. Use a trusted checkout on the configured
host after a change to the recipe or managed helpers:

```bash
sudo bash scripts/update-pib-image-builder-helpers.sh --expected-root-partuuid PARTUUID
```

Use the PARTUUID of the mounted root device. The command checks it against
the recorded identity and validates the configured storage. It renders and
installs the root-owned trusted recipe selector and snapshot. It then
acquires the shared build lock and refreshes the installed wrapper, lock
validator, health checker and failed-raw cleanup helper under
`/usr/local/sbin`. It installs the tmpfiles rule and sets
`/run/lock/pib-image-build.lock` to mode `0660` with the build account's
primary group. The tmpfiles rule re-establishes the lock at boot. To repair
only the rule and existing lock, use `--lock-only`. Keep the existing lock
inode in place.

Require `PIB_HOST_HELPERS_UPDATE=PASS` and rerun the
[host checks](#verify-the-build-host). The refresh uses the existing
[portable host settings](portable-builder.md#changing-portable-settings).
Stage checkout changes as the build account before preparing or forking a
run. The [staged recipe procedure](#prepare-resume-fork-or-build-an-immutable-run)
covers that step separately. See [LAN service maintenance](#always-on-imager-lan-service)
when the running server needs the staged code. The helper refresh does not install, enable, or restart the HTTP unit.
Use bootstrap or the documented host cutover for unit changes.

## Prepare, resume, fork, or build an immutable run

Follow the [immutable run procedure](release-workflow.md#work-with-immutable-runs)
for preparation, resume, fork, local build and tag selection. That procedure
explains when a checkout change needs both staging and a trusted snapshot
refresh.

## Always-on Imager LAN service

Bootstrap enables and starts `pib-image-http.service` on TCP port `8765`.
The server serves the current catalog at `/os-list.json` and verified
candidate images to private-IP clients. Keep the port on a trusted LAN
because the service has no client authentication. Use a stable LAN address
for manifests with direct image URLs.

After staging updated server code with `bash scripts/prepare-run.sh stage`
as the build account, an administrator can restart the service:

```bash
sudo bash scripts/restart-image-http.sh
```

Expect `IMAGE_HTTP_READY=PASS`. The restart helper waits for `/healthz` to
return catalog format 2. To inspect the running service:

```bash
systemctl status pib-image-http.service --no-pager --full
curl --fail http://127.0.0.1:8765/healthz
```

Use the [release guide](release-workflow.md#publish-a-run-to-the-lan) for
catalog updates and verification from a LAN client.

### Recover publication access for a completed image

The root worker grants the configured build group access to candidate
directories and image files. For an older completed run with root-only
access, refresh the installed helpers, then use the guarded repair:

```bash
sudo -n /usr/local/sbin/pib-build-control repair-publication RUN_ID VARIANT
```

The repair holds the shared build lock and verifies passing status,
provenance and the image SHA-256 before granting access to the verified
files. Retry publication with the same run ID and variant.

## Recover space from failed build runs

For planned cleanup during a new version or fork dispatch, pass the exact
failed raw run IDs to `scripts/dispatch-build.sh`. A dispatch using an
existing `run_id` cannot request cleanup. For example, after independently
verifying the failed run and selecting a prepared fork source:

```bash
scripts/dispatch-build.sh --fork-run-id "$PREPARED_SOURCE_RUN_ID" \
  --variant pib5edu --cleanup-failed-raw-run-ids "$FAILED_RAW_RUN_IDS"
```

Set `FAILED_RAW_RUN_IDS` to a comma-separated list. Eligible runs must have
failed at `seed_image_preflight` or `pimod_build`. A PIMOD failure requires a
passing seed status or, when seed status is absent, an explicit PIMOD failure
in the seed log. The helper rejects runs with candidate output, a passing
variant status, an attached loop device or a process using the raw.

The workflow validates the requested fork before cleanup, waits up to ten
minutes for the exclusive lock probe, then invokes the guarded raw cleanup
helper. The helper takes the exclusive build lock and verifies each raw
before deleting it. Logs, inputs and candidate directories are retained.
The normal health and capacity checks run after cleanup, before input
downloads. For an explicitly approved lower capacity, use `--min-free-gib`
with an integer from 1 to 100. This waives only the 100 GiB check when it is
the sole health failure and the available space meets the specified floor.
The build's separate seed and variant space checks still apply. See
[runner recovery](runner-operations.md#direct-worker-progress-and-recovery)
before retrying a failed or still-active worker.

For a one-time space recovery, use
[`recover-build-host-space.sh`](../scripts/recover-build-host-space.sh)
as root with `--expected-root-partuuid PARTUUID --target-free-bytes BYTES`.
It previews eligible failed raws and unpublished candidates. Review every
selection before adding `--apply`. It refuses to apply a plan that cannot
reach the target. Logs and immutable inputs are retained. Before electing
`--delete-legacy-e2-images`, independently verify that no external release
manifest references those bundles. The local publication index cannot
establish that.

## Read-only SD inspection

The legacy SD inspection helper requires an NVMe-root host. Confirm the
mounted root and the intended card's 32-character CID before using
[`pib-inspect-sd-firstboot`](../recipe/pib-inspect-sd-firstboot).
Copy the helper to a unique temporary path and invoke that copy with the
expected CID. The helper deletes its own script on exit. It refuses a
mounted root partition, mounts the selected card read-only with journal
replay disabled and unmounts it on exit. Enter the host sudo password only
at the terminal prompt. Check the output and exit status, then use the
[first-boot guide](first-boot.md) for physical readiness and recovery.

## Limits and failure handling

See [runner operations](runner-operations.md) for service and worker recovery.
For a worker startup failure, verify the host cgroup v2 mount with
`findmnt --mountpoint /sys/fs/cgroup` and inspect the unit journal. PIMOD's
recursive bind and unmount operations run inside a private mount namespace.
A missing cgroup mount requires host recovery before retrying. Arrange any
required reboot with the operator and recheck host health afterward.

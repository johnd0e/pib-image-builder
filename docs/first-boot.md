# First boot on a PIB robot

For per-device identifiers and SSH keys, see [device identity](device-identity.md).

## Before powering on

Flash the image for your hardware variant and apply any needed network
customization in Raspberry Pi Imager. First boot can install the bundled
applications offline. Network access is useful for remote diagnosis.

Use media with enough free space for both the staged Docker archive and the
imported layers. The image ships the pinned ARM64 container images in
`/opt/pib-image/oci/containers.tar`. First boot verifies or imports them locally,
then starts the selected Docker Compose profiles with pulling and building
disabled. Keep the Pi powered while it works. Avoid running Docker maintenance,
pruning, or manually starting the application stack during first boot.

## Follow progress

The PIB desktop opens a terminal while first boot is incomplete. It shows the
current stage, elapsed time, imported image count, and last reported image.
The elapsed timer can advance while the count stays unchanged during a large
import. Headless boots perform the same work and write the same technical log.

The display closes eight seconds after reporting readiness. If the service
reaches a failed state, the display waits for Enter. Readiness includes checks
for running Compose services, the pinned voice health check, Marimo, the local
Cerebra UI, and the Flask API after database migration.

The desktop opens System / Hardware IDs after readiness. A failed browser
launch is retried in the current session. Chromium uses a loopback debugging
endpoint to confirm the requested page. Local processes with access to that
endpoint can inspect or control the browser session.

## Inspect the Pi

From a shell on the Pi, use the read-only inspection helper from a checkout.
Run it with sudo if access to logs or status files is restricted.

```bash
bash scripts/inspect-image-first-boot.sh --lines 80
```

Without a checkout, use these commands.

```bash
systemctl status pib-first-boot.service --no-pager
sudo journalctl -b -u pib-first-boot.service --no-pager -n 80
sudo tail -n 80 /var/log/pib-firstboot.log
df -h / /var/lib/docker /opt/pib-image
```

A nonempty `/var/lib/pib-image/firstboot-complete` records verified
readiness. Read `/var/lib/pib-image/firstboot-failed`, if present, with the
journal and technical log. A failure record can refer to an earlier attempt,
so check the current service state before intervening.

## First-boot measurements

The private `/var/log/pib-firstboot-metrics.log` contains `PIB_FIRSTBOOT_METRIC_V1`
records. The desktop
display keeps its existing progress view. Each record identifies the boot and
attempt, operation, image reference where applicable, state, elapsed seconds
and exit status. A dash means the value is unavailable or inapplicable.
Elapsed values use guest monotonic uptime, sampled to 0.01 seconds.

- `precheck` records whether each pinned reference was usable, missing,
  mismatched or failed its rootfs probe before import.
- `load` measures the single Docker archive import. `skipped` means the
  existing images were usable. Shared layers and buffered Docker output
  prevent reliable attribution of import time to individual images.
- `verify` measures each reference's identity and rootfs checks after import
  or skip. This is verification time, not individual import time.
- `compose` covers Compose startup and waiting for running services.
  `cleanup` covers archive removal and its flush. `firstboot` covers the
  script invocation through cleanup.

Retries have separate attempt IDs. An interrupted or failed attempt can have
incomplete records. The ARM64 boot test retains the records in
`firstboot-metrics.log` beside its private console logs when available.
The adjacent `firstboot-metrics.json` identifies the candidate and groups load
outcomes, verified references and completion by boot and attempt. A missing
load outcome or incomplete attempt does not indicate a cache hit. Report
completeness also requires exactly one successful verification per reference
in the OCI manifest. This does not change VM acceptance for older images.
Older images may have no records. Compare the same candidate and initial
Docker state; VM timings depend on host CPU, memory and storage.

## Recover from failure

- For a transient failure, let systemd retry after 60 seconds. If power was
  interrupted, boot the Pi again. First boot rechecks local image identities
  and root filesystems. Docker may reuse existing layers, although the
  service may read the archive again.
- For insufficient space, check the filesystem that holds Docker's data and
  restore free space or use larger media. Keep the staged archive available
  while first boot is incomplete.
- First boot can journal and repair certain missing image layers by
  reimporting from the pinned archive. It stops if repair detects unrelated
  containers or tags. Persistent layer damage after reimport requires
  storage investigation. Avoid forcing image removal or deleting the repair
  journal. Images with multiple tags require operator intervention. Automatic
  repair stops before removing containers or tags in this case. Single-tag
  images are removed by ID without force.
- Invalid build metadata, a missing archive when an import is required, or
  persistent Docker storage damage can stop automatic retries. Collect the
  status and logs, correct the reported cause, then boot again. If the image
  or storage cannot be recovered, reflash a verified image on healthy media
  after preserving any data you need.

After readiness checks pass, first boot flushes the imported data, writes the
completion marker atomically, and removes the temporary archive. An interrupted
cleanup can finish on the next boot. The OCI manifest and build evidence remain.
The removed archive is no longer available for later Docker storage repair.
For build-time behavior and differences from the standard installer, see
[installer parity](installer-parity.md#installation-image-size).

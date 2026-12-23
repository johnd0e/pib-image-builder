# First boot on a PIB robot

For per-device identifiers and SSH keys, see [device identity](device-identity.md).

## Before powering on

Flash the image for your hardware variant and apply any needed network
customization in Raspberry Pi Imager. First boot can install the bundled
applications offline. Network access is useful for remote diagnosis.

Use media with enough free space for both the staged Docker archive and the
imported layers. The image ships the pinned ARM64 container images in
`/opt/pib-e2/oci/containers.tar`. First boot verifies or imports them locally,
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
systemctl status pib-e2-first-boot.service --no-pager
sudo journalctl -b -u pib-e2-first-boot.service --no-pager -n 80
sudo tail -n 80 /var/log/pib-e2-firstboot.log
df -h / /var/lib/docker /opt/pib-e2
```

A nonempty `/var/lib/pib-e2-image/firstboot-complete` records verified
readiness. Read `/var/lib/pib-e2-image/firstboot-failed`, if present, with the
journal and technical log. A failure record can refer to an earlier attempt,
so check the current service state before intervening.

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

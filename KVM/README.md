# Disposable ARM64 KVM builds

**Experimental.** The standard workflow builds directly on the ARM64 host.
The KVM route is currently unused because it adds guest provisioning, boot,
input and artifact transfer, and storage overhead. Keep it as an optional
experiment until its isolation benefits justify those costs.

The KVM route runs preparation, Docker, PIMOD, loop mounts and PiShrink inside
a disposable guest. The host launcher runs as an ordinary account with access
to /dev/kvm and a private job directory. It does not use sudo, the host Docker
socket, host filesystem mounts or host block devices. The guest has network
access for package installation and downloads. Restrict its egress at the
network boundary if the host or LAN exposes sensitive services. QEMU user-mode
networking can reach host services.

## Prepare a base once

Use an ARM64 Debian trixie guest with a standalone qcow2 disk, UEFI firmware,
and its root filesystem on the emulated NVMe partition. Provide at least
200 GiB of virtual disk space and enough free space in the root filesystem
for the prepared inputs and a 70 GiB build workspace. The host needs space for
the input copy, overlay, cache and returned artifacts. Install QEMU with KVM,
qemu-img, AAVMF firmware, git, Python 3 and zstd on the host. The invoking
account must already have read/write access to /dev/kvm.

Boot the base in QEMU using the same NVMe device, UEFI code and variables,
virtio network and the marker below. Configure networking and a console for
one-time administration. The marker must be present for provisioning.

    -fw_cfg name=opt/pib-build/guest,string=1

Inside the guest, copy the repository's KVM/provision-kvm-guest.sh,
KVM/kvm-guest.py and KVM/pib-kvm-build.service into one directory.
Run the provisioning script as root there. It records the guest root device, PARTUUID and fixed guest layout in the sealed base. Builds check them against the running guest
before starting the worker with explicit guest identity settings. The guest uses
the canonical stage and data layout; runs rendered for a different layout are
rejected. Reprovision the base if its root identity changes.
The script installs pinned build tools,
Docker and an internal pib account in the guest only. Shut down the guest,
remove any provisioning credentials and temporary checkout, and seal the
standalone qcow2. Confirm its SHA-256 and keep it immutable. Do not boot the
sealed base for subsequent builds. The base must not contain build data,
operator secrets or an existing /home/pib/pib-image-stage.

## Run

Use paths on the host. The job directory must not exist and its parent must
already exist. Supply a password hash file with mode 0600 and an authorized
public keys file. These inputs are copied into the guest and incorporated into
the target image. Keep the job and credentials private.

    python3 KVM/kvm-build.py \
      --version v0.7.23 --variant pib5edu \
      --base /srv/pib/base.qcow2 --base-sha256 BASE_SHA256 \
      --firmware-code /usr/share/AAVMF/AAVMF_CODE.fd \
      --firmware-vars /usr/share/AAVMF/AAVMF_VARS.fd \
      --password-hash-file /private/pib-password-hash \
      --authorized-keys /private/authorized_keys \
      --cache /srv/pib/download-cache --job /srv/pib/jobs/job-001

Add --direct-llm to omit Smart Chats. For an existing prepared run, replace
--version with --run /path/to/runs/RUN_ID and omit --cache. The frozen recipe
must use the canonical host paths. A changed recipe requires a fresh prepared
run or a new version-mode build.

The host resolves both release tags independently and checks the returned
source commits. It receives only named files into quarantine, checks the
compressed and extracted hashes, verifies provenance and writes candidate
and status files under JOB/results. Logs are in JOB/console.log,
JOB/qemu.log and JOB/quarantine. The guest overlay, input archive and firmware
variables are removed after the process stops. On a host crash, inspect the
private job directory for these sensitive files and remove them after ensuring
QEMU has stopped. A failed or interrupted job can be retried with a new job
directory.

## Shared download cache

The optional --cache uses the existing content-addressed cache format. The
launcher snapshots verified objects into the guest, imports new objects after
a successful build and updates usage timestamps. Image aliases are checked
against the decompressed image before import. Tree caches and Docker image
stores remain guest-local. Each job copies the shared objects, so allow space
for the snapshot and returned new objects. The output limit includes cache
objects. Set --max-output-gib and --timeout to suit the workload.

Preview age and size cleanup before applying it.

    python3 recipe/pib_download_cache.py --root /srv/pib/download-cache prune \
      --older-than-days 30 --max-size-bytes 107374182400 \
      --target-free-bytes 53687091200 --partial-older-than-days 3

Add --apply to perform the cleanup. The cache uses per-object locks and
last-use timestamps. The existing clear command removes the entire cache.

## Imager manifest

Generate the manifest from the returned results after serving the candidate
through the LAN image service. Set PIB_IMAGE_IMAGER_BASE_URL to that service's
base URL and point PIB_IMAGE_RUNS_ROOT, PIB_IMAGE_LOGS_ROOT and
PIB_IMAGE_CANDIDATE_ROOT at the corresponding JOB/results directories. The
generator prints the run ID and manifest path through its normal output
contract. A single variant uses a name such as
pib5edu-v0.7.23.rpi-imager-manifest. Multiple variants use
pib-multi-v0.7.23.rpi-imager-manifest. The run ID remains in the image URL
and provenance for immutable artifact lookup.

## Test a built image in KVM

The manually dispatched **Test PIB image boot** workflow boots a single
candidate from an immutable build run. It uses ARM64 KVM and a Debian generic ARM64
kernel with virtio devices and an emulated xHCI USB controller. A virtual
USB keyboard creates a guest USB bus without attaching host devices. The source image is decompressed into a private
job directory. Its root partition is expanded on that copy to simulate the
Pi first-boot resize, and the guest writes only to a disposable qcow2 overlay.
Network access is restricted by QEMU. A test-only NoCloud seed and an explicit
request for cloud-init.target replace Pi-specific datasource activation. The
default observer waits for first-boot completion, checks the service exit status
and Cerebra HTTP response, then powers off the guest. Diagnostic mode captures
container startup state and stops early without establishing a full pass.
See the [boot-test guide](../docs/image-boot-test.md) and the
[preparation](../skills/pib-vm-prepare/SKILL.md) and
[run](../skills/pib-vm-boot-test/SKILL.md) skills.
The runner needs access to /dev/kvm, QEMU, Debian package indexes and download
access, and space for the sparse raw image, overlay and kernel kit. The kit is
downloaded without installing host packages. Console and QEMU logs remain in
`~/pib-image-boot-tests/<workflow-run>-<attempt>/`; large temporary files are
removed after the test. Inspect these private logs on the host if the test
fails. A hard host crash may leave temporary files for manual cleanup.

This test uses a generic kernel and virtual devices. It does not validate the
Pi firmware, the Pi kernel, hardware-specific services or desktop interaction.
Physical acceptance remains necessary for those properties.

For a local run on the ARM64 builder, use a new private job directory:

```bash
python3 scripts/boot-test-run.py --image /path/to/candidate.img.zst --sha256 EXPECTED_SHA256 \
  --job "$HOME/pib-image-boot-tests/local-001" --timeout 3300
```

## Local checks

From the repository root, run `python3 KVM/test-kvm-build.py`.

## Acceptance

Local tests cover archive validation, transfer restrictions and result integrity.
Full build acceptance and a second build with a changed recipe require recorded
results on an available host.
The generated image requires the usual physical Pi boot acceptance.

## ARM64 host observations, 2026-12-21

On the dedicated ARM64 host, the provisioning log in
`/home/pib/pib-kvm-acceptance-20261221/provision-final.log` records successful
completion of `pib-kvm-provision.service` and a guest poweroff. The host retained
`provisioning-final.qcow2` and a filesystem check log. The directory also contains
`console-verified.log` showing Debian reaching its login prompt.

The retained `base.qcow2` has SHA-256
`b4af07889a2fd4283adea917c7aa985f3d70ee79e1608821833b7757baa5e854`.
The inspected logs and files do not establish that the launcher completed a
PIB image build. No `PIB_KVM_BUILD=PASS`, guest build pass marker, or KVM result
status was found in the inspected host locations. The successful ADVANCED
v0.7.23 builds used the direct host route. Full KVM acceptance remains pending
until a result and its checksums are recorded.

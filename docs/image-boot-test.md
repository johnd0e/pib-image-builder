# Disposable ARM64 image boot tests

## Prepare

Use an ARM64 Linux host with KVM and an account with read/write access to
/dev/kvm. The runner needs Python 3.9 or newer, QEMU system ARM,
zstd, util-linux, coreutils, apt, dpkg, kmod, findutils, cpio and e2fsprogs.
Debian package indexes and network access to Debian repositories are needed
to download the generic ARM64 kernel and static BusyBox. The preflight checks
local package metadata; the kernel download verifies actual repository access.
The VM uses 6 GiB of RAM. Allow at least 55 GiB of free space in a private
job parent on the desired storage volume.

Create the parent as the runner account, then check it.

~~~bash
mkdir -p -m 700 "$HOME/pib-image-boot-tests"
python3 scripts/boot-test-check-host.py --job-parent "$HOME/pib-image-boot-tests"
~~~

The checker requires an owned, private directory and checks available memory,
KVM acceleration, tools, package metadata and space. The runner repeats the
check automatically. Existing directories must already have private permissions.

## Run

~~~bash
python3 scripts/boot-test-run.py --image /path/to/candidate.img.zst --sha256 EXPECTED_SHA256 \
  --job "$HOME/pib-image-boot-tests/new-job" --timeout 3300
~~~

Alternatively dispatch **Test PIB image boot** on the default branch. Supply
the build run ID and variant, such as pib4edu or pib5edu. The workflow verifies
the selected manifest and image size; the runner verifies the compressed image
SHA-256 before unpacking. Set job_parent to an absolute private directory to
use another volume. The default is ~/pib-image-boot-tests on the runner.
The workflow allows 120 minutes, including preparation and shutdown.

The runner supports the PIB layout with VFAT p1 and ext4 root p2. It boots
the disposable decompressed raw file directly; the compressed source remains
read-only and only logs are retained. The VM checks actual startup, while image
preflight checks installed paths and units.

A pass requires the first-boot completion marker, a successful service status,
HTTP 200 from Cerebra and running containers. Diagnostic mode captures startup
state and reports DIAGNOSTIC_CAPTURED; it does not establish a full pass.
Use `--diagnose` for the local runner or enable `diagnose` in Actions to
capture startup state. Diagnostic mode may remain quiet during guest startup.
Progress appears in the Actions log while the guest runs. Inspect console.log
and qemu.log in the private job directory for failures. The console can contain
sensitive first-boot output and should remain private.

The generic kernel, virtual devices and test-only NoCloud seed cannot validate
Pi firmware, the Pi kernel, physical peripherals or desktop interaction.

## Clean up

The runner removes large work files on normal exit and retains logs. For a
stopped workflow job, dispatch the workflow with cleanup_job set to the
**Actions run ID and attempt**, for example 123456789-1. Leave run_id empty and
supply the same job_parent if it was customized. The cleanup command can also
be used locally for a job with that ID.

~~~bash
python3 scripts/boot-test-cleanup.py 123456789-1 --job-parent "$HOME/pib-image-boot-tests"
~~~

Cleanup acquires the job lock and refuses active jobs or unexpected symlinks.
For a local job with another name, first confirm that the runner and QEMU have
stopped, then remove only its work files. Preserve logs as needed.

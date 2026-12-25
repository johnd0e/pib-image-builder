# Disposable ARM64 image boot tests

## Prepare

Use an ARM64 Linux host with KVM and an account with read/write access to
/dev/kvm. Install QEMU system ARM and qemu-img, zstd, util-linux, coreutils,
apt, dpkg, kmod, findutils, cpio and e2fsprogs using the host's package
manager. Debian package indexes and network access to Debian repositories
are needed to download the generic ARM64 kernel and static BusyBox.
The guest network is restricted. Allow at least 55 GiB of free space in a
private job parent. Check the host before running:

```bash
python3 KVM/check-boot-host.py --job-parent "$HOME/pib-image-boot-tests"
```

Create the private parent with `mkdir -p -m 700` if it does not exist.
The script checks prerequisites without modifying the host. The test runner
downloads its kernel kit and creates a disposable overlay for each test.

## Run

```bash
python3 KVM/boot-image.py --image /path/to/candidate.img.zst \
  --job "$HOME/pib-image-boot-tests/new-job" --timeout 3300
```

Alternatively dispatch **Test PIB image boot** on the default branch with the
immutable build run ID. The workflow expects one candidate in that run.
A pass requires the first-boot completion marker, a successful service status,
and an HTTP response from Cerebra. Diagnostic mode captures startup state only.
The generic kernel and virtual devices cannot validate Pi firmware, physical
peripherals or desktop interaction.

Inspect console.log and qemu.log in the private job directory on failure.
The runner removes large temporary files on normal exit. After a host crash,
use `python3 KVM/cleanup-boot-test.py JOB_ID` for a stopped workflow job, or
inspect a local job and remove its temporary files only after confirming QEMU
has stopped. Logs may contain sensitive system information.

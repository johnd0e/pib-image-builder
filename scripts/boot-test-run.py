#!/usr/bin/env python3
"""Boot a disposable copy-on-write PIB image on ARM64 KVM using a Debian virt kernel."""
import argparse
import gzip
import hashlib
import json
import lzma
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from boot_test_common import job_lock, remove_work_files
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "KVM"))
from qemu_virt import machine_args

INIT = r"""#!/bin/busybox sh
set -eu
export PATH=/bin
/bin/busybox mount -t proc proc /proc
/bin/busybox mount -t sysfs sysfs /sys
/bin/busybox mount -t devtmpfs devtmpfs /dev
for module in /modules/*.ko; do
  [ -f "$module" ] || continue
  /bin/busybox insmod "$module" || true
done
i=0
while [ ! -b "/dev/vda@PART@" ] || [ ! -b /dev/vdb ]; do
  i=$((i+1))
  [ "$i" -lt 60 ] || { echo PIB_BOOT_TEST=DISK_TIMEOUT; exec sh; }
  /bin/busybox sleep 1
done
/bin/busybox mount -t ext4 -o rw "/dev/vda@PART@" /newroot
/bin/busybox mkdir -p /newroot/usr/lib/modules
/bin/busybox mount -t ext4 -o ro /dev/vdb /newroot/usr/lib/modules
/bin/busybox mkdir -p /newroot/etc/systemd/system/multi-user.target.wants /newroot/usr/local/lib
# The virtual platform has no Raspberry Pi datasource. Supply a local seed
# and explicitly request cloud-init.target in the test observer unit.
/bin/busybox mkdir -p /newroot/var/lib/cloud/seed/nocloud /newroot/etc/cloud/cloud.cfg.d
printf 'instance-id: pib-kvm-boot-test\n' > /newroot/var/lib/cloud/seed/nocloud/meta-data
printf '#cloud-config\n' > /newroot/var/lib/cloud/seed/nocloud/user-data
printf 'datasource_list: [NoCloud, None]\nnetwork: {config: disabled}\n' > /newroot/etc/cloud/cloud.cfg.d/99-pib-kvm-boot-test.cfg
/bin/busybox cp /observer.service /newroot/etc/systemd/system/pib-boot-test.service
/bin/busybox cp /observer /newroot/usr/local/lib/pib-boot-test
/bin/busybox chmod 755 /newroot/usr/local/lib/pib-boot-test
/bin/busybox ln -s /etc/systemd/system/pib-boot-test.service /newroot/etc/systemd/system/multi-user.target.wants/pib-boot-test.service
/bin/busybox mkdir -p /newroot/proc /newroot/sys /newroot/dev
/bin/busybox mount --move /proc /newroot/proc
/bin/busybox mount --move /sys /newroot/sys
/bin/busybox mount --move /dev /newroot/dev
# The Pi firmware normally runs the SD-card expansion step. The direct
# kernel boot used here needs the same filesystem growth on the test copy.
/bin/busybox chroot /newroot /usr/sbin/resize2fs /dev/vda@PART@
exec /bin/busybox switch_root /newroot /sbin/init
"""
SERVICE = """[Unit]
Description=Observe disposable PIB boot test
After=local-fs.target
Wants=cloud-init.target
[Service]
Type=simple
ExecStart=/usr/local/lib/pib-boot-test
StandardOutput=append:/dev/ttyAMA0
StandardError=append:/dev/ttyAMA0
[Install]
WantedBy=multi-user.target
"""
DIAGNOSTIC = r"""#!/bin/bash
set -u
export SYSTEMD_PAGER=cat PAGER=cat
echo PIB_BOOT_TEST=OBSERVER_STARTED
stage_seen=0
for ((i=0; i<@SECONDS@; i+=10)); do
  if [[ -s /var/log/pib-firstboot.log ]] &&
     grep -q '^Stage: starting PIB and Cerebra services\.' /var/log/pib-firstboot.log; then
    ((stage_seen+=10))
  fi
  if [[ -s /var/lib/pib-image/firstboot-complete || -s /var/lib/pib-image/firstboot-failed ]] || (( stage_seen >= 180 )); then
    echo PIB_BOOT_DIAGNOSTIC=BEGIN
    if [[ -d /dev/bus/usb ]]; then echo PIB_BOOT_USB=AVAILABLE; else echo PIB_BOOT_USB=MISSING; fi
    systemctl show pib-first-boot.service -p ActiveState -p SubState -p ExecMainStatus
    timeout 20 docker ps -a --format 'CONTAINER {{.Names}} {{.Status}}' || true
    timeout 20 docker ps -aq | while read -r id; do
      [[ -n "$id" ]] || continue
      timeout 10 docker inspect --format 'STATE {{.Name}} {{.State.Status}} restart={{.RestartCount}} {{if .State.Health}}health={{.State.Health.Status}} {{range .State.Health.Log}}exit={{.ExitCode}} {{end}}{{end}}' "$id" || true
    done
    python3 - <<'PYERROR'
from pathlib import Path
import re
p=Path("/var/log/pib-firstboot.log")
if p.is_file():
    text=p.read_text(errors="replace")
    patterns = (
        ("missing_device", r'error gathering device information while adding custom device "(/dev/[A-Za-z0-9._/-]+)"'),
        ("missing_bind", r'bind source path does not exist: (/[-A-Za-z0-9._/]+)'),
        ("dependency_failed", r'dependency failed to start: (?:container )?([A-Za-z0-9_.-]+)'),
        ("unhealthy", r'container ([A-Za-z0-9_.-]+) is unhealthy'),
    )
    for kind, pattern in patterns:
        for value in sorted(set(re.findall(pattern, text, re.I)))[:10]:
            print("PIB_BOOT_ERROR=" + kind + " " + value)
    for label, pattern in (("no_space", "no space left on device"),
                           ("permission_denied", "permission denied"),
                           ("network_error", "network is unreachable")):
        if pattern in text.lower():
            print("PIB_BOOT_ERROR=" + label)
PYERROR
    python3 - <<'PYDIAG'
from pathlib import Path
for p in Path("/proc").iterdir():
    if not p.name.isdigit():
        continue
    try:
        args=(p/"cmdline").read_bytes().split(b"\0")
        name=Path(args[0].decode(errors="replace")).name
        if name in ("docker", "docker-compose"):
            verbs=[a.decode(errors="replace") for a in args[1:] if a in
                   (b"compose", b"up", b"ps", b"load", b"create", b"start", b"wait")]
            print("DOCKER_PROCESS",p.name,name,*verbs)
    except (OSError, IndexError):
        pass
PYDIAG
    if [[ -s /var/lib/pib-image/firstboot-failed ]]; then
      echo PIB_BOOT_PRIVATE_LOG_BEGIN
      awk '{ print "PIB_BOOT_PRIVATE_LINE " $0 }' /var/lib/pib-image/firstboot-failed
      tail -n 120 /var/log/pib-firstboot.log 2>/dev/null | awk '{ print "PIB_BOOT_PRIVATE_LINE " $0 }' || true
      echo PIB_BOOT_PRIVATE_LOG_END
    fi
    echo PIB_BOOT_TEST=DIAGNOSTIC_CAPTURED
    systemctl poweroff --no-block
    exit 0
  fi
  sleep 10
done
echo PIB_BOOT_TEST=DIAGNOSTIC_TIMEOUT
systemctl poweroff --no-block
"""



def run(*args, **kwargs):
    return subprocess.run([str(x) for x in args], check=True, **kwargs)


def output(*args):
    return subprocess.check_output([str(x) for x in args], text=True)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def prepare_kit(job, partition, seconds, diagnose=False):
    kit = job / "kit"
    kit.mkdir()
    packages = kit / "packages"
    packages.mkdir()
    deps = output("apt-cache", "depends", "linux-image-arm64")
    match = re.search(r"^\s*Depends:\s*(linux-image-[a-zA-Z0-9.+~-]+-arm64)\s*$", deps, re.M)
    require(match, "cannot resolve Debian ARM64 kernel package")
    run("apt-get", "download", match.group(1), "busybox-static", cwd=packages)
    root = kit / "root"
    root.mkdir()
    for package in packages.glob("*.deb"):
        run("dpkg-deb", "-x", package, root)
    kernels = list((root / "boot").glob("vmlinuz-*"))
    require(len(kernels) == 1, "expected one Debian generic kernel")
    version = kernels[0].name.removeprefix("vmlinuz-")
    if not (root / "lib").exists() and (root / "usr/lib").is_dir():
        (root / "lib").symlink_to("usr/lib", target_is_directory=True)
    modules = root / "lib/modules"
    require((modules / version).is_dir(), "kernel modules missing")
    run("depmod", "-b", root, version)
    init = kit / "initramfs"
    for name in ("bin", "proc", "sys", "dev", "newroot", "modules"):
        (init / name).mkdir(parents=True, exist_ok=True)
    busybox = next((p for p in (root / "bin/busybox", root / "usr/bin/busybox") if p.is_file()), None)
    require(busybox, "static busybox missing")
    shutil.copyfile(busybox, init / "bin/busybox")
    (init / "bin/busybox").chmod(0o755)
    (init / "bin/sh").symlink_to("busybox")
    module_paths = []
    for name in ("virtio_pci", "virtio_blk", "ext4", "virtio_net", "overlay", "xhci_pci"):
        lines = output("modprobe", "-d", root, "-S", version, "--show-depends", name)
        for line in lines.splitlines():
            if line.startswith("insmod "):
                path = Path(line.split()[1])
                if path not in module_paths:
                    module_paths.append(path)
    for index, path in enumerate(module_paths):
        if path.suffix == ".xz":
            data = lzma.decompress(path.read_bytes())
        elif path.suffix == ".gz":
            data = gzip.decompress(path.read_bytes())
        elif path.suffix == ".zst":
            data = subprocess.check_output(["zstd", "-dc", str(path)])
        else:
            data = path.read_bytes()
        (init / "modules" / f"{index:03d}.ko").write_bytes(data)
    for name, content in (("init", INIT.replace("@PART@", str(partition))),
                          ("observer", (DIAGNOSTIC if diagnose else Path(__file__).with_name("boot-test-guest-observer.sh").read_text(encoding="utf-8")).replace("@SECONDS@", str(seconds))),
                          ("observer.service", SERVICE)):
        (init / name).write_text(content, encoding="utf-8")
    (init / "init").chmod(0o755)
    (init / "observer").chmod(0o755)
    initrd = kit / "initramfs.cpio.gz"
    with initrd.open("wb") as target:
        listing = subprocess.Popen(["find", ".", "-print0"], cwd=init, stdout=subprocess.PIPE)
        cpio = subprocess.Popen(["cpio", "--null", "-o", "--format=newc"], cwd=init,
                                stdin=listing.stdout, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        listing.stdout.close()
        with gzip.GzipFile(fileobj=target, mode="wb", compresslevel=1) as zipped:
            shutil.copyfileobj(cpio.stdout, zipped)
        cpio.stdout.close()
        require(cpio.wait() == 0 and listing.wait() == 0, "initramfs creation failed")
    size = int(output("du", "-sb", modules).split()[0])
    modules_disk = kit / "modules.ext4"
    with modules_disk.open("wb") as disk:
        disk.truncate(max(512 * 1024**2, int(size * 1.4) + 128 * 1024**2))
    run("mkfs.ext4", "-q", "-F", "-d", modules, modules_disk)
    return kernels[0], initrd, modules_disk


GUEST_SHUTDOWN_SECONDS = 120

METRIC_RECORD = re.compile(
    rb"PIB_FIRSTBOOT_METRIC_V1 kind=(precheck|load|verify|compose|cleanup|firstboot)"
    rb" boot=[a-f0-9-]+ attempt=[a-f0-9-]+ ref=[a-zA-Z0-9._:/@+-]+"
    rb" state=(usable|missing|mismatch|probe_failed|success|failed|skipped)"
    rb" seconds=(-|[0-9]+(?:\.[0-9]+)?) exit=(-|[0-9]+)"
)
EXPECTED_IMAGE = re.compile(rb"PIB_BOOT_EXPECTED_IMAGE ([a-zA-Z0-9._:/@+-]+)")


def summarize_metrics(records, expected):
    attempts = {}
    for record in records:
        fields = dict(field.split("=", 1) for field in record.split()[1:])
        key = (fields["boot"], fields["attempt"])
        attempt = attempts.setdefault(key, {"boot": key[0], "attempt": key[1],
                                            "load": None, "prechecked": [], "verified": [],
                                            "stages": [], "script_completed": False})
        if fields["kind"] == "load":
            attempt["load"] = {k: fields[k] for k in ("state", "seconds", "exit")}
        elif fields["kind"] == "precheck":
            attempt["prechecked"].append(fields["ref"])
        elif fields["kind"] == "verify" and fields["state"] == "success":
            attempt["verified"].append(fields["ref"])
        elif fields["kind"] in ("compose", "cleanup") and fields["state"] == "success":
            attempt["stages"].append(fields["kind"])
        elif fields["kind"] == "firstboot" and fields["state"] == "success":
            attempt["script_completed"] = True
    for attempt in attempts.values():
        verified = attempt["verified"]
        attempt["missing"] = sorted(set(expected) - set(verified))
        attempt["unexpected"] = sorted(set(verified) - set(expected))
        attempt["complete"] = bool(expected and attempt["script_completed"]
                                   and attempt["load"] and attempt["load"]["state"] in ("success", "skipped")
                                   and not attempt["missing"] and not attempt["unexpected"]
                                   and set(attempt["prechecked"]) == set(expected)
                                   and len(attempt["prechecked"]) == len(set(expected))
                                   and set(attempt["stages"]) == {"compose", "cleanup"}
                                   and len(verified) == len(set(verified)))
    return list(attempts.values())


class ConsoleLines:
    """Interpret public console lines only, including across read boundaries."""
    def __init__(self):
        self.private = False
        self.pending = b""
        self.markers = []
        self.diagnostics = []
        self.metrics = []
        self.expected_images = set()

    def feed(self, chunk, final=False):
        self.pending += chunk
        lines = self.pending.split(b"\n")
        self.pending = lines.pop()
        if final and self.pending:
            lines.append(self.pending)
            self.pending = b""
        public = []
        for line in lines:
            line = line.rstrip(b"\r")
            if self.private and line.startswith(b"PIB_BOOT_PRIVATE_LINE "):
                record = line.removeprefix(b"PIB_BOOT_PRIVATE_LINE ")
                expected = EXPECTED_IMAGE.fullmatch(record) if len(record) <= 512 else None
                if expected:
                    self.expected_images.add(expected.group(1).decode("ascii"))
                elif len(record) <= 512 and METRIC_RECORD.fullmatch(record):
                    self.metrics.append(record.decode("ascii"))
                continue
            if line.startswith(b"PIB_BOOT_PRIVATE_LINE "):
                continue
            if line == b"PIB_BOOT_PRIVATE_LOG_BEGIN":
                self.private = True
                continue
            if line == b"PIB_BOOT_PRIVATE_LOG_END":
                self.private = False
                continue
            if self.private:
                continue
            if line.startswith(b"PIB_BOOT_TEST="):
                self.markers.append(line.decode(errors="replace"))
            if line.startswith((b"CONTAINER ", b"STATE ", b"DOCKER_PROCESS ",
                                b"ActiveState=", b"SubState=", b"ExecMainStatus=",
                                b"PIB_BOOT_ERROR=", b"PIB_BOOT_USB=")):
                self.diagnostics.append(line.decode(errors="replace")[:300])
            public.append(line)
        return public


def guest_deadline(deadline, terminal_at):
    return terminal_at + GUEST_SHUTDOWN_SECONDS if terminal_at is not None else deadline


def terminal_result(data):
    return re.search(rb"(?m)^PIB_BOOT_TEST=(PASS|FIRSTBOOT_FAILED|CEREBRA_HTTP_FAILED|DOCKER_FAILED|CONTAINERS_MISSING|RENAMED_PATH_MISSING|RENAMED_UNIT_MISSING|OLD_PATH_PRESENT|USB_MISSING|TIMEOUT|DISK_TIMEOUT|DIAGNOSTIC_CAPTURED|DIAGNOSTIC_TIMEOUT)\r?$", data) is not None

def check_guest_result(returncode, forced_stop, markers, diagnose):
    require(not forced_stop and returncode == 0,
            "QEMU did not shut down normally; inspect console.log and qemu.log")
    expected = "PIB_BOOT_TEST=DIAGNOSTIC_CAPTURED" if diagnose else "PIB_BOOT_TEST=PASS"
    require(expected in markers, "guest did not pass; inspect private console.log and qemu.log")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--sha256", required=True, help="expected compressed image SHA-256")
    parser.add_argument("--job", type=Path, required=True, help="new private directory")
    parser.add_argument("--run-id", default=None, help="candidate build run identifier")
    parser.add_argument("--variant", default=None, help="candidate image variant")
    parser.add_argument("--timeout", type=int, default=2400)
    parser.add_argument("--diagnose", action="store_true", help="capture container startup state")
    args = parser.parse_args()
    require(os.uname().machine == "aarch64" and os.access("/dev/kvm", os.R_OK | os.W_OK),
            "ARM64 KVM access required")
    require(args.timeout >= 60 and args.image.is_file(), "invalid image or timeout")
    run(sys.executable, Path(__file__).with_name("boot-test-check-host.py"),
        "--job-parent", args.job.absolute().parent)
    require(re.fullmatch(r"[0-9a-f]{64}", args.sha256), "invalid image SHA-256")
    print("BOOT_STAGE=verify_image", flush=True)
    require("," not in str(args.job.resolve()), "QEMU path cannot contain commas")
    with args.image.open("rb", buffering=0) as image:
        digest = hashlib.sha256()
        for chunk in iter(lambda: image.read(8 * 1024**2), b""):
            digest.update(chunk)
        require(digest.hexdigest() == args.sha256, "image SHA-256 mismatch")
        image.seek(0)
        print(f"BOOT_IMAGE={args.image.name} sha256={args.sha256}", flush=True)
        args.job.mkdir(mode=0o700, parents=False, exist_ok=False)
        job = args.job.resolve()
        with job_lock(job):
            run_guest(args, job, image)


def run_guest(args, job, image):
    try:
        raw = job / "base.raw"
        print("BOOT_STAGE=decompress", flush=True)
        with subprocess.Popen(["zstd", "-dc"], stdin=image, stdout=subprocess.PIPE) as z:
            copy = subprocess.run(["dd", f"of={raw}", "bs=4M", "conv=sparse", "status=none"], stdin=z.stdout)
            z.stdout.close()
            require(copy.returncode == 0 and z.wait() == 0, "image decompression failed")
        table = json.loads(output("sfdisk", "--json", raw))["partitiontable"]
        sector = table.get("sectorsize", 512)
        parts = table["partitions"]
        require(len(parts) == 2 and parts[0]["start"] < parts[1]["start"],
                "expected PIB boot p1 and root p2")
        partition = 2
        for part, expected in zip(parts, ("vfat", "ext4")):
            probe = output("blkid", "-p", "-O", str(part["start"] * sector),
                           "-s", "TYPE", "-o", "value", raw).strip()
            require(probe == expected, f"expected {expected} partition")
        root_part = parts[1]
        # Grow only the private decompressed copy. Reserve the final MiB for
        # partition-table metadata and keep the original start and identity.
        disk_bytes = max(raw.stat().st_size, 48 * 1024**3)
        with raw.open("r+b") as disk:
            disk.truncate(disk_bytes)
        new_size = disk_bytes // sector - root_part["start"] - 1024**2 // sector
        require(new_size >= root_part["size"], "invalid expanded partition size")
        subprocess.run(["sfdisk", "--no-reread", "--no-tell-kernel", "-N",
                        str(partition), str(raw)],
                       input=f"start={root_part['start']}, size={new_size}\n",
                       text=True, check=True, stdout=subprocess.DEVNULL)
        print(f"BOOT_STAGE=prepare_kernel root_partition={partition}", flush=True)
        kernel, initrd, modules = prepare_kit(job, partition, args.timeout, args.diagnose)
        console = job / "console.log"
        cmd = machine_args(4, 6144, console)
        cmd += ["-kernel", str(kernel), "-initrd", str(initrd),
                "-append", "console=ttyAMA0 panic=30 ds=nocloud systemd.mask=serial-getty@ttyAMA0.service",
                "-drive", f"if=none,id=os,format=raw,file={raw}",
                "-device", "virtio-blk-pci,drive=os",
                "-drive", f"if=none,id=modules,format=raw,readonly=on,file={modules}",
                "-device", "virtio-blk-pci,drive=modules",
                "-netdev", "user,id=net,restrict=on", "-device", "virtio-net-pci,netdev=net,romfile=",
                "-device", "qemu-xhci,id=xhci", "-device", "usb-kbd,bus=xhci.0",
                "-no-reboot"]
        print("BOOT_STAGE=guest", flush=True)
        with (job / "qemu.log").open("wb") as log:
            proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT)
            try:
                deadline = time.monotonic() + args.timeout + 180
                terminal_at = None
                offset = 0
                console_lines = ConsoleLines()
                forced_stop = False
                while proc.poll() is None and time.monotonic() < guest_deadline(deadline, terminal_at):
                    if console.exists():
                        with console.open("rb") as stream:
                            stream.seek(offset)
                            chunk = stream.read()
                            offset = stream.tell()
                        for line in console_lines.feed(chunk):
                            if line.startswith(b"PIB_BOOT_PROGRESS="):
                                print(line.decode(errors="replace")[:200], flush=True)
                            if terminal_result(line):
                                terminal_at = terminal_at or time.monotonic()
                    if terminal_at is not None and time.monotonic() - terminal_at >= GUEST_SHUTDOWN_SECONDS:
                        forced_stop = True
                        break
                    time.sleep(2)
            finally:
                if proc.poll() is None:
                    forced_stop = True
                    proc.terminate()
                    try:
                        proc.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
        # Parse the complete log once more to include output written during shutdown.
        results = ConsoleLines()
        if console.exists():
            results.feed(console.read_bytes(), final=True)
        if results.metrics:
            report = job / "firstboot-metrics.log"
            fd = os.open(report, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="ascii") as output_file:
                output_file.write("\n".join(results.metrics) + "\n")
            summary = {"image": args.image.name, "sha256": args.sha256,
                       "run_id": args.run_id, "variant": args.variant,
                       "diagnostic": args.diagnose, "expected_images": sorted(results.expected_images),
                       "attempts": summarize_metrics(results.metrics, results.expected_images)}
            summary_fd = os.open(job / "firstboot-metrics.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(summary_fd, "w", encoding="utf-8") as output_file:
                json.dump(summary, output_file, indent=2)
                output_file.write("\n")
            print(f"BOOT_METRICS=available report={report}", flush=True)
        else:
            print("BOOT_METRICS=unavailable", flush=True)
        markers = results.markers
        print("\n".join(markers), flush=True)
        if args.diagnose:
            for line in results.diagnostics:
                print(line, flush=True)
        check_guest_result(proc.returncode, forced_stop, markers, args.diagnose)
    finally:
        # Keep logs; never alter the source image.
        remove_work_files(job)


def interrupted(_signum, _frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupted)
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(f"PIB_BOOT_TEST=FAIL {error}", file=sys.stderr)
        sys.exit(1)

#!/usr/bin/env python3
"""Boot a disposable copy-on-write PIB image on ARM64 KVM using a Debian virt kernel."""
import argparse
import gzip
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
OBSERVER = r"""#!/bin/bash
set -u
export SYSTEMD_PAGER=cat PAGER=cat
echo PIB_BOOT_TEST=OBSERVER_STARTED
for ((i=0; i<@SECONDS@; i+=5)); do
  state="$(systemctl show pib-first-boot.service -p ActiveState --value)"
  if [[ "$state" == active ]]; then
    [[ -d /dev/bus/usb ]] || { echo PIB_BOOT_TEST=USB_MISSING; systemctl poweroff --no-block; exit 1; }
    echo PIB_BOOT_USB=AVAILABLE
    for path in /usr/local/sbin/pib-first-boot /etc/NetworkManager/dispatcher.d/99-pib-update-ip; do
      [[ -x "$path" ]] || { echo PIB_BOOT_TEST=RENAMED_PATH_MISSING; systemctl poweroff --no-block; exit 1; }
    done
    [[ -d /opt/pib-image && -d /usr/local/lib/pib-image ]] || {
      echo PIB_BOOT_TEST=RENAMED_PATH_MISSING; systemctl poweroff --no-block; exit 1;
    }
    [[ "$(systemctl show pib-first-boot.service -p FragmentPath --value)" == /etc/systemd/system/pib-first-boot.service ]] || {
      echo PIB_BOOT_TEST=RENAMED_UNIT_MISSING; systemctl poweroff --no-block; exit 1;
    }
    [[ "$(systemctl show pib-first-boot.service -p ExecStart --value)" == *"/usr/local/sbin/pib-first-boot"* ]] || {
      echo PIB_BOOT_TEST=RENAMED_UNIT_MISSING; systemctl poweroff --no-block; exit 1;
    }
    for old in /opt/pib-e2 /usr/local/lib/pib-e2 /usr/local/sbin/pib-e2-first-boot /etc/systemd/system/pib-e2-first-boot.service; do
      [[ ! -e "$old" ]] || { echo PIB_BOOT_TEST=OLD_PATH_PRESENT; systemctl poweroff --no-block; exit 1; }
    done
    echo PIB_BOOT_TEST=RENAMED_PATHS_OK
    echo PIB_BOOT_TEST=PASS
    systemctl poweroff --no-block
    exit 0
  fi
  if (( i >= 300 )); then
    echo PIB_BOOT_TEST=FIRSTBOOT_NOT_STARTED
    systemctl show pib-first-boot.service -p LoadState -p ActiveState -p SubState -p UnitFileState -p ExecMainStatus
    systemctl poweroff --no-block
    exit 1
  fi
  sleep 5
done
echo PIB_BOOT_TEST=TIMEOUT
systemctl poweroff --no-block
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
  if [[ -s /var/lib/pib-image/firstboot-complete ]] || (( stage_seen >= 180 )); then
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
      grep -E '^(result|exit_code|time)=' /var/lib/pib-image/firstboot-failed || true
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
    deps = output("apt-cache", "depends", "linux-image-cloud-arm64")
    match = re.search(r"^\s*Depends:\s*(linux-image-[a-zA-Z0-9.+~-]+-cloud-arm64)\s*$", deps, re.M)
    require(match, "cannot resolve Debian ARM64 cloud kernel package")
    run("apt-get", "download", match.group(1), "busybox-static", cwd=packages)
    root = kit / "root"
    root.mkdir()
    for package in packages.glob("*.deb"):
        run("dpkg-deb", "-x", package, root)
    kernels = list((root / "boot").glob("vmlinuz-*"))
    require(len(kernels) == 1, "expected one Debian cloud kernel")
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
                          ("observer", (DIAGNOSTIC if diagnose else OBSERVER).replace("@SECONDS@", str(seconds))),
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--job", type=Path, required=True, help="new private directory")
    parser.add_argument("--timeout", type=int, default=2400)
    parser.add_argument("--diagnose", action="store_true", help="capture container startup state")
    args = parser.parse_args()
    require(os.uname().machine == "aarch64" and os.access("/dev/kvm", os.R_OK | os.W_OK),
            "ARM64 KVM access required")
    require(args.timeout >= 60 and args.image.is_file(), "invalid image or timeout")
    require("," not in str(args.job.resolve()), "QEMU path cannot contain commas")
    args.job.mkdir(mode=0o700, parents=False, exist_ok=False)
    job = args.job.resolve()
    require(shutil.disk_usage(job).free >= 55 * 1024**3, "at least 55 GiB free space required")
    try:
        raw = job / "base.raw"
        print("BOOT_STAGE=decompress", flush=True)
        with subprocess.Popen(["zstd", "-dc", "--", str(args.image.resolve())], stdout=subprocess.PIPE) as z:
            copy = subprocess.run(["dd", f"of={raw}", "bs=4M", "conv=sparse", "status=none"], stdin=z.stdout)
            z.stdout.close()
            require(copy.returncode == 0 and z.wait() == 0, "image decompression failed")
        table = json.loads(output("sfdisk", "--json", raw))["partitiontable"]
        sector = table.get("sectorsize", 512)
        candidates = []
        for number, part in enumerate(table["partitions"], 1):
            probe = subprocess.run(["blkid", "-p", "-O", str(part["start"] * sector), "-s", "TYPE",
                                    "-o", "value", str(raw)], capture_output=True, text=True)
            if probe.stdout.strip() == "ext4":
                candidates.append((part["size"], number))
        require(candidates, "no ext4 root partition")
        partition = max(candidates)[1]
        parts = table["partitions"]
        root_part = parts[partition - 1]
        require(all(p["start"] <= root_part["start"] for p in parts),
                "root partition must be last to expand")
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
        overlay = job / "guest.qcow2"
        run("qemu-img", "create", "-q", "-f", "qcow2", "-F", "raw", "-b", raw, overlay)
        console = job / "console.log"
        cmd = machine_args(4, 6144, console)
        cmd += ["-kernel", str(kernel), "-initrd", str(initrd),
                "-append", "console=ttyAMA0 panic=30 ds=nocloud systemd.mask=serial-getty@ttyAMA0.service",
                "-drive", f"if=none,id=os,format=qcow2,file={overlay}",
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
                while proc.poll() is None and time.monotonic() < deadline:
                    if console.exists():
                        with console.open("rb") as stream:
                            stream.seek(max(0, console.stat().st_size - 32768))
                            recent = stream.read()
                        if any(marker in recent for marker in (
                                b"PIB_BOOT_TEST=PASS", b"PIB_BOOT_TEST=UI_UNAVAILABLE",
                                b"PIB_BOOT_TEST=FIRSTBOOT_NOT_STARTED", b"PIB_BOOT_TEST=TIMEOUT",
                                b"PIB_BOOT_TEST=RENAMED_PATH_MISSING", b"PIB_BOOT_TEST=RENAMED_UNIT_MISSING",
                                b"PIB_BOOT_TEST=OLD_PATH_PRESENT", b"PIB_BOOT_TEST=USB_MISSING", b"PIB_BOOT_TEST=DIAGNOSTIC_CAPTURED",
                                b"PIB_BOOT_TEST=DIAGNOSTIC_TIMEOUT")):
                            terminal_at = terminal_at or time.monotonic()
                            if time.monotonic() - terminal_at > 20:
                                break
                    time.sleep(2)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
        text = console.read_text(errors="replace") if console.exists() else ""
        markers = [line.strip() for line in text.splitlines()
                   if line.startswith(("PIB_BOOT_TEST=", "PIB_BOOT_PROGRESS="))]
        print("\n".join(markers), flush=True)
        if args.diagnose:
            for line in text.splitlines():
                if line.startswith(("CONTAINER ", "STATE ", "DOCKER_PROCESS ",
                                    "ActiveState=", "SubState=", "ExecMainStatus=", "PIB_BOOT_ERROR=", "PIB_BOOT_USB=")):
                    print(line[:300], flush=True)
        expected = "PIB_BOOT_TEST=DIAGNOSTIC_CAPTURED" if args.diagnose else "PIB_BOOT_TEST=PASS"
        require(expected in markers,
                "guest did not pass; inspect private console.log and qemu.log")
    finally:
        # Keep only diagnostic logs; never alter the source image.
        for name in ("guest.qcow2", "base.raw", "kit"):
            path = job / name
            if path.is_dir():
                shutil.rmtree(path)
            elif path.exists():
                path.unlink()


def interrupted(_signum, _frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupted)
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(f"PIB_BOOT_TEST=FAIL {error}", file=sys.stderr)
        sys.exit(1)

#!/usr/bin/env python3
"""Check prerequisites for disposable PIB image boot tests."""
import argparse
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys

TOOLS = ("qemu-system-aarch64", "qemu-img", "zstd", "sfdisk", "blkid", "dd",
         "apt-cache", "apt-get", "dpkg-deb", "depmod", "modprobe", "find",
         "cpio", "du", "mkfs.ext4")

def command_ok(args, **kwargs):
    try:
        return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=15, **kwargs)
    except (OSError, subprocess.TimeoutExpired):
        return None

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job-parent", type=Path, required=True)
    args = parser.parse_args()
    parent = args.job_parent
    checks = {
        "python": sys.version_info >= (3, 9),
        "arm64": platform.machine() == "aarch64",
        "kvm": os.access("/dev/kvm", os.R_OK | os.W_OK),
    }
    try:
        info = parent.lstat()
        checks["private_job_parent"] = (
            stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
            and not info.st_mode & 0o077 and os.access(parent, os.W_OK | os.X_OK)
            and "," not in str(parent.resolve()))
    except OSError:
        checks["private_job_parent"] = False
    checks.update({tool: shutil.which(tool) is not None for tool in TOOLS})
    try:
        memory = Path("/proc/meminfo").read_text()
        available = re.search(r"^MemAvailable:\s+(\d+)\s+kB", memory, re.M)
        checks["memory_6144_mib"] = bool(available and int(available.group(1)) >= 6144 * 1024)
    except OSError:
        checks["memory_6144_mib"] = False
    if checks["private_job_parent"]:
        checks["space_55_gib"] = shutil.disk_usage(parent).free >= 55 * 1024**3
    if checks["arm64"] and checks["kvm"] and checks["qemu-system-aarch64"]:
        result = command_ok(["qemu-system-aarch64", "-machine", "virt,accel=kvm",
                             "-cpu", "host", "-display", "none", "-nodefaults",
                             "-S", "-monitor", "stdio"], input=b"quit\n")
        checks["kvm_acceleration"] = result is not None and result.returncode == 0
    else:
        checks["kvm_acceleration"] = False
    result = command_ok(["apt-cache", "depends", "linux-image-arm64"])
    match = re.search(rb"^\s*Depends:\s*(linux-image-[a-zA-Z0-9.+~-]+-arm64)\s*$",
                      result.stdout, re.M) if result and result.returncode == 0 else None
    checks["kernel_metadata"] = bool(match)
    for package in ([match.group(1).decode()] if match else []) + ["busybox-static"]:
        result = command_ok(["apt-cache", "show", package])
        checks["package_" + package] = bool(result and result.returncode == 0 and result.stdout)
    for name, ok in checks.items():
        print(f"BOOT_HOST_CHECK {name}={'PASS' if ok else 'FAIL'}")
    ok = all(checks.values())
    print(f"BOOT_HOST={'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Check prerequisites for disposable PIB image boot tests on an ARM64 host."""
import argparse
import os
from pathlib import Path
import platform
import shutil
import sys

TOOLS = ("qemu-system-aarch64", "qemu-img", "zstd", "sfdisk", "blkid", "dd",
         "apt-cache", "apt-get", "dpkg-deb", "depmod", "modprobe", "find",
         "cpio", "du", "mkfs.ext4")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job-parent", type=Path, required=True)
    args = parser.parse_args()
    checks = {
        "arm64": platform.machine() == "aarch64",
        "kvm": os.access("/dev/kvm", os.R_OK | os.W_OK),
        "job_parent": args.job_parent.is_dir() and os.access(args.job_parent, os.W_OK | os.X_OK),
    }
    checks.update({tool: shutil.which(tool) is not None for tool in TOOLS})
    if checks["job_parent"]:
        checks["space_55_gib"] = shutil.disk_usage(args.job_parent).free >= 55 * 1024**3
    for name, ok in checks.items():
        print(f"BOOT_HOST_CHECK {name}={'PASS' if ok else 'FAIL'}")
    ok = all(checks.values())
    print(f"BOOT_HOST={'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main())

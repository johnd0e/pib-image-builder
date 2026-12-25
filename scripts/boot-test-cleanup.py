#!/usr/bin/env python3
"""Remove work files from a stopped boot-test job, preserving its logs."""
import argparse
import os
from pathlib import Path
import re
import stat

from boot_test_common import job_lock, remove_work_files

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job_id", help="workflow run ID and attempt")
    parser.add_argument("--job-parent", type=Path, default=Path.home() / "pib-image-boot-tests")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9]+-[0-9]+", args.job_id):
        parser.error("Expected workflow run ID and attempt")
    base = args.job_parent
    job = base / args.job_id
    try:
        for path in (base, job):
            info = path.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise ValueError("Unsafe boot-test directory")
        job = job.resolve(strict=True)
        with job_lock(job):
            # Also refuse orphaned tools and older runners that do not hold the lock.
            for proc in Path("/proc").iterdir():
                if not proc.name.isdigit() or int(proc.name) == os.getpid():
                    continue
                try:
                    if proc.stat().st_uid != os.getuid():
                        continue
                    command = (proc / "cmdline").read_bytes()
                    # Match the complete directory boundary, not a sibling job ID.
                    if re.search(re.escape(os.fsencode(job)) + rb"(?=/|,|\x00|$)", command):
                        raise ValueError("Boot-test process still uses the job")
                    cwd = (proc / "cwd").resolve(strict=True)
                    if cwd == job or job in cwd.parents:
                        raise ValueError("Boot-test process still uses the job")
                except (FileNotFoundError, PermissionError, ProcessLookupError):
                    continue
            remove_work_files(job)
    except (OSError, ValueError) as error:
        parser.exit(1, f"BOOT_CLEANUP=FAIL {error}\n")
    print(f"BOOT_CLEANUP=PASS job={args.job_id}")

if __name__ == "__main__":
    main()

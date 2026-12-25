#!/usr/bin/env python3
"""Remove only large temporary files from a stopped, cancelled boot test."""
import os
from pathlib import Path
import re
import shutil
import sys

job_id = sys.argv[1] if len(sys.argv) == 2 else ""
if not re.fullmatch(r"[0-9]+-[0-9]+", job_id):
    raise SystemExit("Expected workflow run ID and attempt")
base = Path.home() / "pib-image-boot-tests"
job = base / job_id
if base.is_symlink() or job.is_symlink() or not job.is_dir() or job.stat().st_uid != os.getuid():
    raise SystemExit("Unsafe or missing job directory")
for proc in Path("/proc").iterdir():
    if not proc.name.isdigit() or int(proc.name) == os.getpid():
        continue
    try:
        if proc.stat().st_uid != os.getuid():
            continue
        command = (proc / "cmdline").read_bytes()
    except (FileNotFoundError, PermissionError, ProcessLookupError):
        continue
    if str(job).encode() in command and (b"qemu-system-aarch64" in command or b"boot-test-run.py" in command):
        raise SystemExit("Boot test still running; refusing cleanup")
for name in ("guest.qcow2", "base.raw", "kit"):
    path = job / name
    if path.is_symlink():
        raise SystemExit("Unexpected symlink in job")
    if path.is_dir():
        shutil.rmtree(path)
    elif path.exists():
        path.unlink()
print(f"BOOT_CLEANUP=PASS job={job_id}")

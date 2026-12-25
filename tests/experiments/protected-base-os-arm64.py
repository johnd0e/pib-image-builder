#!/usr/bin/env python3
"""Private ARM64 probe of fs-verity protected Base OS hardlinks."""
import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import resource
import shutil
import signal
import struct
import subprocess
import tempfile
import time

CHUNK = 1024 * 1024
ENABLE = 0x40806685
MEASURE = 0xC0046686
EXPECTED = "fd98e948713b5484e6a2d42bdffd994af2ddffabff0c0af6178d0792328f9278"
SIZE = 5821693952
SOURCE = Path("/home/pib/e2-stage/runs/20261224T194821Z-v0.7.24-412643")


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


def sync(path):
    with path.open("rb") as stream:
        os.fsync(stream.fileno())


def enable(path):
    # Linux UAPI fsverity_enable_arg, version 1, SHA-256, 4096-byte blocks.
    arg = struct.pack("=IIIIQIIQ", 1, 1, 4096, 0, 0, 0, 0, 0) + bytes(88)
    assert len(arg) == 128
    with path.open("rb") as stream:
        fcntl.ioctl(stream.fileno(), ENABLE, arg)
        result = bytearray(struct.pack("=HH", 0, 64) + bytes(64))
        fcntl.ioctl(stream.fileno(), MEASURE, result, True)
    alg, size = struct.unpack_from("=HH", result)
    assert alg == 1 and size == 32
    return bytes(result[4:4+size]).hex()


def check_alias(source, alias):
    os.link(source, alias)
    assert source.stat().st_ino == alias.stat().st_ino
    try:
        fd = os.open(alias, os.O_WRONLY)
    except OSError as error:
        assert error.errno in (errno.EPERM, errno.EACCES), error
    else:
        os.close(fd)
        raise AssertionError("verity alias unexpectedly writable")


def counters():
    io = {k: int(v) for line in Path("/proc/self/io").read_text().splitlines()
          for k, v in [line.split(":")]}
    a, b = resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)
    return time.monotonic(), a.ru_utime+a.ru_stime+b.ru_utime+b.ru_stime, io


def measure(label, function):
    t, cpu, io = counters()
    function()
    t2, cpu2, io2 = counters()
    print("TRIAL", json.dumps(dict(lane=label, seconds=round(t2-t, 3),
          cpu_seconds=round(cpu2-cpu, 3), read_bytes=io2["read_bytes"]-io["read_bytes"],
          write_bytes=io2["write_bytes"]-io["write_bytes"])), flush=True)


def stop(signum, frame):
    raise TimeoutError("interrupted")


signal.signal(signal.SIGTERM, stop)
assert platform.machine() == "aarch64"
root = subprocess.check_output(["findmnt", "-nro", "SOURCE", "/"], text=True).strip()
assert root == "/dev/nvme0n1p2"
assert subprocess.check_output(["lsblk", "-nro", "PARTUUID", root], text=True).strip() == "33b0dc54-02"
assert subprocess.check_output(["findmnt", "-nro", "SOURCE", "--target", "/var/tmp"], text=True).strip() == root
assert shutil.disk_usage("/var/tmp").free >= 128 * 1024**3
with open("/run/lock/pib-image-build.lock", "rb") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    with tempfile.TemporaryDirectory(prefix="pib-verity-test-", dir="/var/tmp") as tmp:
        work = Path(tmp)
        probe, link = work/"probe", work/"probe-link"
        probe.write_bytes(b"private fs-verity probe\n" * 65536)
        sync(probe)
        try:
            verity = enable(probe)
        except OSError as error:
            if error.errno not in (errno.EOPNOTSUPP, errno.ENOTTY, errno.ENOSYS):
                raise
            print("FSVERITY_UNAVAILABLE", error.errno, str(error), flush=True)
        else:
            check_alias(probe, link)
            assert digest(probe) == digest(link)
            probe.unlink()
            assert link.exists()
            link.unlink()
            print("FSVERITY_PROBE=PASS", verity, flush=True)
            meta = json.loads((SOURCE/"base-os.json").read_text())
            assert meta["image_sha256_verified"] == EXPECTED and meta["image_size_bytes"] == SIZE
            archive = work/"base.xz"
            shutil.copyfile(SOURCE/"inputs/base-os.img.xz", archive)
            sync(archive)
            assert digest(archive) == meta["download_sha256_verified"]
            raw, candidate = work/"protected.img", work/"run.img"

            def decode(destination):
                with destination.open("xb") as output:
                    subprocess.run(["xz", "-T0", "-dc", "--", str(archive)], stdout=output, check=True)
                    output.flush()
                    os.fsync(output.fileno())

            def verify(path):
                assert path.stat().st_size == SIZE and digest(path) == EXPECTED

            def fill():
                decode(raw)
                enable(raw)
                verify(raw)

            measure("protected_fill", fill)

            def baseline():
                try:
                    decode(candidate)
                    verify(candidate)
                    verify(candidate)
                finally:
                    candidate.unlink(missing_ok=True)

            def hardlink():
                try:
                    check_alias(raw, candidate)
                    verify(candidate)
                    verify(candidate)
                finally:
                    candidate.unlink(missing_ok=True)

            for lane in (baseline, hardlink, hardlink, baseline, baseline, hardlink):
                assert shutil.disk_usage(work).free >= 110 * 1024**3
                measure(lane.__name__, lane)
            verify(raw)
            print("PROTECTED_HARDLINK_TEST=PASS", flush=True)
print("PRIVATE_WORK_CLEANED", not work.exists(), flush=True)

#!/usr/bin/env python3
"""Private ARM64 comparison. Never open production objects for writing."""
import fcntl
import hashlib
import json
import os
import platform
import resource
import shutil
import signal
import stat
import subprocess
import time
from pathlib import Path

stage = Path(os.environ["PIB_TEST_STAGE"]).resolve()
assert stage.parent == Path("/var/tmp") and stage.name.startswith("pib-decoded-test-")
source = Path("/home/pib/e2-stage/runs/20261224T194821Z-v0.7.24-412643")
archive = source / "inputs/base-os.img.xz"
meta = json.loads((source / "base-os.json").read_text())
raw_sha = meta["image_sha256_verified"]
size = meta["image_size_bytes"]
archive_sha = meta["download_sha256_verified"]
assert raw_sha == "fd98e948713b5484e6a2d42bdffd994af2ddffabff0c0af6178d0792328f9278" and size == 5821693952
work = stage / "work"
chunk = 1024 * 1024

def io():
    return {k: int(v) for line in Path("/proc/self/io").read_text().splitlines()
            for k, v in [line.split(":")]}

def cpu():
    a, b = resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)
    return a.ru_utime + a.ru_stime + b.ru_utime + b.ru_stime

def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(chunk), b""):
            h.update(block)
    return h.hexdigest()

def validate(path):
    before, c, t = io(), cpu(), time.monotonic()
    assert path.stat().st_size == size and digest(path) == raw_sha
    after = io()
    return dict(validation_seconds=round(time.monotonic()-t, 3),
                validation_cpu_seconds=round(cpu()-c, 3),
                validation_read_bytes=after["read_bytes"]-before["read_bytes"])

def advise(path):
    with path.open("rb") as f:
        os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)

def allocated(path):
    return path.stat().st_blocks * 512 if path.exists() else 0

def decode(arc, out):
    with out.open("xb") as f:
        subprocess.run(["xz", "-T0", "-dc", "--", str(arc)], stdout=f, check=True)
        f.flush()
        os.fsync(f.fileno())

def copy_raw(src, out):
    with src.open("rb") as a, out.open("xb") as b:
        shutil.copyfileobj(a, b, chunk)
        b.flush()
        os.fsync(b.fileno())

def fill_decoded(arc, out):
    h, count = hashlib.sha256(), 0
    with out.open("xb") as f:
        proc = subprocess.Popen(["xz", "-T0", "-dc", "--", str(arc)], stdout=subprocess.PIPE)
        try:
            for block in iter(lambda: proc.stdout.read(chunk), b""):
                count += len(block)
                if count > size:
                    raise ValueError("decoded size exceeded")
                h.update(block)
                f.write(block)
            if proc.wait() != 0:
                raise ValueError("XZ failed")
            assert count == size and h.hexdigest() == raw_sha
            f.flush()
            os.fsync(f.fileno())
        finally:
            proc.stdout.close()
            if proc.poll() is None:
                proc.kill()
                proc.wait()

def copy_verified(src, out):
    h, count = hashlib.sha256(), 0
    with src.open("rb") as a, out.open("xb") as b:
        for block in iter(lambda: a.read(chunk), b""):
            count += len(block)
            if count > size:
                raise ValueError("source size exceeded")
            h.update(block)
            b.write(block)
        assert count == size and h.hexdigest() == raw_sha
        b.flush()
        os.fsync(b.fileno())

def stop(signum, frame):
    raise TimeoutError("test interrupted")

signal.signal(signal.SIGTERM, stop)
assert platform.machine() == "aarch64"
root = subprocess.check_output(["findmnt", "-nro", "SOURCE", "/"], text=True).strip()
assert root == "/dev/nvme0n1p2"
assert subprocess.check_output(["findmnt", "-nro", "SOURCE", "--target", str(stage)], text=True).strip() == root
assert shutil.disk_usage(stage).free >= 128 * 1024**3
lockpath = Path("/run/lock/pib-image-build.lock")
if not lockpath.exists():
    lockpath = Path("/run/lock/pib-build-e2-image.lock")
results = []

def measure(kind, action, paths=()):
    print("PHASE_START", kind, flush=True)
    for p in paths:
        advise(p)
    before, c, t = io(), cpu(), time.monotonic()
    detail = action() or {}
    elapsed, cp, after = time.monotonic() - t, cpu() - c, io()
    record = dict(kind=kind, seconds=round(elapsed, 3), cpu_seconds=round(cp, 3),
                  read_bytes=after["read_bytes"] - before["read_bytes"],
                  write_bytes=after["write_bytes"] - before["write_bytes"],
                  output_allocated=allocated(output) if output.exists() and not os.path.samefile(output, raw) else 0,
                  source_allocated=allocated(raw), archive_allocated=allocated(local), **detail)
    results.append(record)
    print("TRIAL", json.dumps(record, sort_keys=True), flush=True)

lockfd = os.open(lockpath, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
with os.fdopen(lockfd, "rb") as lock:
    assert stat.S_ISREG(os.fstat(lock.fileno()).st_mode)
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    work.mkdir(mode=0o700)
    local, raw, output = work / "source.xz", work / "decoded.img", work / "run.img"
    try:
        # Prove hardlink aliasing and unlink lifetime only on an owned tiny fixture.
        a, b = work / "alias-a", work / "alias-b"
        a.write_bytes(b"before")
        os.link(a, b)
        b.write_bytes(b"after")
        assert a.read_bytes() == b"after" and os.path.samefile(a, b)
        a.unlink()
        assert b.read_bytes() == b"after"
        b.unlink()
        print("PRIVATE_ALIAS_FIXTURE_PASS", flush=True)
        def acquire():
            copy_raw(archive, local)
            assert digest(local) == archive_sha
        measure("archive_acquisition_and_hash", acquire)
        print("TEST_READY", json.dumps(dict(arch=platform.machine(), host=platform.node(), runner=os.environ.get("RUNNER_NAME"), root=root, lock=str(lockpath), filesystem=subprocess.check_output(["findmnt", "-nro", "FSTYPE", "--target", str(stage)], text=True).strip(),
              raw_bytes=size, archive_bytes=local.stat().st_size,
              free=shutil.disk_usage(stage).free)), flush=True)
        def fill():
            fill_decoded(local, raw)
            detail = validate(raw)
            raw.chmod(stat.S_IRUSR)
            return detail
        measure("decoded_fill_and_validation", fill, (local,))
        for kind in ("xz", "copy", "readonly", "hardlink",
                     "hardlink", "readonly", "copy", "xz",
                     "copy", "xz", "hardlink", "readonly"):
            assert not output.exists()
            assert shutil.disk_usage(stage).free >= 110 * 1024**3
            def trial():
                if kind == "xz":
                    decode(local, output)
                    initial = validate(output)
                    target = output
                elif kind == "copy":
                    copy_verified(raw, output)
                    initial = {}
                    target = output
                elif kind == "readonly":
                    initial = validate(raw)
                    target = raw
                else:
                    os.link(raw, output)
                    assert os.path.samefile(raw, output)
                    initial = validate(output)
                    target = output
                # Every lane receives the same additional downstream validation.
                downstream = validate(target)
                return dict(downstream_validation=downstream, acquisition_validation=initial)
            measure(kind, trial, (local if kind == "xz" else raw,))
            output.unlink(missing_ok=True)
        validate(raw)
        print("DECODED_TEST_PASS", flush=True)
    finally:
        (stage / "results.json").write_text(json.dumps(results, indent=2) + "\n")
        shutil.rmtree(work)
        print("PRIVATE_WORK_CLEANED", not work.exists(), flush=True)

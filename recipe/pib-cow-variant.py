#!/usr/bin/env python3
"""Guarded device-mapper variant worker. Run only inside a private mount namespace."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import uuid

PREFIX = "pib-image-cow-"
UUID_PREFIX = "PIB-IMAGE-COW-"
VARIANTS = {"pib4advanced", "pib4edu", "pib5advanced", "pib5edu", "pib5museum"}
STORE_BYTES = 1024 ** 3
WORK_ROOT = Path("/var/lib/pib-image-build/data/work")
BUILD_LOCK = Path("/run/lock/pib-image-build.lock")


def run(*args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, text=True).stdout.strip()


def require_namespace():
    if os.geteuid() != 0 or os.stat("/proc/self/ns/mnt").st_ino == os.stat("/proc/1/ns/mnt").st_ino:
        raise RuntimeError("root in a private mount namespace is required")


def map_uuid(token, suffix=""):
    return UUID_PREFIX + token + suffix


def healthy(token, size):
    name = PREFIX + token
    status = run("dmsetup", "status", name)
    if any(word in status.lower() for word in ("invalid", "overflow", "error")):
        raise RuntimeError("invalid COW snapshot: " + status)
    fields = status.split()
    if len(fields) < 4 or fields[2] != "snapshot" or "/" not in fields[3]:
        raise RuntimeError("unexpected snapshot status: " + status)
    used, total = map(int, fields[3].split("/"))
    if used >= total or int(run("blockdev", "--getsize64", "/dev/mapper/" + name)) != size:
        raise RuntimeError("snapshot capacity or geometry changed")


def verify(token, size):
    require_namespace()
    if not re.fullmatch(r"[0-9a-f]{32}", token):
        raise RuntimeError("invalid COW token")
    name = PREFIX + token
    for suffix in ("", "p1", "p2"):
        actual = run("dmsetup", "info", "-c", "--noheadings", "-o", "uuid", name + suffix)
        if actual.strip() != map_uuid(token, "-" + suffix if suffix else ""):
            raise RuntimeError("COW mapping identity mismatch")
    table = run("dmsetup", "table", name).split()
    if len(table) != 7 or table[0] != "0" or int(table[1]) * 512 != size or table[2] != "snapshot":
        raise RuntimeError("unexpected snapshot table")
    if table[5] != "P" or table[6] != "8":
        raise RuntimeError("unexpected snapshot mode")
    if not re.fullmatch(r"[0-9]+:[0-9]+", table[3]) or not re.fullmatch(r"[0-9]+:[0-9]+", table[4]):
        raise RuntimeError("unexpected snapshot devices")
    if run("blockdev", "--getro", "/dev/block/" + table[3]) != "1" or run(
            "blockdev", "--getro", "/dev/block/" + table[4]) != "0":
        raise RuntimeError("unexpected snapshot device modes")
    device_stat = os.stat("/dev/mapper/" + name)
    parent = f"{os.major(device_stat.st_rdev)}:{os.minor(device_stat.st_rdev)}"
    for suffix in ("p1", "p2"):
        child = run("dmsetup", "table", name + suffix).split()
        if len(child) != 5 or child[0] != "0" or child[2] != "linear" or child[3] != parent:
            raise RuntimeError("unexpected partition mapping")
    healthy(token, size)


class Snapshot:
    def __init__(self, seed, work_root):
        self.seed = seed.resolve(strict=True)
        self.token = uuid.uuid4().hex
        self.work = Path(tempfile.mkdtemp(prefix=".cow-" + self.token + "-", dir=work_root))
        self.store = self.work / "store"
        self.mount = self.work / "root"
        self.maps = []
        self.loops = []
        self.mounted = False
        self.size = self.seed.stat().st_size
        self.name = PREFIX + self.token

    def state(self):
        data = {"token": self.token, "seed": str(self.seed), "size": self.size,
                "maps": self.maps, "loops": self.loops, "mounted": self.mounted}
        tmp = self.work / "state.tmp"
        tmp.write_text(json.dumps(data, sort_keys=True) + "\n")
        tmp.replace(self.work / "state.json")

    def loop(self, path, readonly=False):
        args = ["losetup", "--find", "--show"]
        if readonly:
            args.append("--read-only")
        device = run(*args, str(path))
        if not re.fullmatch(r"/dev/loop[0-9]+", device):
            raise RuntimeError("unexpected loop device")
        self.loops.append([device, str(path), readonly])
        self.state()
        return device

    def mapping(self, suffix, table):
        name = self.name + suffix
        identity = map_uuid(self.token, "-" + suffix if suffix else "")
        run("dmsetup", "create", name, "--uuid", identity, "--table", table)
        self.maps.append([name, identity])
        self.state()
        run("dmsetup", "mknodes", name)
        return "/dev/mapper/" + name

    def setup(self):
        if not self.seed.is_file() or self.size <= 0 or self.size % 512:
            raise RuntimeError("invalid seed")
        if run("losetup", "-j", str(self.seed)):
            raise RuntimeError("seed already attached")
        table = json.loads(run("sfdisk", "--json", str(self.seed)))["partitiontable"]
        parts = table["partitions"]
        if table.get("sectorsize", 512) != 512 or len(parts) != 2:
            raise RuntimeError("unsupported seed partition geometry")
        for part in parts:
            if part["start"] <= 0 or part["size"] <= 0 or (part["start"] + part["size"]) * 512 > self.size:
                raise RuntimeError("partition exceeds seed")
        if shutil.disk_usage(self.work).free < STORE_BYTES + 1024 ** 3:
            raise RuntimeError("insufficient COW headroom")
        self.state()
        with self.store.open("xb") as stream:
            stream.truncate(STORE_BYTES)
        origin = self.loop(self.seed, True)
        store = self.loop(self.store)
        for device, backing in ((origin, self.seed), (store, self.store)):
            if Path(run("losetup", "-n", "-O", "BACK-FILE", device)).resolve() != backing.resolve():
                raise RuntimeError("loop backing identity changed")
        device = self.mapping("", f"0 {self.size // 512} snapshot {origin} {store} P 8")
        for n, part in enumerate(parts, 1):
            self.mapping("p" + str(n), f"0 {part['size']} linear {device} {part['start']}")
        verify(self.token, self.size)
        if run("blkid", "-s", "TYPE", "-o", "value", device + "p1") != "vfat":
            raise RuntimeError("boot partition is not vfat")
        if run("blkid", "-s", "TYPE", "-o", "value", device + "p2") != "ext4":
            raise RuntimeError("root partition is not ext4")
        return device

    def edit(self, device, variant):
        self.mount.mkdir()
        run("mount", device + "p2", str(self.mount))
        self.mounted = True
        self.state()
        try:
            lock = json.loads((self.mount / "opt/pib-image/build-lock.json").read_text())
            provenance_path = self.mount / "etc/pib_image_build.json"
            provenance = json.loads(provenance_path.read_text())
            if lock.get("state") != "prepared" or variant not in lock.get("variants", []):
                raise RuntimeError("variant is outside the prepared lock")
            if provenance.get("run_id") != lock.get("run_id"):
                raise RuntimeError("provenance belongs to another run")
            (self.mount / "etc/pib_hardware_variant").write_text(variant + "\n", encoding="ascii")
            provenance["hardware_variant"] = variant
            provenance_path.write_text(json.dumps(provenance, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            run("sync", "-f", str(self.mount))
        finally:
            run("umount", str(self.mount))
            self.mounted = False
            self.state()
        healthy(self.token, self.size)

    def cleanup(self):
        errors = []
        if self.mounted:
            try:
                run("umount", str(self.mount))
                self.mounted = False
            except (OSError, subprocess.SubprocessError) as error:
                errors.append(str(error))
        for name, identity in reversed(self.maps):
            try:
                actual = run("dmsetup", "info", "-c", "--noheadings", "-o", "uuid", name)
                if actual.strip() != identity:
                    raise RuntimeError("mapping identity changed: " + name)
                run("dmsetup", "remove", name)
            except (OSError, subprocess.SubprocessError, RuntimeError) as error:
                errors.append(str(error))
                break
        if not errors:
            for device, backing, readonly in reversed(self.loops):
                try:
                    actual = run("losetup", "-n", "-O", "BACK-FILE", device)
                    if Path(actual).resolve() != Path(backing).resolve():
                        raise RuntimeError("loop identity changed: " + device)
                    if run("blockdev", "--getro", device) != ("1" if readonly else "0"):
                        raise RuntimeError("loop mode changed: " + device)
                    run("losetup", "--detach", device)
                except (OSError, subprocess.SubprocessError, RuntimeError) as error:
                    errors.append(str(error))
                    break
        if errors:
            print("COW_CLEANUP_FAILED retained=" + str(self.work) + " errors=" + repr(errors), file=sys.stderr)
            raise RuntimeError("COW cleanup failed; preserve state for recovery")
        shutil.rmtree(self.work)


def recover(work):
    # The worker holds this same lock for its entire lifetime.
    import fcntl
    if os.geteuid() != 0:
        raise RuntimeError("root required")
    with BUILD_LOCK.open("r+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        work = work.absolute()
        if work.is_symlink() or work.resolve(strict=True) != work:
            raise RuntimeError("unsafe recovery path")
        if WORK_ROOT not in work.parents or work.parent.stat().st_uid != 0 or work.stat().st_uid != 0:
            raise RuntimeError("unexpected recovery directory")
        state_path = work / "state.json"
        if state_path.is_symlink() or state_path.stat().st_uid != 0:
            raise RuntimeError("unsafe recovery state")
        state = json.loads(state_path.read_text())
        token = state["token"]
        if not re.fullmatch(r"[0-9a-f]{32}", token) or not work.name.startswith(".cow-" + token + "-"):
            raise RuntimeError("invalid recovery identity")
        seed = Path(state["seed"])
        if seed.is_symlink() or seed.resolve(strict=True).parent != work.parent or seed.stat().st_uid != 0:
            raise RuntimeError("unexpected recovery seed")
        if os.path.ismount(work / "root"):
            raise RuntimeError("recovery mount still active")
        # A crash can occur between creation and recording. Names alone never
        # authorize removal: check the kernel UUID for each mapping.
        names = {PREFIX + token + suffix: map_uuid(token, "-" + suffix if suffix else "")
                 for suffix in ("", "p1", "p2")}
        listed = run("dmsetup", "info", "-c", "--noheadings", "-o", "name,uuid", "--separator", "|")
        existing = {}
        for line in listed.splitlines():
            if "|" in line:
                name, identity = (item.strip() for item in line.split("|", 1))
                existing[name] = identity
        for name, identity in names.items():
            if name in existing and existing[name] != identity:
                raise RuntimeError("mapping identity changed: " + name)
        recorded = {item[0]: item[1] for item in state["loops"]}
        for backing, readonly in ((work / "store", False), (seed, True)):
            if backing.is_symlink():
                raise RuntimeError("unsafe loop backing")
            attached = run("losetup", "-j", str(backing)) if backing.exists() else ""
            for line in attached.splitlines():
                device = line.split(":", 1)[0]
                if not re.fullmatch(r"/dev/loop[0-9]+", device) or recorded.get(device) != str(backing):
                    raise RuntimeError("unrecorded loop requires manual inspection: " + device)
                if run("blockdev", "--getro", device) != ("1" if readonly else "0"):
                    raise RuntimeError("loop mode changed: " + device)
        for suffix in ("p2", "p1", ""):
            name = PREFIX + token + suffix
            if name in existing:
                run("dmsetup", "remove", name)
        for device, backing, readonly in reversed(state["loops"]):
            if backing not in (str(work / "store"), str(seed)) or not re.fullmatch(r"/dev/loop[0-9]+", device):
                raise RuntimeError("invalid recorded loop")
            attached = run("losetup", "-j", backing)
            if any(line.startswith(device + ":") for line in attached.splitlines()):
                if run("blockdev", "--getro", device) != ("1" if readonly else "0"):
                    raise RuntimeError("loop mode changed")
                run("losetup", "--detach", device)
        shutil.rmtree(work)
        print("COW_RECOVERY_PASS " + str(work))


def interrupted(signum, _frame):
    raise RuntimeError("interrupted " + str(signum))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    check = sub.add_parser("verify")
    check.add_argument("token")
    check.add_argument("size", type=int)
    build = sub.add_parser("build")
    build.add_argument("seed", type=Path)
    build.add_argument("variant", choices=sorted(VARIANTS))
    build.add_argument("work_root", type=Path)
    build.add_argument("attempt", type=Path)
    build.add_argument("recipe", type=Path)
    build.add_argument("keys", type=Path)
    recovery = sub.add_parser("recover")
    recovery.add_argument("work", type=Path)
    args = parser.parse_args()
    if args.action == "recover":
        recover(args.work)
        return
    require_namespace()
    if args.action == "verify":
        verify(args.token, args.size)
        return
    work_root = args.work_root.resolve(strict=True)
    if WORK_ROOT not in work_root.parents or work_root.stat().st_uid != 0:
        raise RuntimeError("unexpected COW work root")
    seed = args.seed.resolve(strict=True)
    if (seed.parent != work_root or seed.stat().st_uid != 0 or not seed.is_file()
            or not args.attempt.is_dir() or args.attempt.stat().st_uid != 0):
        raise RuntimeError("unexpected seed or attempt")
    snapshot = Snapshot(seed, work_root)
    try:
        try:
            device = snapshot.setup()
        except (OSError, subprocess.SubprocessError, RuntimeError) as error:
            print("COW_SETUP_UNAVAILABLE " + str(error), file=sys.stderr)
            return 75
        snapshot.edit(device, args.variant)
        verify(snapshot.token, snapshot.size)
        subprocess.run(["bash", str(args.recipe / "pib-image-preflight"), "--cow",
                        snapshot.token, str(snapshot.size), args.variant, str(args.keys)], check=True)
        verify(snapshot.token, snapshot.size)
        subprocess.run(["bash", str(args.recipe / "pib-stream-zstd"), device,
                        str(snapshot.size), str(args.attempt)], check=True)
        verify(snapshot.token, snapshot.size)
        print("COW_FINAL_STATUS " + run("dmsetup", "status", snapshot.name), flush=True)
    finally:
        # A failed cleanup overrides the retryable setup result.
        snapshot.cleanup()
    return 0


if __name__ == "__main__":
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, interrupted)
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print("COW_BUILD_FAILED " + str(error), file=sys.stderr)
        sys.exit(1)

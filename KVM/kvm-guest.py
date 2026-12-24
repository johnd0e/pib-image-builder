#!/usr/bin/env python3
"""Guest-only E2 worker. Started by pib-kvm-build.service."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile
import traceback

STAGE = Path("/home/pib/e2-stage")
ROOT = Path("/var/lib/pib-image-build/e2")
PRIVATE = Path("/var/tmp/pib-kvm-build")
PORT = Path("/dev/virtio-ports/org.pib.output")
FW = Path("/sys/firmware/qemu_fw_cfg/by_name/opt/pib-build/guest/raw")
RUN = re.compile(r"[0-9]{8}T[0-9]{6}Z-v[0-9A-Za-z.-]+-[0-9]+")
VARIANTS = {"pib4advanced", "pib4edu", "pib5advanced", "pib5edu", "pib5museum"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def unpack(device, destination):
    destination.mkdir(mode=0o700)
    with device.open("rb") as source, tarfile.open(fileobj=source, mode="r|") as archive:
        for entry in archive:
            parts = PurePosixPath(entry.name).parts
            require(parts and not entry.name.startswith("/") and ".." not in parts
                    and parts[0] in {"run", "recipe", "download-cache", "password-hash", "authorized-keys", "request.json"},
                    "invalid input archive path")
            target = destination.joinpath(*parts)
            if entry.isdir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                require(entry.isfile(), "input archive contains a link or special file")
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(entry) as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
                target.chmod(entry.mode & 0o777)


def write_all(stream, data):
    view = memoryview(data)
    while view:
        count = stream.write(view)
        require(count and count > 0, "output port closed")
        view = view[count:]

def send(result, files):
    header = {"result": result, "files": [
        {"name": name, "size": path.stat().st_size, "sha256": digest(path)}
        for name, path in files.items()
    ]}
    with PORT.open("wb", buffering=0) as out:
        write_all(out, (json.dumps(header) + "\n").encode())
        for path in files.values():
            with path.open("rb") as src:
                for chunk in iter(lambda: src.read(1024 * 1024), b""):
                    write_all(out, chunk)


def run_logged(command, log_path, env=None):
    with log_path.open("wb") as log:
        proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
        for line in iter(proc.stdout.readline, b""):
            log.write(line)
            log.flush()
            sys.stdout.buffer.write(line)
            sys.stdout.buffer.flush()
        return proc.wait()


def adapt_worker(worker, root_device, partuuid):
    require(re.fullmatch(r"/dev/nvme[0-9]+n[0-9]+p[0-9]+", root_device), "invalid guest root device")
    require(re.fullmatch(r"[0-9a-fA-F]+(?:-[0-9a-fA-F]+)+", partuuid), "invalid guest PARTUUID")
    device = re.search(r"""findmnt -nro SOURCE /\)" == '(/dev/[A-Za-z0-9_./-]+)'""", worker)
    uuid = re.search(r"^expected_root_partuuid='([0-9a-fA-F-]+)'$", worker, re.M)
    shrink = re.search(r"^pishrink='([^']+)'$", worker, re.M)
    require(device and uuid and shrink and f"lsblk -nro PARTUUID {device[1]}" in worker,
            "unsupported frozen worker identity checks")
    require("root='/var/lib/pib-image-build/e2'" in worker and "stage='/home/pib/e2-stage'" in worker,
            "frozen worker requires canonical stage and data paths")
    require(Path(shrink[1]).name == "pishrink-v26.03.16.sh", "unsupported PiShrink version")
    return (worker.replace(device[1], root_device).replace(uuid[1], partuuid)
            .replace(shrink[1], "/home/pib/e2-stage/tools/pishrink-v26.03.16.sh"))


def run():
    require(os.geteuid() == 0 and FW.is_file() and FW.read_bytes().rstrip(b"\x00\n") == b"1",
            "guest authorization marker missing")
    virt = subprocess.check_output(["systemd-detect-virt", "--vm"], text=True).strip()
    require(virt in {"kvm", "qemu"}, "worker must run inside a QEMU/KVM guest")
    require(not PRIVATE.exists() and not STAGE.exists() and not ROOT.exists(),
            "guest must be a clean disposable overlay")
    root_source = subprocess.check_output(["findmnt", "-nro", "SOURCE", "/"], text=True).strip()
    require(re.fullmatch(r"/dev/nvme[0-9]+n[0-9]+p[0-9]+", root_source), "unsupported guest root device")
    partuuid = subprocess.check_output(["lsblk", "-nro", "PARTUUID", root_source], text=True).strip()
    require(re.fullmatch(r"[0-9a-fA-F]+(?:-[0-9a-fA-F]+)+", partuuid), "guest root needs a PARTUUID")
    profile = json.loads(Path("/usr/local/lib/pib-kvm-guest/host-profile.json").read_text())
    require(profile == {"root_device": root_source, "root_partuuid": partuuid},
            "guest root identity changed since provisioning; provision a new base")
    PRIVATE.mkdir(mode=0o700)
    unpack(Path("/dev/disk/by-id/virtio-PIBINPUT"), PRIVATE / "input")
    bundle = PRIVATE / "input"
    request = json.loads((bundle / "request.json").read_text())
    imported_aliases = set()
    alias_dir = bundle / "download-cache" / "aliases"
    if alias_dir.is_dir():
        imported_aliases = {p.stem for p in alias_dir.iterdir()}
    imported = set()
    imported_dir = bundle / "download-cache" / "objects" / "sha256"
    if imported_dir.is_dir():
        imported = {p.name for p in imported_dir.iterdir()}
    variant = request["variant"]
    require(variant in VARIANTS, "invalid build variant")
    if "version" in request:
        version = request["version"]
        require(re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", version), "invalid version")
        require(re.fullmatch(r"/dev/nvme[0-9]+n[0-9]+p[0-9]+",
                subprocess.check_output(["findmnt", "-nro", "SOURCE", "/"], text=True).strip()),
                "version preparation requires a guest NVMe root partition")
        STAGE.mkdir(parents=True)
        shutil.move(str(bundle / "recipe"), STAGE / "recipe")
        (STAGE / "runs").mkdir()
        (STAGE / ".recipe-stage.lock").touch()
        if (bundle / "download-cache").is_dir():
            (STAGE / "cache").mkdir()
            shutil.move(str(bundle / "download-cache"), STAGE / "cache/downloads")
        subprocess.run(["chown", "-R", "pib:pib", "/home/pib/e2-stage"], check=True)
        subprocess.run(["install", "-o", "root", "-g", "pib", "-m", "0660", "/dev/null",
                        "/run/lock/pib-build-e2-image.lock"], check=True)
        subprocess.run(["systemctl", "start", "docker"], check=True)
        command = ["runuser", "-u", "pib", "--", "/bin/bash", str(STAGE / "recipe/pib-prepare-inputs"),
                   "--worker", "--version", version, "--variant", variant]
        if request.get("direct"):
            command.append("--direct-llm")
        print(f"PIB_KVM_PREPARE_START version={version}", flush=True)
        rc = run_logged(command, PRIVATE / "prepare.log")
        if rc:
            send("FAIL", {"matrix.log": PRIVATE / "prepare.log"})
            return
        runs = [p for p in (STAGE / "runs").iterdir()
                if p.is_dir() and RUN.fullmatch(p.name) and (p / "build-lock.json").is_file()]
        require(len(runs) == 1, "expected exactly one prepared run")
        run_id = runs[0].name
    else:
        run_id = request["run_id"]
        require(RUN.fullmatch(run_id), "invalid build run")
        STAGE.mkdir(parents=True)
        (STAGE / "runs").mkdir()
        shutil.move(str(bundle / "run"), STAGE / "runs" / run_id)
        (STAGE / ".recipe-stage.lock").touch()
    tools = STAGE / "tools"
    tools.mkdir()
    shutil.copyfile("/usr/local/lib/pib-kvm-guest/pishrink-v26.03.16.sh", tools / "pishrink-v26.03.16.sh")
    (STAGE / "pib-password-hash").write_bytes((bundle / "password-hash").read_bytes())
    (STAGE / "pib-password-hash").chmod(0o600)
    key = Path("/home/pib/.ssh/authorized_keys")
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_bytes((bundle / "authorized-keys").read_bytes())
    key.chmod(0o600)
    Path("/run/lock/pib-build-e2-image.lock").touch()
    recipe = STAGE / "runs" / run_id / "recipe"
    workers = [recipe / name for name in ("pib-build-e2-locked-variants", "pib-build-locked-variants")
               if (recipe / name).is_file() and not (recipe / name).is_symlink()]
    require(len(workers) == 1, "frozen recipe must contain exactly one known build worker")
    worker = workers[0].read_text()
    preflight = (recipe / "pib-e2-image-preflight").read_text()
    require("PIB_E2_EXPECTED_ROOT_DEVICE" in preflight or
            f"== {profile['root_device']} ]]" in preflight,
            "frozen preflight does not support this guest root; prepare a new run")
    worker = adapt_worker(worker, profile["root_device"], profile["root_partuuid"])
    executable = PRIVATE / "worker"
    executable.write_text(worker)
    env = os.environ.copy()
    env["PIB_E2_TRUSTED_RECIPE_DIR"] = str(recipe)
    env["PIB_E2_EXPECTED_ROOT_DEVICE"] = profile["root_device"]
    lock = STAGE / "runs" / run_id / "build-lock.json"
    print(f"PIB_KVM_GUEST_BUILD_START run_id={run_id} variant={variant}", flush=True)
    rc = run_logged(["/bin/bash", str(executable), str(lock), "--variant", variant], PRIVATE / "worker.log", env)
    logs = ROOT / "logs" / run_id
    if rc:
        print(f"PIB_KVM_GUEST_BUILD_FAIL exit={rc}", flush=True)
        send("FAIL", {"matrix.log": PRIVATE / "worker.log"})
        return
    status = logs / f"build-{variant}.status"
    values = dict(line.split("=", 1) for line in status.read_text().splitlines() if "=" in line)
    image = Path(values["image"])
    require(image.parent == ROOT / "candidate" / run_id, "unexpected artifact location")
    outputs = {
        "image.img.zst": image,
        "manifest.json": Path(str(image) + ".manifest.json"),
        "status": status,
        "matrix.log": logs / "matrix.log",
        "build.log": logs / f"build-{variant}.log",
        "build-lock.json": lock,
    }
    cache_root = STAGE / "cache/downloads"
    if request.get("export_cache") and cache_root.is_dir():
        for obj in (cache_root / "objects/sha256").glob("*"):
            if re.fullmatch(r"[0-9a-f]{64}", obj.name) and obj.name not in imported and obj.is_file() and not obj.is_symlink():
                outputs["cache-" + obj.name] = obj
        for key in imported:
            metadata = cache_root / "metadata" / (key + ".json")
            if re.fullmatch(r"[0-9a-f]{64}", key) and metadata.is_file() and not metadata.is_symlink():
                outputs["used-" + key] = metadata
        for alias in (cache_root / "aliases").glob("*.json"):
            if (re.fullmatch(r"[0-9a-f]{64}", alias.stem) and alias.stem not in imported_aliases
                    and alias.is_file() and not alias.is_symlink()):
                outputs["alias-" + alias.stem] = alias
    send("PASS", outputs)
    print("PIB_KVM_GUEST_BUILD=PASS", flush=True)

if __name__ == "__main__":
    try:
        # Never power off a machine that has not passed the guest guard.
        if os.geteuid() != 0 or not FW.is_file() or FW.read_bytes().rstrip(b"\x00\n") != b"1":
            sys.exit(0)
        require(subprocess.check_output(["systemd-detect-virt", "--vm"], text=True).strip()
                in {"kvm", "qemu"}, "not a QEMU/KVM guest")
        try:
            run()
        except Exception:
            traceback.print_exc()
            if PORT.exists() and PRIVATE.is_dir():
                failure = PRIVATE / "failure.log"
                failure.write_text(traceback.format_exc())
                send("FAIL", {"matrix.log": failure})
    finally:
        if os.geteuid() == 0 and FW.is_file() and FW.read_bytes().rstrip(b"\x00\n") == b"1":
            virt = subprocess.run(["systemd-detect-virt", "--vm"], capture_output=True, text=True)
            if virt.stdout.strip() in {"kvm", "qemu"}:
                subprocess.run(["systemctl", "poweroff", "--no-block"], check=False)

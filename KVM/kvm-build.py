#!/usr/bin/env python3
"""Run one prepared E2 variant in a disposable ARM64 KVM guest."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import time

RUN = re.compile(r"[0-9]{8}T[0-9]{6}Z-v[0-9A-Za-z.-]+-[0-9]+")
VARIANTS = {"pib4advanced", "pib4edu", "pib5advanced", "pib5edu", "pib5museum"}
NAMES = {"image.img.zst", "manifest.json", "status", "matrix.log", "build.log", "build-lock.json"}
SENSITIVE_FILES = []


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def pack_input(destination, run, password, keys, variant):
    lock = json.loads((run / "build-lock.json").read_text(encoding="utf-8"))
    require(lock.get("state") == "prepared" and lock.get("run_id") == run.name,
            "expected a prepared run")
    require(variant in lock.get("variants", []), "variant is not locked")
    require(RUN.fullmatch(run.name), "invalid run ID")
    excluded = {"sources", "home", "logs"}
    for path in run.rglob("*"):
        if path.relative_to(run).parts[0] in excluded:
            continue
        require(not path.is_symlink() and (path.is_file() or path.is_dir()),
                f"unsafe input entry: {path}")
    require(password.is_file() and keys.is_file(), "missing credential input")
    with tarfile.open(destination, "w", dereference=True) as archive:
        def filter_run(info):
            parts = Path(info.name).parts
            return None if len(parts) > 1 and parts[1] in excluded else info
        archive.add(run, arcname="run", filter=filter_run)
        archive.add(password, arcname="password-hash", recursive=False)
        archive.add(keys, arcname="authorized-keys", recursive=False)
        import io
        data = json.dumps({"run_id": run.name, "variant": variant}).encode()
        info = tarfile.TarInfo("request.json")
        info.size = len(data)
        info.mode = 0o600
        archive.addfile(info, io.BytesIO(data))
    return lock


def cache_module():
    spec = importlib.util.spec_from_file_location("pib_download_cache",
            Path(__file__).resolve().parents[1] / "recipe/pib_download_cache.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def add_cache(archive, cache):
    keys = set()
    for obj, _ in cache.entries():
        with cache.lock(obj.name):
            if obj.is_file() and not obj.is_symlink() and digest(obj) == obj.name:
                archive.add(obj, arcname=f"download-cache/objects/sha256/{obj.name}", recursive=False)
                keys.add(obj.name)
    for alias in cache.aliases.glob("*.json"):
        identity = alias.stem
        if not re.fullmatch(r"[0-9a-f]{64}", identity) or alias.is_symlink():
            continue
        data = json.loads(alias.read_text(encoding="utf-8"))
        if data.get("verified_image_sha256") == identity and data.get("sha256") in keys:
            archive.add(alias, arcname=f"download-cache/aliases/{identity}.json", recursive=False)


def import_cache(quarantine, names, cache):
    import lzma
    for name in sorted(names):
        if name.startswith("cache-"):
            key = name[6:]
            cache.put(key, quarantine / name, provenance="kvm-guest")
    for name in sorted(names):
        if not name.startswith("used-"):
            continue
        key = name[5:]
        data = json.loads((quarantine / name).read_text(encoding="utf-8"))
        require(data.get("sha256") == key, "invalid cache usage record")
        obj = cache.objects / key
        with cache.lock(key):
            if obj.is_file() and not obj.is_symlink() and digest(obj) == key:
                cache.record(key, "verified-local", obj.stat().st_size)
    for name in sorted(names):
        if not name.startswith("alias-"):
            continue
        identity = name[6:]
        data = json.loads((quarantine / name).read_text(encoding="utf-8"))
        key = data.get("sha256", "")
        require(data.get("verified_image_sha256") == identity and re.fullmatch(r"[0-9a-f]{64}", key),
                "invalid cache alias")
        obj = cache.objects / key
        require(obj.is_file() and not obj.is_symlink() and digest(obj) == key, "missing alias object")
        h, size = hashlib.sha256(), 0
        with lzma.open(obj, "rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                size += len(chunk)
                require(size <= 128 * 1024**3, "cache alias exceeds image limit")
                h.update(chunk)
        require(h.hexdigest() == identity, "cache alias image identity mismatch")
        cache.alias_put(identity, key)

def pack_version_input(destination, recipe, password, keys, version, variant, direct, cache=None):
    require(re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", version), "invalid release version")
    require(recipe.is_dir() and password.is_file() and keys.is_file(), "missing input")
    for path in recipe.rglob("*"):
        require(not path.is_symlink() and (path.is_file() or path.is_dir()), f"unsafe recipe entry: {path}")
    with tarfile.open(destination, "w", dereference=True) as archive:
        def filter_recipe(info):
            return None if "__pycache__" in Path(info.name).parts or info.name.endswith(".pyc") else info
        archive.add(recipe, arcname="recipe", filter=filter_recipe)
        archive.add(password, arcname="password-hash", recursive=False)
        archive.add(keys, arcname="authorized-keys", recursive=False)
        import io
        data = json.dumps({"version": version, "variant": variant, "direct": direct, "export_cache": cache is not None}).encode()
        info = tarfile.TarInfo("request.json")
        info.size = len(data)
        info.mode = 0o600
        archive.addfile(info, io.BytesIO(data))
        if cache is not None:
            add_cache(archive, cache)


def resolve_sources(version):
    result = {}
    for name in ("pib-backend", "cerebra"):
        url = f"https://github.com/pib-rocks/{name}.git"
        ref = f"refs/tags/{version}"
        lines = subprocess.check_output(["git", "ls-remote", "--tags", url, ref, ref + "^{}"], text=True)
        refs = {line.split()[1]: line.split()[0] for line in lines.splitlines()}
        commit = refs.get(ref + "^{}", refs.get(ref, ""))
        require(re.fullmatch(r"[0-9a-f]{40}", commit), f"cannot resolve {name} {version}")
        result[name] = commit
    return result

def receive(stream, directory, max_bytes, deadline=None):
    directory.mkdir()
    with stream.makefile("rb") as f:
        def read_chunk(size):
            if deadline is not None:
                remaining_time = deadline - time.monotonic()
                require(remaining_time > 0, "guest transfer timed out")
                stream.settimeout(remaining_time)
            return f.read1(size)

        pending = bytearray()
        while b"\n" not in pending:
            chunk = read_chunk(min(4096, 1048577 - len(pending)))
            require(chunk, "invalid response header")
            pending.extend(chunk)
            require(len(pending) <= 1048576 or b"\n" in pending, "invalid response header")
        line, rest = pending.split(b"\n", 1)
        require(len(line) < 1048576, "invalid response header")
        pending = bytearray(rest)
        header = json.loads(line)
        require(header.get("result") in ("PASS", "FAIL"), "invalid guest result")
        entries = header.get("files")
        require(isinstance(entries, list) and 0 < len(entries) <= 4096, "invalid file list")
        seen = set()
        total = 0
        for entry in entries:
            name, size, expected = entry["name"], entry["size"], entry["sha256"]
            cache_name = re.fullmatch(r"(?:cache|alias|used)-[0-9a-f]{64}", name)
            require((name in NAMES or cache_name) and name not in seen, "unexpected or duplicate output")
            if name.startswith("cache-"):
                require(expected == name[6:], "cache object identity mismatch")
            require(type(size) is int and size >= 0 and re.fullmatch(r"[0-9a-f]{64}", expected),
                    "invalid output metadata")
            if name != "image.img.zst" and not name.startswith("cache-"):
                require(size <= 128 * 1024**2, "guest metadata or log exceeds limit")
            total += size
            require(total <= max_bytes, "guest exceeded output limit")
            seen.add(name)
            h = hashlib.sha256()
            with (directory / name).open("xb") as out:
                remaining = size
                while remaining:
                    if pending:
                        chunk = bytes(pending[:remaining])
                        del pending[:len(chunk)]
                    else:
                        chunk = read_chunk(min(1024 * 1024, remaining))
                    require(chunk, "truncated guest output")
                    out.write(chunk)
                    h.update(chunk)
                    remaining -= len(chunk)
            require(h.hexdigest() == expected, f"transfer checksum mismatch: {name}")
    return header["result"], seen


def verify_raw(image, artifact):
    size = artifact.get("extract_size_bytes")
    expected = artifact.get("extract_sha256")
    require(type(size) is int and 0 < size <= 128 * 1024**3
            and isinstance(expected, str) and re.fullmatch(r"[0-9a-f]{64}", expected),
            "invalid raw image identity")
    h = hashlib.sha256()
    count = 0
    with subprocess.Popen(["zstd", "-d", "-c", "--", str(image)], stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as proc:
        try:
            for chunk in iter(lambda: proc.stdout.read(1024 * 1024), b""):
                count += len(chunk)
                require(count <= size, "decompressed image exceeds declared size")
                h.update(chunk)
            require(proc.wait() == 0, "invalid compressed image")
        finally:
            if proc.poll() is None:
                proc.kill()
    require(count == size and h.hexdigest() == expected, "raw image integrity mismatch")

def promote(quarantine, result_root, lock, lock_sha, variant):
    required = NAMES
    require(all((quarantine / n).is_file() for n in required), "incomplete guest result")
    manifest = json.loads((quarantine / "manifest.json").read_text(encoding="utf-8"))
    status = dict(line.split("=", 1) for line in (quarantine / "status").read_text().splitlines() if "=" in line)
    run_id = lock["run_id"]
    require(status.get("result") == "PASS" and status.get("preflight") == "PASS"
            and status.get("run_id") == run_id and status.get("variant") == variant,
            "invalid build status")
    require(manifest.get("run_id") == run_id and manifest.get("variant") == variant
            and manifest.get("software_version") == lock["software_version"]
            and manifest.get("smart_chats") == lock["smart_chats"]
            and manifest.get("build_lock_sha256") == lock_sha and manifest.get("preflight") == "PASS",
            "provenance does not match prepared run")
    artifact = manifest["artifact"]
    name = artifact["path"]
    profile = "smart-chats" if lock["smart_chats"] == "enabled" else "direct-llm"
    expected_name = f"pib-{lock['software_version']}-{profile}-{variant}.img.zst"
    require(name == expected_name and re.fullmatch(r"[A-Za-z0-9._-]+", name), "invalid image name")
    image = quarantine / "image.img.zst"
    sha = digest(image)
    require(artifact.get("sha256") == sha and status.get("image_sha256") == sha
            and artifact.get("size_bytes") == image.stat().st_size, "image integrity mismatch")
    require(manifest.get("source_commits") == {name: lock["sources"][name]["commit"]
            for name in ("pib-backend", "cerebra")}, "source identity mismatch")
    verify_raw(image, artifact)
    candidate = result_root / "candidate" / run_id
    logs = result_root / "logs" / run_id
    candidate.mkdir(parents=True)
    logs.mkdir(parents=True)
    dest = candidate / name
    shutil.move(image, dest)
    shutil.copyfile(quarantine / "manifest.json", Path(str(dest) + ".manifest.json"))
    Path(str(dest) + ".sha256").write_text(f"{sha}  {dest}\n")
    ms = digest(Path(str(dest) + ".manifest.json"))
    Path(str(dest) + ".manifest.json.sha256").write_text(f"{ms}  {dest}.manifest.json\n")
    status["image"] = str(dest)
    (logs / f"build-{variant}.status").write_text("".join(f"{k}={v}\n" for k, v in status.items()))
    shutil.copyfile(quarantine / "matrix.log", logs / "matrix.log")
    shutil.copyfile(quarantine / "build.log", logs / f"build-{variant}.log")
    (logs / "matrix.status").write_text(f"result=PASS\nrun_id={run_id}\n")
    return dest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--run", type=Path, help="prepared run directory")
    source.add_argument("--version", help="prepare a stable release inside the guest")
    parser.add_argument("--direct-llm", action="store_true")
    parser.add_argument("--cache", type=Path, help="shared download cache for version preparation")
    parser.add_argument("--variant", choices=sorted(VARIANTS), required=True)
    parser.add_argument("--base", type=Path, required=True, help="standalone prepared qcow2 guest")
    parser.add_argument("--base-sha256", required=True)
    parser.add_argument("--firmware-code", type=Path, required=True)
    parser.add_argument("--firmware-vars", type=Path, required=True)
    parser.add_argument("--password-hash-file", type=Path, required=True)
    parser.add_argument("--authorized-keys", type=Path, required=True)
    parser.add_argument("--job", type=Path, required=True, help="new private job directory")
    parser.add_argument("--memory-mib", type=int, default=8192)
    parser.add_argument("--cpus", type=int, default=4)
    parser.add_argument("--timeout", type=int, default=21600)
    parser.add_argument("--max-output-gib", type=int, default=40)
    parser.add_argument("--overlay-budget-gib", type=int, default=160)
    args = parser.parse_args()
    require(os.geteuid() != 0, "run as an unprivileged host account")
    require(os.uname().machine == "aarch64", "ARM64 Linux host required")
    require(os.access("/dev/kvm", os.R_OK | os.W_OK), "current account needs /dev/kvm access")
    require(args.memory_mib >= 2048 and args.cpus > 0 and args.timeout > 0 and args.max_output_gib > 0
            and args.overlay_budget_gib >= 80,
            "invalid resource limits")
    require(re.fullmatch(r"[0-9a-f]{64}", args.base_sha256) and digest(args.base) == args.base_sha256,
            "guest base checksum mismatch")
    info = json.loads(subprocess.check_output(["qemu-img", "info", "--output=json", str(args.base)]))
    require(info["format"] == "qcow2" and not info.get("backing-filename")
            and info["virtual-size"] >= 100 * 1024**3, "base must be standalone qcow2, at least 100 GiB")
    require(not args.direct_llm or args.version, "--direct-llm requires --version")
    require(not args.cache or args.version, "--cache requires --version")
    cache = cache_module().Cache(args.cache) if args.cache else None
    run = args.run.resolve(strict=True) if args.run else None
    recipe = Path(__file__).resolve().parents[1] / "recipe"
    source_root = run or recipe
    input_bytes = sum(p.stat().st_size for p in source_root.rglob("*") if p.is_file())
    if cache is not None:
        input_bytes += sum(obj.stat().st_size for obj, _ in cache.entries())
    require(shutil.disk_usage(args.job.absolute().parent).free >= input_bytes + (args.overlay_budget_gib + args.max_output_gib + 5) * 1024**3,
            "insufficient host space for input, guest overlay and output")
    if args.version:
        require(re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", args.version), "invalid release version")
    expected_sources = resolve_sources(args.version) if args.version else None
    job = args.job.absolute()
    job.mkdir(mode=0o700, parents=False, exist_ok=False)
    os.umask(0o077)
    payload = job / "input.tar"
    SENSITIVE_FILES.append(payload)
    if run:
        lock = pack_input(payload, run, args.password_hash_file, args.authorized_keys, args.variant)
        lock_sha = digest(run / "build-lock.json")
    else:
        pack_version_input(payload, recipe, args.password_hash_file, args.authorized_keys,
                           args.version, args.variant, args.direct_llm, cache)
        lock = lock_sha = None
    overlay = job / "guest.qcow2"
    SENSITIVE_FILES.append(overlay)
    subprocess.run(["qemu-img", "create", "-f", "qcow2", "-F", "qcow2", "-b",
                    str(args.base.resolve()), str(overlay)], check=True)
    SENSITIVE_FILES.append(job / "vars.fd")
    shutil.copyfile(args.firmware_vars, job / "vars.fd")
    sock = job / "output.sock"
    require(len(str(sock).encode()) < 100 and all("," not in str(p) for p in (job, args.firmware_code)),
            "path unsuitable for QEMU")
    command = [
        "qemu-system-aarch64", "-machine", "virt,accel=kvm", "-cpu", "host",
        "-smp", str(args.cpus), "-m", str(args.memory_mib), "-display", "none", "-monitor", "none",
        "-serial", f"file:{job / 'console.log'}",
        "-drive", f"if=pflash,format=raw,readonly=on,file={args.firmware_code.resolve()}",
        "-drive", f"if=pflash,format=raw,file={job / 'vars.fd'}",
        "-drive", f"if=none,id=os,format=qcow2,file={overlay}", "-device", "nvme,drive=os,serial=PIBWORK",
        "-drive", f"if=none,id=input,format=raw,readonly=on,file={payload}",
        "-device", "virtio-blk-pci,drive=input,serial=PIBINPUT",
        "-device", "virtio-serial-pci", "-chardev", f"socket,id=out,path={sock},server=on,wait=off",
        "-device", "virtserialport,chardev=out,name=org.pib.output",
        "-fw_cfg", "name=opt/pib-build/guest,string=1",
        "-netdev", "user,id=net", "-device", "virtio-net-pci,netdev=net",
    ]
    deadline = time.monotonic() + args.timeout
    print(f"Starting isolated guest; logs in {job}", flush=True)
    with (job / "qemu.log").open("wb") as log:
        proc = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            while True:
                require(proc.poll() is None, "QEMU exited before connecting")
                require(time.monotonic() < deadline, "guest startup timed out")
                client = socket.socket(socket.AF_UNIX)
                try:
                    client.connect(str(sock))
                    break
                except (FileNotFoundError, ConnectionRefusedError):
                    client.close()
                    time.sleep(0.5)
            with client:
                result, names = receive(client, job / "quarantine", args.max_output_gib * 1024**3, deadline)
                require(time.monotonic() < deadline, "guest transfer timed out")
            require(result == "PASS", f"guest build failed; inspect {job / 'quarantine'}")
            require(NAMES <= names and (cache is not None or names == NAMES), "guest returned an incomplete or unexpected result")
            returned_lock = job / "quarantine" / "build-lock.json"
            if lock is None:
                lock = json.loads(returned_lock.read_text(encoding="utf-8"))
                require(lock.get("state") == "prepared" and RUN.fullmatch(lock.get("run_id", ""))
                        and lock.get("software_version") == args.version
                        and args.variant in lock.get("variants", [])
                        and lock.get("smart_chats") == ("disabled" if args.direct_llm else "enabled")
                        and {k: v.get("commit") for k, v in lock.get("sources", {}).items()} == expected_sources,
                        "guest lock does not match requested release")
                lock_sha = digest(returned_lock)
            else:
                require(digest(returned_lock) == lock_sha, "guest changed the prepared lock")
            image = promote(job / "quarantine", job / "results", lock, lock_sha, args.variant)
            if cache is not None:
                import_cache(job / "quarantine", names - NAMES, cache)
            runs = job / "results" / "runs" / lock["run_id"]
            runs.mkdir(parents=True)
            shutil.copyfile(returned_lock, runs / "build-lock.json")
            print(f"PIB_KVM_BUILD=PASS image={image}", flush=True)
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
        print(f"PIB_KVM_BUILD=FAIL {error}", file=sys.stderr)
        sys.exit(1)
    finally:
        for path in SENSITIVE_FILES:
            path.unlink(missing_ok=True)

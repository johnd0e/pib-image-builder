#!/usr/bin/env python3
"""Create a Raspberry Pi Imager manifest for verified PIB image variants."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlsplit

RUN_ID_RE = re.compile(r"[0-9]{8}T[0-9]{6}Z-v[0-9]+\.[0-9]+\.[0-9]+-[0-9]+\Z")
VARIANTS = {
    "pib4advanced": ("Raspberry Pi 4 Advanced", "pi4-64bit", "https://downloads.raspberrypi.com/imager/icons/RPi_4.png"),
    "pib4edu": ("Raspberry Pi 4 Edu", "pi4-64bit", "https://downloads.raspberrypi.com/imager/icons/RPi_4.png"),
    "pib5advanced": ("Raspberry Pi 5 Advanced", "pi5-64bit", "https://downloads.raspberrypi.com/imager/icons/RPi_5.png"),
    "pib5edu": ("Raspberry Pi 5 Edu", "pi5-64bit", "https://downloads.raspberrypi.com/imager/icons/RPi_5.png"),
    "pib5museum": ("Raspberry Pi 5 Museum", "pi5-64bit", "https://downloads.raspberrypi.com/imager/icons/RPi_5.png"),
}


def fail(message: str) -> "NoReturn":
    raise SystemExit(f"Release manifest creation failed: {message}")


def read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        fail(f"cannot read {path}: {error}")
    if not isinstance(value, dict):
        fail(f"expected a JSON object in {path}")
    return value


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(8 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def raw_image_identity(image: Path, artifact: dict) -> tuple[str, int]:
    raw_sha = artifact.get("extract_sha256")
    raw_size = artifact.get("extract_size_bytes")
    if isinstance(raw_size, int) and raw_size > 0 and isinstance(raw_sha, str) and re.fullmatch(r"[0-9a-f]{64}", raw_sha):
        return raw_sha, raw_size

    print(f"RAW_IDENTITY_RECONSTRUCT_START image={image.name}", flush=True)
    try:
        process = subprocess.Popen(["zstd", "-d", "-c", str(image)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError as error:
        fail(f"could not start zstd to derive extracted image identity: {error}")
    digest = hashlib.sha256()
    size = 0
    assert process.stdout is not None
    while block := process.stdout.read(8 * 1024 * 1024):
        digest.update(block)
        size += len(block)
    process.stdout.close()
    stderr = process.stderr.read() if process.stderr else b""
    code = process.wait()
    if code != 0 or size <= 0:
        fail(f"zstd extraction failed while deriving image identity for {image.name}: {stderr.decode(errors='replace')[-1000:]}")
    raw_sha = digest.hexdigest()
    print(f"RAW_IDENTITY_RECONSTRUCT_PASS image={image.name} bytes={size} sha256={raw_sha}", flush=True)
    return raw_sha, size


def main() -> None:
    if len(sys.argv) != 3:
        fail("Usage: create-release-manifest.py RUN_ID VARIANT_OR_ALL")
    run_id, selection = sys.argv[1:]
    if not RUN_ID_RE.fullmatch(run_id):
        fail("invalid immutable run ID")

    if "PIB_E2_RUNS_ROOT" in os.environ:
        runs = Path(os.environ["PIB_E2_RUNS_ROOT"])
    else:
        settings = Path(__file__).with_name("host-settings.py")
        stage = subprocess.check_output([sys.executable, str(settings), "get", "stage_root"], text=True).strip()
        runs = Path(stage) / "runs"
    run_root = runs / run_id
    data = Path(subprocess.check_output([sys.executable, str(Path(__file__).with_name("host-settings.py")), "get", "data_root"], text=True).strip()) if not all(
        key in os.environ for key in ("PIB_E2_LOGS_ROOT", "PIB_E2_CANDIDATE_ROOT")) else Path("/")
    log_root = Path(os.environ.get("PIB_E2_LOGS_ROOT", str(data / "logs"))) / run_id
    candidate_root = Path(os.environ.get("PIB_E2_CANDIDATE_ROOT", str(data / "candidate"))) / run_id
    lock_path = run_root / "build-lock.json"
    lock = read_json(lock_path)
    if lock.get("state") != "prepared" or lock.get("run_id") != run_id:
        fail("build lock is not prepared for this run")
    version = lock.get("software_version")
    if not isinstance(version, str) or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", version):
        fail("build lock does not contain a stable release version")
    try:
        matrix = dict(line.split("=", 1) for line in (log_root / "matrix.status").read_text(encoding="utf-8").splitlines() if "=" in line)
    except OSError as error:
        fail(f"cannot read matrix status: {error}")
    if matrix.get("result") != "PASS" or matrix.get("run_id") != run_id:
        fail("matrix status is not PASS for this run")

    locked_variants = lock.get("variants")
    variants = locked_variants if selection == "all" else [selection]
    if not isinstance(locked_variants, list) or not isinstance(variants, list) or not variants:
        fail("build lock contains no variants")
    if any(v not in VARIANTS or v not in locked_variants for v in variants):
        fail("selected variants are not present in the immutable run lock")

    imager_base_url = os.environ.get("PIB_E2_IMAGER_BASE_URL", "").rstrip("/")
    parsed_base = urlsplit(imager_base_url)
    if parsed_base.scheme not in {"http", "https"} or not parsed_base.netloc:
        fail("PIB_E2_IMAGER_BASE_URL must be an absolute HTTP(S) URL")

    repository = os.environ.get("GITHUB_REPOSITORY", "")
    run_url = (os.environ.get("GITHUB_SERVER_URL", "https://github.com").rstrip("/")
               + "/" + repository + "/actions/runs/" + os.environ.get("GITHUB_RUN_ID", ""))
    source_commits = {name: source.get("commit", "unknown") for name, source in lock.get("sources", {}).items()}
    items = []
    device_definitions = {}
    for variant in variants:
        model_name, device_tag, icon = VARIANTS[variant]
        status_path = log_root / f"build-{variant}.status"
        try:
            status = dict(line.split("=", 1) for line in status_path.read_text(encoding="utf-8").splitlines() if "=" in line)
        except OSError as error:
            fail(f"cannot read build status for {variant}: {error}")
        if any(status.get(key) != value for key, value in (("result", "PASS"), ("run_id", run_id), ("variant", variant), ("preflight", "PASS"))):
            fail(f"build/preflight status is not PASS for {variant}")
        try:
            image = Path(status["image"]).resolve(strict=True)
            image_root = candidate_root.resolve(strict=True)
        except (KeyError, OSError) as error:
            fail(f"candidate image is missing for {variant}: {error}")
        if image.parent != image_root or not image.is_file():
            fail(f"candidate is outside the expected run directory: {variant}")

        provenance = read_json(Path(f"{image}.manifest.json"))
        artifact = provenance.get("artifact", {})
        expected_sha = status.get("image_sha256")
        if any((
            provenance.get("run_id") != run_id,
            provenance.get("variant") != variant,
            provenance.get("software_version") != version,
            provenance.get("preflight") != "PASS",
            artifact.get("path") != image.name,
            artifact.get("sha256") != expected_sha,
            artifact.get("size_bytes") != image.stat().st_size,
        )):
            fail(f"candidate provenance does not match build status for {variant}")
        actual_sha = sha256_file(image)
        if actual_sha != expected_sha:
            fail(f"candidate SHA-256 mismatch for {image.name}")
        sidecar = Path(f"{image}.sha256")
        try:
            sidecar_sha = sidecar.read_text(encoding="utf-8").split()[0]
        except (OSError, IndexError) as error:
            fail(f"candidate checksum sidecar is missing or invalid: {error}")
        if sidecar_sha != actual_sha:
            fail(f"candidate checksum sidecar does not match {image.name}")

        raw_sha, raw_size = raw_image_identity(image, artifact)
        try:
            release_date = datetime.fromisoformat(provenance["completed_at"].replace("Z", "+00:00")).date().isoformat()
        except (ValueError, KeyError) as error:
            fail(f"build provenance has no valid completion date for {variant}: {error}")
        download_url = f"{imager_base_url}/v/{run_id}/{quote(image.name, safe='')}"
        description = (
            f"Prepared PIB system for {model_name}. Raspberry Pi Imager 2.x can apply supported first-boot settings "
            "such as network, hostname, SSH and locale. Leave Imager username and password blank to keep the existing pib account. "
            f"Build: {run_id}; workflow: {run_url}; preflight: PASS; source commits: "
            + ", ".join(f"{name}={commit}" for name, commit in sorted(source_commits.items()))
            + f"; compressed image SHA-256: {actual_sha}."
        )
        items.append({
            "name": f"PIB — {model_name} — {version}",
            "description": description,
            "icon": icon,
            "url": download_url,
            "extract_size": raw_size,
            "extract_sha256": raw_sha,
            "image_download_size": image.stat().st_size,
            "image_download_sha256": actual_sha,
            "release_date": release_date,
            "init_format": "cloudinit-rpi",
            "devices": [device_tag],
            "architecture": "armv8",
        })
        device_definitions.setdefault(device_tag, {
            "name": model_name.rsplit(" ", 1)[0],
            "description": "64-bit PIB-compatible Raspberry Pi model",
            "icon": icon,
            "tags": [device_tag],
            "matching_type": "exclusive",
            "architecture": "armv8",
        })

    output = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / f"pib-images-{run_id}.rpi-imager-manifest"
    document = {
        "imager": {
            "url": "https://www.raspberrypi.com/software/",
            "devices": list(device_definitions.values()),
        },
        "os_list": items,
    }
    output.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        try:
            with Path(github_output).open("a", encoding="utf-8") as stream:
                stream.write(f"software_version={version}\n")
        except OSError as error:
            fail(f"could not write workflow output: {error}")
    print(f"PIB_RELEASE_MANIFEST={output}")
    print(f"PIB_RELEASE_MANIFEST_FORMAT=raspberry-pi-imager")
    print(f"PIB_RELEASE_MANIFEST_IMAGES={len(items)}")


if __name__ == "__main__":
    main()

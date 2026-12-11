#!/usr/bin/env python3
"""Create a compact release asset for one or more verified image variants."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

RUN_ID_RE = re.compile(r"[0-9]{8}T[0-9]{6}Z-v[0-9]+\.[0-9]+\.[0-9]+-[0-9]+\Z")
VARIANTS = {"pib4advanced", "pib4edu", "pib5advanced", "pib5edu", "pib5museum"}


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

    run_root = Path(os.environ.get("PIB_E2_RUNS_ROOT", "/home/pib/e2-stage/runs")) / run_id
    log_root = Path(os.environ.get("PIB_E2_LOGS_ROOT", "/var/lib/pib-image-build/e2/logs")) / run_id
    candidate_root = Path(os.environ.get("PIB_E2_CANDIDATE_ROOT", "/var/lib/pib-image-build/e2/candidate")) / run_id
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
    images = []
    for variant in variants:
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
        image_entry = {
            "variant": variant,
            "file": image.name,
            "compressed_size_bytes": image.stat().st_size,
            "compressed_sha256": actual_sha,
            "image_size_bytes": raw_size,
            "image_sha256": raw_sha,
            "build_preflight": "PASS",
            "completed_at": provenance.get("completed_at"),
        }
        if imager_base_url:
            image_entry["download_url"] = f"{imager_base_url}/v/{run_id}/{quote(image.name, safe='')}"
        images.append(image_entry)

    repository = os.environ.get("GITHUB_REPOSITORY", "")
    run_url = (os.environ.get("GITHUB_SERVER_URL", "https://github.com").rstrip("/")
               + "/" + repository + "/actions/runs/" + os.environ.get("GITHUB_RUN_ID", ""))
    document = {
        "schema_version": 1,
        "software_version": version,
        "run_id": run_id,
        "repository": repository,
        "workflow_run": run_url,
        "source_commits": {name: source.get("commit") for name, source in lock.get("sources", {}).items()},
        "build_lock_sha256": sha256_file(lock_path),
        "images": images,
        "image_hosting": "Image files are hosted by the private-LAN Raspberry Pi Imager service; the release contains this manifest only.",
    }
    if imager_base_url:
        document["imager_catalog_url"] = f"{imager_base_url}/os-list.json"
    output = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / f"pib-image-manifest-{run_id}.json"
    output.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"PIB_RELEASE_MANIFEST={output}")
    print(f"PIB_RELEASE_MANIFEST_IMAGES={len(images)}")


if __name__ == "__main__":
    main()

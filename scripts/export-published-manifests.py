#!/usr/bin/env python3
"""Export release manifests from the worker's verified publication index."""
import argparse
import importlib.machinery
import importlib.util
import json
import os
import re
import runpy
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader("imager", str(ROOT / "recipe/pib-e2-ci-image-http-server"))
spec = importlib.util.spec_from_loader(loader.name, loader)
imager = importlib.util.module_from_spec(spec)
loader.exec_module(imager)
VARIANTS = runpy.run_path(str(ROOT / "scripts/create-release-manifest.py"))["VARIANTS"]
SHA = re.compile(r"[0-9a-f]{64}")
VERSION = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def export(version, variants, run_ids, output):
    require(VERSION.fullmatch(version), "expected a stable vX.Y.Z version")
    require(variants and len(set(variants)) == len(variants) and all(v in VARIANTS for v in variants),
            "expected unique supported variants")
    require(len(set(run_ids)) == len(run_ids) and all(imager.RUN_ID_RE.fullmatch(r) and
            r.split("-")[1] == version for r in run_ids), "invalid or mismatched run IDs")
    with imager.publication_lock():
        state = json.loads(imager.STATE_FILE.read_text(encoding="utf-8"))
        require(state.get("schema_version") == 1, "unsupported publication index")
        releases = state["releases"]
        results = []
        for variant in variants:
            matches = []
            for run_id, publication in releases.items():
                if not imager.RUN_ID_RE.fullmatch(run_id) or run_id.split("-")[1] != version:
                    continue
                if run_ids and run_id not in run_ids:
                    continue
                logs = Path(os.environ.get("PIB_E2_LOGS_ROOT", "/var/lib/pib-image-build/e2/logs")) / run_id
                status = logs / f"build-{variant}.status"
                if status.is_file():
                    matches.append((run_id, publication))
            require(len(matches) == 1, f"{variant}: expected one published run, found {[r for r, _ in matches]}; specify run IDs if ambiguous")
            run_id, publication = matches[0]
            image = imager.selected_images(run_id, variant)[variant]
            provenance = json.loads(Path(f"{image}.manifest.json").read_text(encoding="utf-8"))
            artifact = provenance["artifact"]
            require(provenance.get("software_version") == version, "provenance version mismatch")
            published_path = publication.get("files", {}).get(image.name)
            require(isinstance(published_path, str) and Path(published_path).resolve(strict=True) == image,
                    "publication file mismatch")
            entries = publication["os_list"]["os_list"]
            expected_url_path = f"/v/{run_id}/{image.name}"
            matching = [e for e in entries if isinstance(e.get("url"), str) and
                        unquote(urlsplit(e["url"]).path) == expected_url_path]
            require(len(matching) == 1, "publication entry missing or ambiguous")
            entry = matching[0]
            url = urlsplit(entry["url"])
            model, device, icon = VARIANTS[variant]
            require(url.scheme in ("http", "https") and url.netloc and not url.query and not url.fragment,
                    "invalid published URL")
            require(entry.get("image_download_sha256") == artifact.get("sha256") and
                    SHA.fullmatch(str(artifact.get("sha256", ""))) and
                    entry.get("image_download_size") == artifact.get("size_bytes") == image.stat().st_size,
                    "compressed image identity mismatch")
            raw_sha, raw_size = entry.get("extract_sha256"), entry.get("extract_size")
            require(isinstance(raw_sha, str) and SHA.fullmatch(raw_sha) and
                    isinstance(raw_size, int) and raw_size > 0, "invalid extracted image identity")
            for key, value in (("extract_sha256", raw_sha), ("extract_size_bytes", raw_size)):
                if key in artifact:
                    require(artifact[key] == value, "extracted image identity mismatch")
            # Older publication indexes label PIB 4 Edu as Pi 4. Its board is Pi 5.
            published_devices = entry.get("devices")
            allowed_devices = [[device]] + ([["pi4-64bit"]] if variant == "pib4edu" else [])
            require(published_devices in allowed_devices and entry.get("architecture") == "armv8" and
                    entry.get("init_format") == "cloudinit-rpi", "device metadata mismatch")
            item = {
                "name": f"PIB — {model} — {version}",
                "description": "Configure network and SSH in Imager. Leave username and password blank.",
                "pib_preflight": "PASS", "icon": icon, "url": entry["url"],
                "extract_size": raw_size, "extract_sha256": raw_sha,
                "image_download_size": artifact["size_bytes"], "image_download_sha256": artifact["sha256"],
                "release_date": provenance["completed_at"][:10], "init_format": "cloudinit-rpi",
                "devices": [device], "architecture": "armv8",
            }
            definition = {"name": "Raspberry Pi 5" if device == "pi5-64bit" else "Raspberry Pi 4", "description": "64-bit PIB-compatible Raspberry Pi model",
                          "icon": icon, "tags": [device], "matching_type": "exclusive", "architecture": "armv8"}
            document = {"imager": {"url": "https://www.raspberrypi.com/software/", "devices": [definition]},
                        "os_list": [item]}
            results.append((variant, run_id, document))
        if run_ids:
            require(set(run_ids) == {r for _, r, _ in results}, "unused run IDs supplied")
        output.mkdir(parents=True, exist_ok=True)
        for variant, run_id, document in results:
            path = output / f"{variant}-{version}.rpi-imager-manifest"
            path.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            print(f"EXPORTED {variant} run={run_id} file={path}")


def write_combined(version, variants, directory):
    devices, images = {}, []
    for variant in variants:
        document = json.loads((directory / f"{variant}-{version}.rpi-imager-manifest").read_text(encoding="utf-8"))
        images.extend(document["os_list"])
        for device in document["imager"]["devices"]:
            key = tuple(device["tags"])
            require(key not in devices or devices[key] == device, "conflicting device definitions")
            devices[key] = device
    output = directory / f"pib-multi-{version}.rpi-imager-manifest"
    document = {"imager": {"url": "https://www.raspberrypi.com/software/", "devices": list(devices.values())},
                "os_list": images}
    output.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"COMBINED {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--variants", required=True, help="Comma-separated variant names")
    parser.add_argument("--run-ids", default="", help="Optional comma-separated immutable run IDs")
    parser.add_argument("--combined", action="store_true", help="Write one combined Imager manifest")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        export(args.version, args.variants.split(","), args.run_ids.split(",") if args.run_ids else [], args.output)
        if args.combined:
            write_combined(args.version, args.variants.split(","), args.output)
    except (ValueError, KeyError, OSError, TypeError) as error:
        raise SystemExit(f"Manifest export failed: {error}") from error


if __name__ == "__main__":
    main()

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
loader = importlib.machinery.SourceFileLoader("imager", str(ROOT / "recipe/pib-image-http-server"))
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
                logs = Path(os.environ.get("PIB_IMAGE_LOGS_ROOT", "/var/lib/pib-image-build/data/logs")) / run_id
                status = logs / f"build-{variant}.status"
                if status.is_file():
                    fields = dict(line.split("=", 1) for line in status.read_text(encoding="utf-8").splitlines() if "=" in line)
                    if Path(fields.get("image", "")).name in publication.get("files", {}):
                        matches.append((run_id, publication))
            require(len(matches) == 1, f"{variant}: expected one published run, found {[r for r, _ in matches]}; specify run IDs if ambiguous")
            run_id, publication = matches[0]
            entry = imager.published_entry(state, version, run_id, variant)
            model, device, icon = VARIANTS[variant]
            raw_sha, raw_size = entry["extract_sha256"], entry["extract_size"]
            artifact = {"sha256": entry["image_download_sha256"], "size_bytes": entry["image_download_size"]}
            image = imager.selected_images(run_id, variant)[variant]
            provenance = json.loads(Path(f"{image}.manifest.json").read_text(encoding="utf-8"))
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


def configure_host_paths(config):
    # The checkout is unrendered on Actions runners. Match the installed service.
    os.environ["PIB_IMAGE_RUNS_ROOT"] = str(Path(config["stage_root"]) / "runs")
    os.environ["PIB_IMAGE_LOGS_ROOT"] = str(Path(config["data_root"]) / "logs")
    os.environ["PIB_IMAGE_CANDIDATE_ROOT"] = str(Path(config["data_root"]) / "candidate")
    imager.STATE_FILE = Path(config["http_state_root"]) / "publications.json"
    import grp
    imager.LOCK_GID = grp.getgrnam(config["group"]).gr_gid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--variants", required=True, help="Comma-separated variant names")
    parser.add_argument("--run-ids", default="", help="Optional comma-separated immutable run IDs")
    parser.add_argument("--combined", action="store_true", help="Write one combined Imager manifest")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        host = runpy.run_path(str(ROOT / "scripts/host-settings.py"))
        config = host["load_config"]()
        host["check_http_storage"](config)
        configure_host_paths(config)
        imager.PORT = host["http_port"]()
        export(args.version, args.variants.split(","), args.run_ids.split(",") if args.run_ids else [], args.output)
        if args.combined:
            write_combined(args.version, args.variants.split(","), args.output)
    except (ValueError, KeyError, OSError, TypeError) as error:
        raise SystemExit(f"Manifest export failed: {error}") from error


if __name__ == "__main__":
    main()
